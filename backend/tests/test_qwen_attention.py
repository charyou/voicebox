from unittest.mock import patch

import pytest

from backend.backends.base import QWEN_ATTENTION_ENV, get_qwen_attention_implementation


@pytest.mark.parametrize("device", ["cpu", "xpu", "mps", object()])
def test_qwen_attention_auto_preserves_non_cuda_default(device, monkeypatch):
    monkeypatch.delenv(QWEN_ATTENTION_ENV, raising=False)

    assert get_qwen_attention_implementation(device) is None


def test_qwen_attention_auto_selects_sdpa_for_cuda_and_rocm_frontend(monkeypatch):
    monkeypatch.setenv(QWEN_ATTENTION_ENV, "auto")

    assert get_qwen_attention_implementation("cuda") == "sdpa"


@pytest.mark.parametrize("implementation", ["eager", "sdpa", "flash_attention_2"])
def test_qwen_attention_explicit_override(implementation, monkeypatch):
    monkeypatch.setenv(QWEN_ATTENTION_ENV, implementation)

    assert get_qwen_attention_implementation("cpu") == implementation


def test_qwen_attention_rejects_unknown_value(monkeypatch):
    monkeypatch.setenv(QWEN_ATTENTION_ENV, "fastest")

    with pytest.raises(ValueError, match=QWEN_ATTENTION_ENV):
        get_qwen_attention_implementation("cuda")


def test_qwen_attention_environment_name_is_stable():
    with patch.dict("os.environ", {QWEN_ATTENTION_ENV: "sdpa"}, clear=False):
        assert get_qwen_attention_implementation("cuda") == "sdpa"
