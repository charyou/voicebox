"""Teacher forcing, small trainable structures and activation steering for Qwen3-TTS.

Research library (session 23). Everything is additive and in memory: the
checkpoints on disk are never modified; learned artefacts (LoRA factors, slot
offsets, steering vectors) are small ``.pt`` files under the ignored results
tree with a JSON manifest (source checkpoints, recipe, data, seed).

* :func:`prefill` / :func:`teacher_force` rebuild exactly the Talker input that
  ``generate`` uses and score given codec codes (codebook-0 CE + CodePredictor CE,
  the official fine-tuning objective ``L0 + 0.3·Lsub`` - with correctly aligned
  CodePredictor labels; the library's own loss in 0.1.1 is shifted by one codebook).
* :class:`LoRA` — hand-rolled low-rank adapters on Talker linear layers.
* :class:`SlotOffset` — a trainable offset in the *speaker slot* ("delivery
  offset"): 2,048 numbers per expression, composable with any voice vector.
* :func:`steering` — add per-layer activation directions during generation.
"""

from __future__ import annotations

import contextlib
import math
from typing import Any

from backend.benchmarks import research_lab as lab

SUB_WEIGHT = 0.3


class _CapturedError(Exception):
    def __init__(self, kwargs):
        self.kwargs = kwargs


def prefill(wrapper, row: dict, non_streaming: bool = True) -> dict[str, Any]:
    """The Talker prefill ``generate`` would build for one row (no generation)."""
    talker = wrapper.model.talker
    original = talker.generate

    def capture(*args, **kwargs):
        raise _CapturedError(kwargs)

    talker.generate = capture
    try:
        lab.generate(wrapper, [row], cap=8, non_streaming=non_streaming)
    except _CapturedError as captured:
        kwargs = captured.kwargs
    finally:
        talker.generate = original
    instruct_len = 0
    if row.get("instruct"):
        instruct_len = int(wrapper._tokenize_texts([wrapper._build_instruct_text(row["instruct"])])[0].shape[1])
    language = row.get("language", "german")
    return {"embeds": kwargs["inputs_embeds"].clone(), "trailing": kwargs["trailing_text_hidden"].clone(),
            "pad": kwargs["tts_pad_embed"].clone(),
            "speaker_pos": instruct_len + 3 + (3 if language == "auto" else 4) if row.get("vector") is not None else None}


def frame_embeddings(wrapper, codes):
    """Sum of the 16 codebook embeddings per frame: ``(T, 16) -> (1, T, D)``."""
    import torch

    talker = wrapper.model.talker
    tables = talker.code_predictor.get_input_embeddings()
    parts = [talker.get_input_embeddings()(codes[:, 0])]
    parts += [tables[i - 1](codes[:, i]) for i in range(1, codes.shape[1])]
    return torch.stack(parts, 0).sum(0).unsqueeze(0)


def teacher_force(wrapper, row: dict, codes, *, pre: dict | None = None, slot_offset=None, hidden_layers: bool = False,
                  sub: bool = True, eos: bool = True, window: tuple[int, int] | None = None) -> dict[str, Any]:
    """Score ``codes`` ``(T, 16)`` for ``row``. Differentiable w.r.t. adapters and ``slot_offset``.

    ``eos=False`` for truncated takes (previews): the end-of-speech label is not trained.
    """
    import torch

    inner = wrapper.model
    talker = inner.talker
    pre = pre or prefill(wrapper, row)
    codes = codes.to(talker.device)
    frames = frame_embeddings(wrapper, codes)
    trailing, pad = pre["trailing"], pre["pad"]
    steps = frames.shape[1]
    text = torch.cat([trailing[:, :steps], pad.expand(-1, max(steps - trailing.shape[1], 0), -1)], dim=1)
    embeds = pre["embeds"]
    if slot_offset is not None:
        pos = pre["speaker_pos"]
        embeds = torch.cat([embeds[:, :pos], embeds[:, pos : pos + 1] + slot_offset.to(embeds.dtype).view(1, 1, -1),
                            embeds[:, pos + 1 :]], dim=1)
    sequence = torch.cat([embeds, frames + text], dim=1)
    prefix = embeds.shape[1]
    labels = torch.full((1, sequence.shape[1]), -100, dtype=torch.long, device=sequence.device)
    labels[0, prefix - 1 : prefix - 1 + steps] = codes[:, 0]
    if eos:
        labels[0, prefix - 1 + steps] = inner.config.talker_config.codec_eos_token_id
    captured = {}

    def remember(_module, _args, output):  # must return None: a returned value would replace the module output
        captured["last"] = output.last_hidden_state

    handle = talker.model.register_forward_hook(remember)
    try:
        out = talker(inputs_embeds=sequence, attention_mask=torch.ones(sequence.shape[:2], dtype=torch.long, device=sequence.device),
                     use_cache=False, output_hidden_states=hidden_layers)
    finally:
        handle.remove()
    logits = out.logits[0, prefix - 1 : prefix + steps].float()
    targets = labels[0, prefix - 1 : prefix + steps]
    loss0 = torch.nn.functional.cross_entropy(logits, targets, ignore_index=-100)
    result = {"loss0": loss0, "steps": steps, "prefix": prefix,
              "frame_nll": torch.nn.functional.cross_entropy(logits[:-1], targets[:-1], reduction="none").detach()}
    if sub:
        hidden = captured["last"][0, prefix - 1 : prefix - 1 + steps]
        # qwen-tts 0.1.1 returns a loss whose labels are shifted by one codebook (the generic causal-LM loss
        # shifts logits that ``forward_finetune`` has already aligned): 12.5 nats on the model's own sample
        # where the aligned cross-entropy is 3.6. Use the logits and align the labels here.
        sub_logits, _library_loss = talker.forward_sub_talker_finetune(codes, hidden)
        result["loss_sub"] = torch.nn.functional.cross_entropy(sub_logits.float().reshape(-1, sub_logits.shape[-1]),
                                                               codes[:, 1:].reshape(-1))
        result["loss"] = loss0 + SUB_WEIGHT * result["loss_sub"]
    else:
        result["loss"] = loss0
    if hidden_layers:
        # per layer: mean activation over the generated-frame positions (residual stream after the layer)
        # ``window`` (first, last frame) keeps the end of the utterance out of the mean: takes of different
        # length otherwise put "how close to the end" into an expressive-minus-neutral difference.
        first, last = window if window else (0, steps)
        result["layer_means"] = torch.stack([h[0, prefix + first : prefix + min(last, steps)].float().mean(0)
                                             for h in out.hidden_states[0][1:]]).detach()
    return result


# ── trainable structures ────────────────────────────────────────────────────


class LoRALinear:
    """Adds ``scale · B(A(x))`` to a frozen ``nn.Linear`` via a forward hook."""

    def __init__(self, linear, rank: int, alpha: float):
        import torch

        self.linear = linear
        self.scale = alpha / rank
        self.A = torch.nn.Parameter(torch.randn(rank, linear.in_features, device=linear.weight.device) / math.sqrt(linear.in_features))
        self.B = torch.nn.Parameter(torch.zeros(linear.out_features, rank, device=linear.weight.device))
        self.handle = linear.register_forward_hook(self._hook)
        self.enabled = True

    def _hook(self, _module, args, output):
        if not self.enabled:
            return output
        x = args[0].float()
        return output + (self.scale * (x @ self.A.t()) @ self.B.t()).to(output.dtype)


class LoRA:
    """LoRA over Talker layers. ``targets``: attribute names inside each decoder layer."""

    ATTENTION = ("self_attn.q_proj", "self_attn.k_proj", "self_attn.v_proj", "self_attn.o_proj")
    MLP = ("mlp.gate_proj", "mlp.up_proj", "mlp.down_proj")

    def __init__(self, wrapper, rank: int = 16, alpha: float = 32.0, layers: range | list[int] | None = None,
                 targets: tuple[str, ...] | None = None):
        talker_layers = wrapper.model.talker.model.layers
        self.rank, self.alpha = rank, alpha
        self.layers = list(layers if layers is not None else range(len(talker_layers)))
        self.targets = tuple(targets or (self.ATTENTION + self.MLP))
        self.modules: dict[str, LoRALinear] = {}
        for index in self.layers:
            for target in self.targets:
                module = talker_layers[index]
                for part in target.split("."):
                    module = getattr(module, part)
                self.modules[f"{index}.{target}"] = LoRALinear(module, rank, alpha)

    def parameters(self):
        for module in self.modules.values():
            yield module.A
            yield module.B

    def set_enabled(self, enabled: bool) -> None:
        for module in self.modules.values():
            module.enabled = enabled

    def state(self) -> dict[str, Any]:
        return {"rank": self.rank, "alpha": self.alpha, "layers": self.layers, "targets": self.targets,
                "weights": {k: {"A": m.A.detach().cpu(), "B": m.B.detach().cpu()} for k, m in self.modules.items()}}

    def load_state(self, state: dict[str, Any]) -> None:
        import torch

        with torch.no_grad():
            for key, weights in state["weights"].items():
                self.modules[key].A.copy_(weights["A"])
                self.modules[key].B.copy_(weights["B"])

    def remove(self) -> None:
        for module in self.modules.values():
            module.handle.remove()

    def count(self) -> int:
        return sum(p.numel() for p in self.parameters())


@contextlib.contextmanager
def slot_offset_generation(wrapper, offset, scale: float = 1.0):
    """Generate with ``speaker vector + scale·offset`` (rows must carry vectors)."""
    inner = wrapper.model
    original = inner.generate_speaker_prompt

    def patched(voice_clone_prompt):
        return [v + (scale * offset).to(v.device, v.dtype) for v in original(voice_clone_prompt)]

    inner.generate_speaker_prompt = patched
    try:
        yield
    finally:
        inner.generate_speaker_prompt = original


@contextlib.contextmanager
def steering(wrapper, directions: dict[int, Any], alpha: float = 1.0, decay: float = 1.0, generated_only: bool = True):
    """Add ``alpha · decay^step · directions[layer]`` to the residual stream after the given Talker layers.

    ``generated_only`` leaves the prefill untouched (steps with sequence length 1 are generation steps).
    """
    layers = wrapper.model.talker.model.layers
    state = {"step": 0}
    handles = []

    def make(layer_index):
        def hook(_module, _args, output):
            hidden = output[0] if isinstance(output, tuple) else output
            if generated_only and hidden.shape[1] > 1:
                return output
            if layer_index == min(directions):
                state["step"] += 1
            weight = alpha * (decay ** max(state["step"] - 1, 0))
            hidden = hidden + (weight * directions[layer_index]).to(hidden.device, hidden.dtype)
            return (hidden, *output[1:]) if isinstance(output, tuple) else hidden
        return hook

    for index in directions:
        handles.append(layers[index].register_forward_hook(make(index)))
    try:
        yield
    finally:
        for handle in handles:
            handle.remove()


def train(params, examples, loss_fn, *, steps: int, lr: float, accumulate: int = 1, log_every: int = 20, weight_decay: float = 0.0,
          seed: int = 0, clip: float = 1.0) -> list[float]:
    """Minimal AdamW loop over ``examples`` (one example per step, shuffled epochs)."""
    import random

    import torch

    params = list(params)
    optimizer = torch.optim.AdamW(params, lr=lr, weight_decay=weight_decay)
    rng = random.Random(seed)
    order: list[int] = []
    history: list[float] = []
    running = 0.0
    for step in range(1, steps + 1):
        if not order:
            order = list(range(len(examples)))
            rng.shuffle(order)
        example = examples[order.pop()]
        with torch.enable_grad():
            loss = loss_fn(example)
            (loss / accumulate).backward()
        running += float(loss.detach())
        if step % accumulate == 0:
            torch.nn.utils.clip_grad_norm_(params, clip)
            optimizer.step()
            optimizer.zero_grad(set_to_none=True)
        if step % log_every == 0:
            history.append(round(running / log_every, 4))
            print(f"step {step}/{steps} loss {history[-1]}", flush=True)
            running = 0.0
    return history
