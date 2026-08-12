"""Short masked-SDPA GQA A/B probe for the active Qwen ROCm shapes."""

from __future__ import annotations

import argparse
import json
import statistics
import time

import torch
import torch.nn.functional as functional


def _repeat_kv(hidden: torch.Tensor, repeats: int) -> torch.Tensor:
    batch, heads, length, head_dim = hidden.shape
    return (
        hidden[:, :, None, :, :]
        .expand(batch, heads, repeats, length, head_dim)
        .reshape(batch, heads * repeats, length, head_dim)
    )


def _measure(operation, *, iterations: int, repeats: int) -> list[float]:
    for _ in range(5):
        operation()
    torch.cuda.synchronize()
    samples: list[float] = []
    for _ in range(repeats):
        started = time.perf_counter()
        for _ in range(iterations):
            operation()
        torch.cuda.synchronize()
        samples.append((time.perf_counter() - started) * 1000 / iterations)
    return samples


def run_probe(*, iterations: int = 20, repeats: int = 7) -> dict:
    if not torch.cuda.is_available():
        raise RuntimeError("The GQA probe requires the CUDA/HIP device namespace.")
    device = torch.device("cuda")
    dtype = torch.bfloat16
    cases = [
        ("decode-64", 1, 64),
        ("decode-256", 1, 256),
        ("decode-1024", 1, 1024),
        ("prefill-128", 128, 128),
    ]
    rows = []
    with torch.inference_mode():
        for name, query_length, key_length in cases:
            query = torch.randn(1, 16, query_length, 128, device=device, dtype=dtype)
            key = torch.randn(1, 8, key_length, 128, device=device, dtype=dtype)
            value = torch.randn_like(key)
            mask = torch.zeros(
                1,
                1,
                query_length,
                key_length,
                device=device,
                dtype=dtype,
            )

            def repeated(query=query, key=key, value=value, mask=mask):
                return functional.scaled_dot_product_attention(
                    query,
                    _repeat_kv(key, 2),
                    _repeat_kv(value, 2),
                    attn_mask=mask,
                    is_causal=False,
                )

            def native_gqa(query=query, key=key, value=value, mask=mask):
                return functional.scaled_dot_product_attention(
                    query,
                    key,
                    value,
                    attn_mask=mask,
                    is_causal=False,
                    enable_gqa=True,
                )

            reference = repeated()
            candidate = native_gqa()
            repeated_ms = _measure(repeated, iterations=iterations, repeats=repeats)
            native_ms = _measure(native_gqa, iterations=iterations, repeats=repeats)
            repeated_median = statistics.median(repeated_ms)
            native_median = statistics.median(native_ms)
            rows.append(
                {
                    "case": name,
                    "query_length": query_length,
                    "key_length": key_length,
                    "repeat_kv_median_ms": repeated_median,
                    "native_gqa_median_ms": native_median,
                    "native_gqa_speedup": repeated_median / native_median,
                    "max_abs_difference": float((reference - candidate).abs().max().item()),
                    "repeat_kv_samples_ms": repeated_ms,
                    "native_gqa_samples_ms": native_ms,
                }
            )
    return {
        "torch": torch.__version__,
        "hip": torch.version.hip,
        "device": torch.cuda.get_device_name(0),
        "dtype": str(dtype),
        "attention_shape": {"query_heads": 16, "kv_heads": 8, "head_dim": 128},
        "masked": True,
        "iterations": iterations,
        "repeats": repeats,
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--iterations", type=int, default=20)
    parser.add_argument("--repeats", type=int, default=7)
    args = parser.parse_args()
    print(json.dumps(run_probe(iterations=args.iterations, repeats=args.repeats), indent=2))


if __name__ == "__main__":
    main()
