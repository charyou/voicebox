from __future__ import annotations

import pytest
from pydantic import ValidationError

from backend.backends.pytorch_backend import PyTorchTTSBackend
from backend.models import GenerationRequest
from backend.services.generation import (
    _looks_like_device_event,
    _prepare_qwen_optimization_mode,
    _qwen_runtime_events,
)


class _FakeQwenBackend:
    def __init__(self, requested: str | None, *, loaded: bool = True) -> None:
        self.code_predictor_status = {"requested": requested} if requested else None
        self._loaded = loaded
        self.unload_count = 0

    def is_loaded(self) -> bool:
        return self._loaded

    def unload_model(self) -> None:
        self._loaded = False
        self.unload_count += 1


def test_generation_request_accepts_only_product_qwen_modes() -> None:
    request = GenerationRequest(
        profile_id="profile",
        text="Matched blind test",
        optimization_mode="graph",
    )
    assert request.optimization_mode == "graph"

    with pytest.raises(ValidationError):
        GenerationRequest(
            profile_id="profile",
            text="Research mode must not leak into the UI",
            optimization_mode="full-graph",
        )


def test_mode_switch_reloads_only_when_requested_mode_changes(monkeypatch) -> None:
    monkeypatch.delenv("VOICEBOX_QWEN_CODE_PREDICTOR", raising=False)
    resident = _FakeQwenBackend("graph")
    _prepare_qwen_optimization_mode(resident, "graph")
    assert resident.unload_count == 0

    _prepare_qwen_optimization_mode(resident, "upstream")
    assert resident.unload_count == 1


def test_runtime_events_report_request_local_fallbacks_and_device_disable() -> None:
    before = {
        "fallback_count": 4,
        "talker_graph_fallback_count": 1,
        "runtime_disabled": False,
        "talker_graph_runtime_disabled": False,
    }
    after = {
        "fallback_count": 5,
        "last_fallback_reason": "Graph runtime failure (HIPError: device lost)",
        "talker_graph_fallback_count": 1,
        "runtime_disabled": True,
        "runtime_disabled_reason": "HIPError: device lost",
        "talker_graph_runtime_disabled": False,
    }

    events = _qwen_runtime_events(before, after)
    assert any(event.startswith("Fallback: CodePredictor") for event in events)
    assert any(event.startswith("Device event:") for event in events)


@pytest.mark.parametrize(
    "message",
    [
        "HIPError: invalid device context",
        "captured graph canary changed",
        "device reset while replaying",
        "Graph device/context health failure",
    ],
)
def test_device_event_detection(message: str) -> None:
    assert _looks_like_device_event(message)


def test_unrelated_generation_error_is_not_a_device_event() -> None:
    assert not _looks_like_device_event("Reference transcript is empty")


@pytest.mark.asyncio
async def test_qwen_adapter_records_exact_generated_acoustic_frames(monkeypatch) -> None:
    class Code:
        def __init__(self, frames: int) -> None:
            self.shape = (frames, 16)

    class Internal:
        def generate(self):
            return [Code(3), Code(4)], None

    class Model:
        def __init__(self) -> None:
            self.model = Internal()

        def generate_voice_clone(self, **_kwargs):
            self.model.generate()
            return ["audio"], 24_000

    adapter = PyTorchTTSBackend.__new__(PyTorchTTSBackend)
    adapter.model = Model()
    adapter.device = "cpu"
    adapter.request_acoustic_frames = 0

    async def loaded(_size=None):
        return None

    adapter.load_model_async = loaded
    monkeypatch.setattr(
        "backend.backends.qwen_optimizations.execute_with_qwen_code_predictor_fallback",
        lambda _model, _device, request: request(),
    )

    audio, sample_rate = await adapter.generate("hello", {}, seed=42)
    assert audio == "audio"
    assert sample_rate == 24_000
    assert adapter.request_acoustic_frames == 7
