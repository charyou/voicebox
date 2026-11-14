"""Model knowledge packs ("engine guides").

Each engine/model has its own prompting conventions and limits (how to write a
VoiceDesign description, which delivery directions CustomVoice follows, what a
good clone reference is). That knowledge is engine-owned, versioned with the
model, and consumed by several clients: the Studio assistant (as LLM context),
MCP agents (who write instructs themselves) and humans. One home avoids copies
drifting apart (ADR-0005).

Guides are Markdown files in ``backend/engine_guides`` with a small front-matter
block. Updating knowledge is a data change, not a code change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

GUIDE_DIR = Path(__file__).resolve().parent.parent / "engine_guides"
_FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)


@dataclass(frozen=True)
class EngineGuide:
    id: str
    title: str
    engine: str
    purpose: str
    models: tuple[str, ...] = ()
    package: str | None = None
    checked: str | None = None
    evidence: str | None = None
    body: str = field(default="", repr=False)

    def summary(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "engine": self.engine,
            "purpose": self.purpose,
            "models": list(self.models),
            "package": self.package,
            "checked": self.checked,
            "evidence": self.evidence,
            "chars": len(self.body),
        }


def parse_guide(text: str, fallback_id: str) -> EngineGuide:
    meta: dict[str, str] = {}
    match = _FRONT_MATTER.match(text)
    body = text
    if match:
        body = text[match.end() :]
        for line in match.group(1).splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                meta[key.strip()] = value.strip()
    models = tuple(m.strip() for m in meta.get("models", "").split(",") if m.strip())
    return EngineGuide(
        id=meta.get("id", fallback_id),
        title=meta.get("title", fallback_id),
        engine=meta.get("engine", ""),
        purpose=meta.get("purpose", "general"),
        models=models,
        package=meta.get("package") or None,
        checked=meta.get("checked") or None,
        evidence=meta.get("evidence") or None,
        body=body.strip() + "\n",
    )


@lru_cache(maxsize=1)
def _load_all(directory: str = str(GUIDE_DIR)) -> tuple[EngineGuide, ...]:
    root = Path(directory)
    if not root.is_dir():
        return ()
    return tuple(
        parse_guide(path.read_text(encoding="utf-8"), path.stem)
        for path in sorted(root.glob("*.md"))
    )


def list_guides(engine: str | None = None, purpose: str | None = None) -> list[EngineGuide]:
    return [
        guide
        for guide in _load_all()
        if (engine is None or guide.engine == engine) and (purpose is None or guide.purpose == purpose)
    ]


def get_guide(guide_id: str) -> EngineGuide | None:
    return next((guide for guide in _load_all() if guide.id == guide_id), None)


def reload_guides() -> None:
    _load_all.cache_clear()
