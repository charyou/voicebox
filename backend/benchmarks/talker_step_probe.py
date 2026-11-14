"""Count Talker decode steps vs returned frames (does generation stop at EOS?).

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.talker_step_probe --checkpoint custom_voice
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEXT = "Ich muss Ihnen etwas erzählen. Gestern Abend, kurz nach neun, stand plötzlich ein Fremder vor meiner Tür."
REPOS = {
    "custom_voice": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
    "base": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
    "voice_design": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", choices=sorted(REPOS), default="custom_voice")
    parser.add_argument("--max-new-tokens", type=int, nargs="*", default=[457, 2048])
    args = parser.parse_args()
    os.environ.setdefault("HF_HUB_CACHE", str(REPO / "data" / "models"))
    import torch
    from qwen_tts import Qwen3TTSModel

    sys.path.insert(0, str(REPO))
    model = Qwen3TTSModel.from_pretrained(REPOS[args.checkpoint], device_map="cuda", torch_dtype=torch.bfloat16,
                                          attn_implementation="sdpa", cache_dir=os.environ["HF_HUB_CACHE"])
    talker = model.model.talker
    steps = {"n": 0}
    # A hook, not a forward patch: HF generate validates kwargs against forward's signature.
    talker.register_forward_hook(lambda *_: steps.__setitem__("n", steps["n"] + 1))

    def render(max_new_tokens: int):
        torch.manual_seed(7)
        steps["n"] = 0
        torch.cuda.synchronize()
        t = time.perf_counter()
        if args.checkpoint == "custom_voice":
            wavs, sr = model.generate_custom_voice(text=TEXT, speaker="Ryan", language="german", max_new_tokens=max_new_tokens)
        elif args.checkpoint == "voice_design":
            wavs, sr = model.generate_voice_design(text=TEXT, instruct="A calm man in his forties.", language="german", max_new_tokens=max_new_tokens)
        else:
            prompt = model.create_voice_clone_prompt(ref_audio=str(REPO / "test data" / "sample 2.mp3"), x_vector_only_mode=True)
            wavs, sr = model.generate_voice_clone(text=TEXT, language="german", voice_clone_prompt=prompt, max_new_tokens=max_new_tokens)
        torch.cuda.synchronize()
        wall = time.perf_counter() - t
        frames = round(len(wavs[0]) / sr * 12.5)
        print(f"{args.checkpoint} max_new_tokens={max_new_tokens}: talker forward calls={steps['n']} frames={frames} wall={wall:.1f}s", flush=True)

    render(64)  # warmup
    for value in args.max_new_tokens:
        render(value)


if __name__ == "__main__":
    main()
