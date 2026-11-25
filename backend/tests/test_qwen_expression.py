"""Forced frames (ADR-0010): the forcing logic, the hook around a generate call, the code and asset store.

No model is loaded: the Talker and the CodePredictor are small stand-ins that sample from the scores they are
handed, exactly as the Hugging Face generation loop calls a ``LogitsProcessor``.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
import torch

from backend.backends import qwen_expression as qe

VOCAB = 64


def performance(frames: int, start: int = 1) -> torch.Tensor:
    """Distinct codes per frame and codebook so a replay can be recognised."""
    return (torch.arange(frames * 16).reshape(frames, 16) + start) % VOCAB


class FakePredictor:
    """Samples 15 residual codes per row; honours a logits processor the way ``generate`` does."""

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, *, inputs_embeds, logits_processor=None, **_kwargs):
        self.calls += 1
        batch = inputs_embeds.shape[0]
        sequences = torch.zeros(batch, 15, dtype=torch.long)
        for position in range(15):
            scores = torch.zeros(batch, VOCAB)
            scores[:, 60] = 5.0  # what the "model" would say on its own
            if logits_processor:
                for processor in logits_processor:
                    scores = processor(None, scores)
            sequences[:, position] = scores.argmax(dim=-1)
        return SimpleNamespace(sequences=sequences)


class FakeTalker:
    def __init__(self) -> None:
        self.code_predictor = FakePredictor()

    def generate(self, *, batch: int, steps: int, logits_processor=None, **_kwargs):
        frames = []
        for _step in range(steps):
            scores = torch.zeros(batch, VOCAB)
            scores[:, 61] = 5.0
            for processor in logits_processor or []:
                scores = processor(None, scores)
            code0 = scores.argmax(dim=-1, keepdim=True)
            residual = self.code_predictor.generate(inputs_embeds=torch.zeros(batch, 1, 4)).sequences
            frames.append(torch.cat([code0, residual], dim=-1))
        return torch.stack(frames, dim=1)  # (batch, steps, 16)


def wrapper():
    return SimpleNamespace(model=SimpleNamespace(talker=FakeTalker()))


def test_a_performance_is_transferred_with_two_codebooks_and_the_rest_is_the_rows_own():
    model = wrapper()
    source = performance(5)
    control = qe.ForcedFrames([qe.RowExpression(source, books=2, replay=True), None])
    with qe.forced_frames(model, control):
        codes = model.model.talker.generate(batch=2, steps=7)
    first, second = codes[0], codes[1]
    assert torch.equal(first[:5, :2], source[:, :2])  # the performance: codebooks 0 and 1
    assert torch.all(first[:5, 2:] == 60)  # the speaker: sampled, not replayed
    assert torch.all(first[5:, 0] == 61)  # after the performance the row is free again
    assert torch.all(second[:, 0] == 61)  # a row without an expression is untouched
    assert torch.all(second[:, 1:] == 60)
    cut = qe.cut_replays([first, second], control.rows)
    assert cut[0].shape[0] == 5  # a replayed row ends where its performance ends
    assert cut[1].shape[0] == 7


def test_an_event_prefix_replays_all_sixteen_codebooks_and_skips_the_predictor_when_every_row_does():
    model = wrapper()
    laugh = performance(3, start=7)
    control = qe.ForcedFrames([qe.RowExpression(laugh, books=16, replay=False)] * 2)
    with qe.forced_frames(model, control):
        codes = model.model.talker.generate(batch=2, steps=6)
    assert torch.equal(codes[0, :3], laugh)
    assert torch.equal(codes[1, :3], laugh)
    assert torch.all(codes[:, 3:, 0] == 61)
    assert torch.all(codes[:, 3:, 1:] == 60)
    assert model.model.talker.code_predictor.calls == 3  # only the three frames after the prefix
    assert control.predictor_calls == 3


def test_an_exact_prefix_next_to_a_free_row_still_lands_exactly():
    model = wrapper()
    laugh = performance(2, start=3)
    control = qe.ForcedFrames([qe.RowExpression(laugh, books=16, replay=False), None])
    with qe.forced_frames(model, control):
        codes = model.model.talker.generate(batch=2, steps=4)
    assert torch.equal(codes[0, :2], laugh)
    assert torch.all(codes[1, :, 1:] == 60)


def test_the_hooks_are_removed_after_the_call_even_when_it_fails():
    model = wrapper()
    talker = model.model.talker
    original_talker, original_predictor = talker.generate, talker.code_predictor.generate
    control = qe.ForcedFrames([qe.RowExpression(performance(2))])
    seen = []

    def failing_call() -> None:
        with qe.forced_frames(model, control):
            seen.append(talker.generate != original_talker)
            raise RuntimeError("generation failed")

    with pytest.raises(RuntimeError):
        failing_call()
    assert seen == [True]
    assert talker.generate == original_talker
    assert talker.code_predictor.generate == original_predictor
    with qe.forced_frames(model, qe.ForcedFrames([None, None])):  # nothing to force: nothing is patched
        assert talker.generate == original_talker


def test_budgets_follow_the_harness_rule():
    replay = qe.RowExpression(performance(40), replay=True)
    prefix = qe.RowExpression(performance(12), books=16, replay=False)
    assert qe.frame_budget([replay, replay], 300) == 40  # a replay batch stops with its longest performance
    assert qe.frame_budget([prefix, None], 300) == 312  # a prefix needs room on top of the text budget
    assert qe.frame_budget([None, None], 300) == 300
    assert qe.frame_budget([prefix], None) is None


def test_expressions_are_validated():
    with pytest.raises(ValueError, match="shape"):
        qe.RowExpression(torch.zeros(4, 8))
    with pytest.raises(ValueError, match="books"):
        qe.RowExpression(performance(3), books=17)
    assert qe.RowExpression(np.ones((3, 16), dtype=np.int16)).frames == 3


def test_codes_and_assets_round_trip(tmp_path, monkeypatch):
    from backend import config
    from backend.services import expression

    monkeypatch.setattr(config, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(config, "get_generations_dir", lambda: tmp_path / "generations")
    codes = performance(30).numpy()
    expression.save_codes("take-1", codes)
    assert expression.has_codes("take-1")
    assert np.array_equal(expression.load_codes("take-1"), codes)
    with pytest.raises(expression.ExpressionError) as missing:
        expression.load_codes("take-2")
    assert missing.value.status == 404

    asset = expression.asset_from_generation("take-1", register="laugh", start_s=0.0, end_s=0.8, label="A laugh", gender="f")
    assert asset["frames"] == 10
    assert asset["source"]["generation_id"] == "take-1"
    assert [a["id"] for a in expression.list_assets()] == [asset["id"]]
    resolved, note = expression.resolve({"asset": asset["id"], "books": 16, "mode": "prefix"})
    assert np.array_equal(resolved, codes[:10])
    assert note == {"asset": asset["id"], "books": 16, "mode": "prefix", "frames": 10}
    resolved, note = expression.resolve({"generation_id": "take-1", "max_frames": 12})
    assert resolved.shape == (12, 16)
    assert (note["books"], note["mode"]) == (2, "replay")
    with pytest.raises(expression.ExpressionError):
        expression.resolve({"books": 2})
    with pytest.raises(expression.ExpressionError):
        expression.save_asset(np.zeros((3, 4)), register="laugh")
    with pytest.raises(expression.ExpressionError):
        expression.codes_path("../escape")
    expression.delete_asset(asset["id"])
    assert expression.list_assets() == []


def test_a_batch_request_carries_expressions_only_where_they_can_run():
    from backend import models

    request = models.QwenBatchRequest(
        engine="qwen_hybrid", keep_codes=True,
        items=[{"profile_id": "p", "text": "Hello.", "expression": {"generation_id": "take-1", "books": 2}}],
    )
    assert request.items[0].expression.mode == "replay"
    with pytest.raises(ValueError, match="exactly one source"):
        models.ExpressionSpec(generation_id="a", asset="b")
    with pytest.raises(ValueError, match="exactly one source"):
        models.ExpressionSpec()
    assert models.QwenBatchRequest(items=[{"profile_id": "p", "text": "Hi"}]).keep_codes is False
