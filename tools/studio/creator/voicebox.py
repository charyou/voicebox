"""HTTP client for the Voicebox server (contract ``voicebox-http/1``).

The Creator's only way to voices, rendering, transcription and speaker analysis. Nothing here imports an engine.
Pure standard library.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any

PENDING = {"generating", "loading_model", "queued", "pending"}
SOURCE = "studio_creator"
UNREACHABLE_GRACE_S = 180.0  # how long a busy or restarting server may stay silent before a production gives up
FALLBACK_SOURCE = "studio_batch"  # servers that do not know the Creator source yet


class VoiceboxError(RuntimeError):
    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status
        self.code = "voicebox_error"


class Voicebox:
    def __init__(self, base_url: str, opener=urllib.request.urlopen) -> None:
        self.base_url = base_url.rstrip("/")
        self._open = opener
        self._source = SOURCE
        self._batch_of: dict[str, str] = {}  # generation -> its batch: waiting asks once per batch, not once per take

    # ── transport ────────────────────────────────────────────────────────
    def _request(self, method: str, path: str, body: Any = None, *, timeout: float = 60, raw: bool = False,
                 headers: dict | None = None, data: bytes | None = None) -> Any:
        payload = data if data is not None else (json.dumps(body).encode("utf-8") if body is not None else None)
        request_headers = {"Content-Type": "application/json"} if body is not None and data is None else {}
        request_headers.update(headers or {})
        request = urllib.request.Request(f"{self.base_url}{path}", data=payload, method=method, headers=request_headers)
        try:
            with self._open(request, timeout=timeout) as response:
                content = response.read()
                if raw:
                    return content
                return (json.loads(content) if content else {}), getattr(response, "status", 200)
        except urllib.error.HTTPError as error:
            try:
                detail = json.loads(error.read() or b"{}").get("detail")
            except ValueError:
                detail = None
            if isinstance(detail, list):  # FastAPI validation errors
                detail = "; ".join(str(item.get("msg", item)) if isinstance(item, dict) else str(item) for item in detail)
            raise VoiceboxError(str(detail or f"The Voicebox server answered {error.code}."), error.code) from error
        except OSError as error:
            raise VoiceboxError("The Voicebox server is not reachable. Start or restart the backend.", 503) from error

    def _json(self, method: str, path: str, body: Any = None, timeout: float = 60) -> Any:
        return self._request(method, path, body, timeout=timeout)[0]

    # ── voices ───────────────────────────────────────────────────────────
    def healthy(self) -> bool:
        try:
            self._request("GET", "/health", timeout=3)
            return True
        except VoiceboxError:
            return False

    def capabilities(self) -> dict:
        try:
            return self._json("GET", "/studio/capabilities", timeout=10).get("features", {})
        except VoiceboxError:
            return {}

    def profiles(self) -> list[dict]:
        return self._json("GET", "/profiles", timeout=20)

    def profile(self, profile_id: str) -> dict | None:
        try:
            return self._json("GET", f"/profiles/{urllib.parse.quote(profile_id)}", timeout=20)
        except VoiceboxError as error:
            if error.status == 404:
                return None
            raise

    def create_design_draft(self, name: str, language: str, brief: str) -> dict:
        return self._json("POST", "/profiles", {"name": name[:100], "language": language, "voice_type": "designed", "design_prompt": brief[:2000]})

    def keep_voice(self, generation_id: str, name: str, description: str = "", language: str | None = None) -> dict:
        body = {"generation_id": generation_id, "name": name[:100]}
        if description:
            body["description"] = description[:500]
        if language:
            body["language"] = language
        return self._json("POST", "/profiles/from-generation", body, timeout=120)

    def expression_assets(self) -> list[dict]:
        """Events and example performances the server holds for expressive rendering (empty on servers without it)."""
        try:
            return self._json("GET", "/expression/assets", timeout=20).get("assets", [])
        except VoiceboxError:
            return []

    def has_codes(self, generation_id: str) -> bool:
        """Whether the server still holds the acoustic codes of a take (kept with ``keep_codes``)."""
        try:
            return bool(self._json("GET", f"/expression/codes/{urllib.parse.quote(generation_id, safe='')}", timeout=20).get("kept"))
        except VoiceboxError:
            return False

    def model_status(self) -> list[dict]:
        try:
            return self._json("GET", "/models/status", timeout=20).get("models", [])
        except VoiceboxError:
            return []

    # ── rendering ────────────────────────────────────────────────────────
    def batch(self, items: list[dict], engine: str, *, batch_size: int = 4, seed: int | None = None, language: str | None = None,
              mode: str = "upstream", keep_codes: bool = False) -> dict:
        """Queue rows as one request. ``items``: ``{profile_id, text, language, instruct?, speaker?}``.

        The server schedules rows of similar length into tensor batches (a short line padded to a long one wastes
        the whole batch and widens its runaway cap); the returned generations keep the order of ``items``.
        ``mode``: ``upstream`` (the proven path) or ``graph`` (about twice as fast; about 1 % of takes drop words).
        """
        rows = []
        for item in items:
            row = {"profile_id": item["profile_id"], "text": item["text"], "language": item.get("language") or language or "en"}
            if item.get("instruct"):
                row["instruct"] = item["instruct"][:2000]
            if item.get("speaker"):
                row["speaker"] = item["speaker"]
            if item.get("expression"):  # forced frames (experimental, server ADR-0010)
                row["expression"] = item["expression"]
            if seed is not None:
                row["seed"] = seed
            rows.append(row)
        body = {"items": rows, "engine": engine, "batch_size": batch_size if batch_size in (1, 2, 4, 6, 8) else 4,
                "model_size": "1.7B", "optimization_mode": mode if mode in ("upstream", "graph") else "upstream", "normalize": True,
                "sort_by_length": True, "source": self._source}
        if keep_codes:
            body["keep_codes"] = True
        try:
            queued = self._json("POST", "/generate/qwen-batch", body, timeout=120)
        except VoiceboxError as error:
            if error.status == 422 and self._source == SOURCE:
                self._source = body["source"] = FALLBACK_SOURCE
                queued = self._json("POST", "/generate/qwen-batch", body, timeout=120)
            else:
                raise
        for generation in queued.get("generations") or []:
            if queued.get("batch_id") and generation.get("id"):
                self._batch_of[generation["id"]] = queued["batch_id"]
        if len(self._batch_of) > 20000:  # a long session: forget the oldest
            for key in list(self._batch_of)[:10000]:
                del self._batch_of[key]
        return queued

    def generation(self, generation_id: str) -> dict:
        return self._json("GET", f"/history/{urllib.parse.quote(generation_id)}", timeout=20)

    def batch_status(self, batch_id: str) -> list[dict]:
        return self._json("GET", f"/generate/qwen-batch/{urllib.parse.quote(batch_id)}", timeout=20).get("items", [])

    def cancel_batch(self, batch_id: str, generation_ids: list[str]) -> None:
        try:
            self._json("POST", f"/generate/qwen-batch/{urllib.parse.quote(batch_id)}/cancel", {"generation_ids": generation_ids}, timeout=20)
        except VoiceboxError:
            pass  # already finished or gone: nothing left to cancel

    def wait(self, generation_ids: list[str], *, timeout: float = 1800, poll: float = 1.2, cancelled=lambda: False, on_progress=None) -> dict[str, dict]:
        """Poll until every generation is completed or failed. Returns ``{id: history record}``."""
        deadline = time.time() + timeout
        done: dict[str, dict] = {}
        unreachable_since: float | None = None
        while len(done) < len(generation_ids):
            if cancelled():
                break
            # one request per batch for every take of it (a chapter is hundreds of takes: asking per take opened
            # thousands of connections a minute and exhausted the local ports - "server not reachable", 2026-12-01)
            known: dict[str, dict] = {}
            for batch_id in {self._batch_of[g] for g in generation_ids if g not in done and g in self._batch_of}:
                try:
                    known.update({item["id"]: item for item in self.batch_status(batch_id) if isinstance(item, dict) and item.get("id")})
                    unreachable_since = None
                except VoiceboxError as error:
                    if error.status == 503:
                        unreachable_since = unreachable_since or time.time()
                        if time.time() - unreachable_since > UNREACHABLE_GRACE_S:
                            raise
                    else:  # a server without the batch route (or a forgotten batch): ask take by take
                        for generation_id in [g for g, b in self._batch_of.items() if b == batch_id]:
                            del self._batch_of[generation_id]
            for generation_id in generation_ids:
                if generation_id in done:
                    continue
                if generation_id in known:
                    record = known[generation_id]
                    if record.get("status") not in PENDING:
                        done[generation_id] = record
                        if on_progress:
                            on_progress(record)
                    continue
                if generation_id in self._batch_of:
                    continue  # its batch did not answer this round: ask again next round
                try:
                    record = self.generation(generation_id)
                    unreachable_since = None
                except VoiceboxError as error:
                    if error.status == 404:
                        done[generation_id] = {"id": generation_id, "status": "failed", "error": "The take is no longer in the server history."}
                        continue
                    if error.status == 503:
                        # a server that is busy loading a model answers late: one slow answer must not end a
                        # chapter's production; only a server that stays away for minutes does
                        unreachable_since = unreachable_since or time.time()
                        if time.time() - unreachable_since > UNREACHABLE_GRACE_S:
                            raise
                        time.sleep(min(10.0, poll * 4))
                        break
                    continue
                if record.get("status") not in PENDING:
                    done[generation_id] = record
                    if on_progress:
                        on_progress(record)
            if len(done) < len(generation_ids):
                if time.time() > deadline:
                    raise VoiceboxError("Rendering did not finish in time.", 504)
                time.sleep(poll)
        return done

    def audio(self, generation_id: str) -> bytes:
        return self._request("GET", f"/audio/{urllib.parse.quote(generation_id)}", timeout=60, raw=True)

    # ── checks ───────────────────────────────────────────────────────────
    def transcribe(self, wav: bytes, language: str, model: str = "turbo") -> str | None:
        """Text of a take, or ``None`` when no recogniser is ready (the check is then skipped, never guessed)."""
        boundary = f"----voicebox{uuid.uuid4().hex}"
        parts = []
        for name, value in (("language", language), ("model", model)):
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="take.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode())
        parts.append(wav)
        parts.append(f"\r\n--{boundary}--\r\n".encode())
        try:
            payload, status = self._request("POST", "/transcribe", data=b"".join(parts), timeout=180,
                                            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        except VoiceboxError:
            return None
        if status == 202 or payload.get("downloading"):
            return None
        return str(payload.get("text") or "")

    def align(self, wav: bytes, text: str) -> dict | None:
        """When each word of ``text`` is spoken in ``wav`` (server forced alignment), or ``None`` when the server
        cannot align (an older server, no GPU runtime, a failure): word times are then estimated, never invented."""
        boundary = f"----voicebox{uuid.uuid4().hex}"
        parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="text"\r\n\r\n'.encode(), text.encode("utf-8"), b"\r\n",
                 f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="take.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode(),
                 wav, f"\r\n--{boundary}--\r\n".encode()]
        try:
            payload, _status = self._request("POST", "/align", data=b"".join(parts), timeout=180,
                                             headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        except VoiceboxError:
            return None
        return payload if isinstance(payload.get("words"), list) else None

    def similarity(self, generation_id: str, profile_id: str) -> float | None:
        """Speaker similarity of a take to a saved voice (centred cosine; an automated estimate)."""
        try:
            payload = self._json("POST", "/voices/similarity", {"a": {"generation_id": generation_id}, "b": {"profile_id": profile_id}}, timeout=60)
        except VoiceboxError:
            return None
        value = payload.get("centred")
        if value is None:
            value = payload.get("raw_cosine")
        return round(float(value), 3) if isinstance(value, (int, float)) else None

    def analysis(self, generation_id: str) -> dict | None:
        try:
            return self._json("GET", f"/voices/analysis/{urllib.parse.quote(generation_id)}", timeout=60)
        except VoiceboxError:
            return None
