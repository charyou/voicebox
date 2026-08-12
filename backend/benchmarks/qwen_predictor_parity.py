"""Compare Qwen CodePredictor graph replay with its host-launched static twin."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
from typing import Any

import torch

from backend.backends.base import manual_seed
from backend.backends.pytorch_backend import PyTorchTTSBackend
from backend.backends.qwen_predictor_graph import QwenCodePredictorGraph

REPO_ROOT = Path(__file__).resolve().parents[2]


def _differences(
    eager_logits: list[torch.Tensor],
    graph_logits: list[torch.Tensor],
) -> list[dict[str, Any]]:
    rows = []
    for layer, (eager, graph) in enumerate(zip(eager_logits, graph_logits, strict=True)):
        difference = (eager.float() - graph.float()).abs()
        relative = difference / eager.float().abs().clamp_min(1e-6)
        rows.append(
            {
                "residual_codebook": layer + 1,
                "max_abs": float(difference.max().item()),
                "max_relative": float(relative.max().item()),
                "mean_abs": float(difference.mean().item()),
            }
        )
    return rows


def _upstream_trace(
    predictor: Any,
    upstream_generate: Any,
    **kwargs: Any,
) -> tuple[Any, list[torch.Tensor]]:
    logits: list[torch.Tensor | None] = [None] * len(predictor.lm_head)
    hooks = []
    for index, head in enumerate(predictor.lm_head):
        def capture(_module, _inputs, output, index=index):
            logits[index] = output.detach().clone()

        hooks.append(head.register_forward_hook(capture))
    try:
        result = upstream_generate(**kwargs)
    finally:
        for hook in hooks:
            hook.remove()
    if any(value is None for value in logits):
        raise RuntimeError("Upstream CodePredictor trace did not visit every residual head.")
    return result, [value for value in logits if value is not None]


async def run_probe() -> dict[str, Any]:
    os.environ["VOICEBOX_QWEN_CODE_PREDICTOR"] = "upstream"
    os.environ.setdefault("HF_HUB_CACHE", str(REPO_ROOT / "data" / "models"))
    adapter = PyTorchTTSBackend("1.7B")
    await adapter.load_model_async()

    reference_audio = REPO_ROOT / "test data" / "sample1.mp3"
    reference_text = (REPO_ROOT / "test data" / "sample1.txt").read_text(encoding="utf-8").strip()
    corpus = json.loads(
        (REPO_ROOT / "backend" / "benchmarks" / "phase0_corpus.json").read_text(encoding="utf-8")
    )
    item = next(value for value in corpus["texts"] if value["id"] == "short-de-01")
    prompt, _cached = await adapter.create_voice_prompt(
        str(reference_audio),
        reference_text,
        use_cache=True,
    )

    predictor = adapter.model.model.talker.code_predictor
    upstream_generate = predictor.generate
    capture_frames = {0, 64, 128, 192, 256}
    captured: list[dict[str, Any]] = []
    frame = 0

    def capture_generate(*args: Any, **kwargs: Any):
        nonlocal frame
        if frame in capture_frames:
            captured.append(
                {
                    "frame": frame,
                    "inputs_embeds": kwargs["inputs_embeds"].detach().clone(),
                    "kwargs": {
                        "do_sample": bool(kwargs.get("do_sample", False)),
                        "temperature": kwargs.get("temperature"),
                        "top_k": kwargs.get("top_k"),
                        "top_p": kwargs.get("top_p"),
                    },
                }
            )
        frame += 1
        return upstream_generate(*args, **kwargs)

    predictor.generate = capture_generate
    try:
        await adapter.generate(
            item["text"],
            prompt,
            language=item["language"],
            seed=42,
        )
    finally:
        predictor.generate = upstream_generate

    if not captured:
        raise RuntimeError("The seed-42 request did not expose CodePredictor inputs.")
    steps = int(predictor.config.num_code_groups) - 1
    example = captured[0]["inputs_embeds"]
    deterministic = QwenCodePredictorGraph(
        predictor,
        example,
        max_new_tokens=steps,
        do_sample=False,
        temperature=None,
        top_k=None,
        top_p=None,
        capture_diagnostics=True,
    )
    deterministic.capture(warmup_runs=1)
    deterministic_rows = []
    for capture in captured:
        upstream_result, upstream_logits = _upstream_trace(
            predictor,
            upstream_generate,
            inputs_embeds=capture["inputs_embeds"],
            max_new_tokens=steps,
            do_sample=False,
            output_hidden_states=True,
            return_dict_in_generate=True,
        )
        eager_tokens, eager_logits = deterministic.run_eager(capture["inputs_embeds"])
        graph_tokens = deterministic.run(capture["inputs_embeds"])
        torch.cuda.synchronize()
        graph_logits = [value.clone() for value in deterministic.diagnostic_logits]
        layers = _differences(eager_logits, graph_logits)
        upstream_layers = _differences(upstream_logits, graph_logits)
        deterministic_rows.append(
            {
                "frame": capture["frame"],
                "tokens_equal": bool(torch.equal(eager_tokens, graph_tokens)),
                "differing_token_count": int((eager_tokens != graph_tokens).sum().item()),
                "upstream_tokens_equal": bool(
                    torch.equal(upstream_result.sequences, graph_tokens)
                ),
                "upstream_differing_token_count": int(
                    (upstream_result.sequences != graph_tokens).sum().item()
                ),
                "max_abs": max(row["max_abs"] for row in layers),
                "max_relative": max(row["max_relative"] for row in layers),
                "upstream_max_abs": max(row["max_abs"] for row in upstream_layers),
                "upstream_max_relative": max(
                    row["max_relative"] for row in upstream_layers
                ),
                "upstream_first_differing_residual_codebook": next(
                    (
                        row["residual_codebook"]
                        for row in upstream_layers
                        if row["max_abs"] > 0
                    ),
                    None,
                ),
                "layers": layers,
                "upstream_layers": upstream_layers,
            }
        )

    sampling = captured[0]["kwargs"]
    stochastic = QwenCodePredictorGraph(
        predictor,
        example,
        max_new_tokens=steps,
        do_sample=sampling["do_sample"],
        temperature=sampling["temperature"],
        top_k=sampling["top_k"],
        top_p=sampling["top_p"],
        capture_diagnostics=True,
    )
    stochastic.capture(warmup_runs=1)
    stochastic_rows = []
    for seed in (42, 43, 44, 45, 46, 102):
        for capture in captured:
            request_kwargs = {
                "inputs_embeds": capture["inputs_embeds"],
                "max_new_tokens": steps,
                "do_sample": sampling["do_sample"],
                "output_hidden_states": True,
                "return_dict_in_generate": True,
            }
            request_kwargs.update(
                {key: value for key, value in sampling.items() if key != "do_sample" and value is not None}
            )
            manual_seed(seed, adapter.device)
            upstream_tokens = upstream_generate(**request_kwargs).sequences
            manual_seed(seed, adapter.device)
            eager_tokens, _eager_logits = stochastic.run_eager(capture["inputs_embeds"])
            manual_seed(seed, adapter.device)
            graph_tokens = stochastic.run(capture["inputs_embeds"])
            torch.cuda.synchronize()
            stochastic_rows.append(
                {
                    "seed": seed,
                    "frame": capture["frame"],
                    "tokens_equal": bool(torch.equal(eager_tokens, graph_tokens)),
                    "differing_token_count": int((eager_tokens != graph_tokens).sum().item()),
                    "upstream_tokens_equal": bool(torch.equal(upstream_tokens, graph_tokens)),
                    "upstream_differing_token_count": int(
                        (upstream_tokens != graph_tokens).sum().item()
                    ),
                }
            )

    adapter.unload_model()
    return {
        "runtime": {
            "torch": torch.__version__,
            "hip": torch.version.hip,
            "device": torch.cuda.get_device_name(0),
            "dtype": str(example.dtype),
        },
        "request": {
            "text_id": item["id"],
            "seed": 42,
            "captured_frames": [value["frame"] for value in captured],
            "sampling": sampling,
        },
        "deterministic_static_cache_parity": deterministic_rows,
        "stochastic_same_seed_parity": stochastic_rows,
        "fp32": {
            "measured": False,
            "reason": "The installed model weights and captured serving inputs are BF16; converting the full model was outside this Tier-0 probe.",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = asyncio.run(run_probe())
    rendered = json.dumps(result, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
