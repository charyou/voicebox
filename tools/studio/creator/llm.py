"""Assistant access for the Creator: one ``json`` / ``text`` call, two kinds of provider.

* ``chatgpt`` - the Studio assistant's "Sign in with ChatGPT" session (``assist.ChatGPTSession``), no API key.
* ``api``     - any OpenAI-compatible chat-completions endpoint with the user's own key (OpenAI, OpenRouter, a local
  server, ...). The key is stored like the ChatGPT tokens: only in the companion, DPAPI-encrypted, never returned.

Tasks name what a call is for (``understand``, ``direct``, ``cast``, ``write``, ``revise``, ``quick``); a model can
be set per task, otherwise the provider's default is used. Only text ever leaves the machine - never audio, never
reference transcripts (ADR-0004). Every call is recorded in a small in-memory log the UI can show.

Pure standard library.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

TASKS = ("understand", "direct", "cast", "write", "revise", "quick")
MAX_CHARS = 120_000


class LLMError(RuntimeError):
    def __init__(self, message: str, status: int = 502, code: str = "assistant_failed") -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def extract_json(text: str) -> Any:
    """The first complete JSON value in a model reply (code fences, prose before or after are tolerated)."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.+?)```", text, flags=re.DOTALL)
    candidates = [fenced.group(1)] if fenced else []
    candidates.append(text)
    for candidate in candidates:
        candidate = candidate.strip()
        try:
            return json.loads(candidate)
        except ValueError:
            pass
        start = min((i for i in (candidate.find("{"), candidate.find("[")) if i >= 0), default=-1)
        if start < 0:
            continue
        try:
            value, _end = json.JSONDecoder().raw_decode(candidate[start:])
            return value
        except ValueError:
            repaired = re.sub(r",\s*([}\]])", r"\1", candidate[start:])  # trailing commas
            try:
                value, _end = json.JSONDecoder().raw_decode(repaired)
                return value
            except ValueError:
                continue
    raise ValueError("no JSON object in the reply")


class Assistant:
    """What the director and the service call. ``studio_assistant`` is ``assist.StudioAssistant``."""

    def __init__(self, studio_assistant: Any, assist_module: Any, settings_path: Path, opener=urllib.request.urlopen) -> None:
        self.studio = studio_assistant
        self.assist = assist_module
        self.settings_path = Path(settings_path)
        self._open = opener
        self._lock = threading.RLock()
        self._calls: list[dict] = []
        directory = getattr(getattr(studio_assistant, "chatgpt", None), "store", None)
        self._secret_path = (directory.directory if directory is not None else self.settings_path.parent) / "creator-provider.bin"

    # ── settings ─────────────────────────────────────────────────────────
    def _settings(self) -> dict:
        try:
            value = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            value = {}
        value.setdefault("provider", "auto")
        value.setdefault("models", {})
        value.setdefault("api", {"base_url": "", "model": ""})
        return value

    def _save_settings(self, settings: dict) -> None:
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.settings_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(settings, indent=1), encoding="utf-8")
        temporary.replace(self.settings_path)

    def _api_key(self) -> str:
        try:
            raw = self._secret_path.read_bytes()
        except OSError:
            return ""
        try:
            if hasattr(self.assist, "_dpapi") and __import__("sys").platform == "win32":
                raw = self.assist._dpapi(raw, protect=False)
            return str(json.loads(raw.decode("utf-8")).get("api_key") or "")
        except (OSError, ValueError):
            return ""

    def _store_api_key(self, key: str) -> None:
        if not key:
            self._secret_path.unlink(missing_ok=True)
            return
        raw = json.dumps({"api_key": key}).encode("utf-8")
        if hasattr(self.assist, "_dpapi") and __import__("sys").platform == "win32":
            raw = self.assist._dpapi(raw, protect=True)
        self._secret_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._secret_path.with_suffix(".tmp")
        temporary.write_bytes(raw)
        temporary.replace(self._secret_path)

    def configure(self, payload: dict) -> dict:
        with self._lock:
            settings = self._settings()
            if payload.get("provider") in {"auto", "chatgpt", "api"}:
                settings["provider"] = payload["provider"]
            if isinstance(payload.get("models"), dict):
                for task, model in payload["models"].items():
                    if task in TASKS or task == "default":
                        if model:
                            settings["models"][task] = str(model)[:120]
                        else:
                            settings["models"].pop(task, None)
            api = payload.get("api")
            if isinstance(api, dict):
                if "base_url" in api:
                    url = str(api.get("base_url") or "").strip().rstrip("/")
                    if url and not re.match(r"^https?://", url):
                        raise LLMError("The API address must start with http:// or https://.", 400, "invalid_request")
                    settings["api"]["base_url"] = url
                if "model" in api:
                    settings["api"]["model"] = str(api.get("model") or "").strip()[:120]
                if "api_key" in api:  # an empty string removes the stored key
                    self._store_api_key(str(api.get("api_key") or "").strip())
            self._save_settings(settings)
        return self.status()

    def status(self) -> dict:
        settings = self._settings()
        chatgpt = self.studio.chatgpt.status() if self.studio is not None else {"signed_in": False}
        models: list[str] = []
        if chatgpt.get("signed_in"):
            try:
                models = self.studio.chatgpt.models()
            except Exception:  # noqa: BLE001 - the list is a convenience; a failed lookup must not hide the status
                models = []
        key = self._api_key()
        api_ready = bool(key and settings["api"].get("base_url") and settings["api"].get("model"))
        active = self._active(settings, bool(chatgpt.get("signed_in")), api_ready)
        return {
            "provider": settings["provider"], "active": active, "ready": active is not None,
            "chatgpt": {"signed_in": bool(chatgpt.get("signed_in")), "email": chatgpt.get("email"), "models": models,
                        "default_model": chatgpt.get("model") or (models[0] if models else None), "last_error": chatgpt.get("last_error")},
            "api": {"base_url": settings["api"].get("base_url", ""), "model": settings["api"].get("model", ""),
                    "key_stored": bool(key), "key_hint": f"…{key[-4:]}" if len(key) >= 8 else ""},
            "models": settings["models"], "tasks": list(TASKS),
            "sends": "Only text (your script, character notes, directions). Never audio or voice recordings.",
            "recent": self._calls[-12:],
        }

    @staticmethod
    def _active(settings: dict, chatgpt_ready: bool, api_ready: bool) -> str | None:
        if settings["provider"] == "chatgpt":
            return "chatgpt" if chatgpt_ready else None
        if settings["provider"] == "api":
            return "api" if api_ready else None
        return "chatgpt" if chatgpt_ready else ("api" if api_ready else None)

    # ── calls ────────────────────────────────────────────────────────────
    def text(self, task: str, instructions: str, prompt: str) -> str:
        if len(instructions) + len(prompt) > MAX_CHARS:
            raise LLMError("This passage is too long for one assistant call.", 400, "too_long")
        settings = self._settings()
        chatgpt_ready = bool(self.studio is not None and self.studio.chatgpt.status().get("signed_in"))
        api_ready = bool(self._api_key() and settings["api"].get("base_url") and settings["api"].get("model"))
        active = self._active(settings, chatgpt_ready, api_ready)
        if active is None:
            raise LLMError("Connect ChatGPT (or add an API key) to let the assistant write, interpret and direct.", 401, "assistant_required")
        started = time.time()
        model = settings["models"].get(task) or settings["models"].get("default")
        try:
            if active == "chatgpt":
                output, used = self.studio.chatgpt.respond(instructions, prompt, model or None)
            else:
                used = model or settings["api"]["model"]
                output = self._chat_completion(settings["api"]["base_url"], self._api_key(), used, instructions, prompt)
        except LLMError:
            raise
        except Exception as error:
            status = getattr(error, "status", 502)
            raise LLMError(str(error) or type(error).__name__, status if isinstance(status, int) else 502,
                           getattr(error, "code", "assistant_failed")) from error
        record = {"at": time.strftime("%H:%M:%S"), "task": task, "provider": active, "model": used,
                  "chars_in": len(instructions) + len(prompt), "chars_out": len(output), "seconds": round(time.time() - started, 1)}
        with self._lock:
            self._calls.append(record)
            del self._calls[:-60]
        return output

    def json(self, task: str, instructions: str, prompt: str, required: tuple[str, ...] = ()) -> dict:
        """A JSON object from the assistant. One repair round when the reply does not parse or lacks a key."""
        rules = instructions.rstrip() + "\n\nReply with one JSON object and nothing else: no prose, no code fence."
        last = ""
        for attempt in range(2):
            ask = prompt if attempt == 0 else (
                f"{prompt}\n\nYour previous reply could not be used ({last}). Reply again with the complete, valid JSON object only."
            )
            reply = self.text(task, rules, ask)
            try:
                value = extract_json(reply)
            except ValueError as error:
                last = str(error)
                continue
            if not isinstance(value, dict):
                last = "the reply was not a JSON object"
                continue
            missing = [key for key in required if key not in value]
            if missing:
                last = f"missing keys: {', '.join(missing)}"
                continue
            return value
        raise LLMError(f"The assistant did not return usable structured output ({last}).", 502, "bad_output")

    def _chat_completion(self, base_url: str, key: str, model: str, instructions: str, prompt: str) -> str:
        body = json.dumps({
            "model": model,
            "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": prompt}],
        }).encode("utf-8")
        request = urllib.request.Request(
            f"{base_url}/chat/completions", data=body, method="POST",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        try:
            with self._open(request, timeout=300) as response:
                payload = json.loads(response.read())
        except urllib.error.HTTPError as error:
            try:
                detail = json.loads(error.read() or b"{}")
            except ValueError:
                detail = {}
            err = detail.get("error") if isinstance(detail.get("error"), dict) else {}
            raise LLMError(str(err.get("message") or f"The API answered {error.code}."), error.code, str(err.get("code") or f"http_{error.code}")) from error
        except OSError as error:
            raise LLMError(f"The API is not reachable: {error}", 503, "api_unreachable") from error
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise LLMError("The API returned no message.", 502, "bad_output") from error
        if isinstance(content, list):  # some servers return content parts
            content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
        return str(content or "")
