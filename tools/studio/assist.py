"""Studio assistant: one text-completion function with two execution paths.

Studio owns *what* to ask (prompts are product logic in the React app); this
companion module owns *how* to run it and every credential involved:

- ``chatgpt`` (preferred when connected): "Sign in with ChatGPT" open-source
  token sharing — OAuth 2.0 authorization code + PKCE over a 127.0.0.1
  loopback callback, then the OpenAI Responses API billed to the user's
  ChatGPT plan. No API key.
- ``local`` (fallback): the Voicebox server's local Qwen3 LLM over HTTP
  (``/llm/generate``). Small and on the shared GPU, so it is never chosen
  silently while ChatGPT is connected.

Security contract (see docs/adr/0004-studio-assistant-llm.md):
- tokens live only in this process and in one encrypted file (Windows DPAPI,
  current-user scope; 0600 plaintext elsewhere), written atomically;
- tokens never reach the browser, URLs, logs, the repository, or backups;
- only the text Studio explicitly sends for a request leaves the machine.

Only the Python standard library is used so the launcher stays dependency-free.
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

AUTH_BASE = "https://auth.openai.com"
AUTHORIZE_URL = f"{AUTH_BASE}/api/accounts/authorize"
TOKEN_URL = f"{AUTH_BASE}/api/accounts/oauth/token"
DISCOVERY_URL = f"{AUTH_BASE}/.well-known/openid-configuration"
API_BASE = "https://api.openai.com/v1"
RESOURCE = "https://api.openai.com/v1"
SCOPE = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
DYNAMIC_CLIENT_ID = "dynamic_agent_client"
AGENT_NAME = "Voicebox Studio"
CALLBACK_PATH = "/auth/callback"
PREFERRED_CALLBACK_PORT = 1455
SIGN_IN_TIMEOUT_SECONDS = 600
REFRESH_MARGIN_SECONDS = 120
MAX_INPUT_CHARS = 20_000


class AssistError(RuntimeError):
    """User-presentable failure with a stable code for the UI."""

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


# ── encrypted credential storage ────────────────────────────────────────


def state_dir() -> Path:
    override = os.environ.get("VOICEBOX_STUDIO_STATE_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "VoiceboxStudio"
    return Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")) / "voicebox-studio"


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    buffer = ctypes.create_string_buffer(data, len(data))
    source = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    target = _Blob()
    function = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = function(ctypes.byref(source), None, None, None, None, 0x01, ctypes.byref(target))  # UI_FORBIDDEN
    if not ok:
        raise OSError("Windows DPAPI could not process the Studio credential file")
    try:
        return ctypes.string_at(target.pbData, target.cbData)
    finally:
        kernel32.LocalFree(target.pbData)


class CredentialStore:
    """One encrypted JSON document per OS user."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or state_dir()
        self.path = self.directory / ("chatgpt-credentials.bin" if sys.platform == "win32" else "chatgpt-credentials.json")

    def load(self) -> dict[str, Any] | None:
        if not self.path.is_file():
            return None
        raw = self.path.read_bytes()
        if sys.platform == "win32":
            raw = _dpapi(raw, protect=False)
        try:
            value = json.loads(raw.decode("utf-8"))
        except ValueError:
            return None
        return value if isinstance(value, dict) else None

    def save(self, credentials: dict[str, Any]) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(credentials).encode("utf-8")
        if sys.platform == "win32":
            raw = _dpapi(raw, protect=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_bytes(raw)
        if sys.platform != "win32":
            os.chmod(temporary, 0o600)
        os.replace(temporary, self.path)

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)

    def host_id(self) -> str:
        """Stable per-install ``ext_agent_host_id`` (an identifier, not a secret)."""
        path = self.directory / "host-id"
        if path.is_file():
            value = path.read_text(encoding="utf-8").strip()
            if value.startswith("urn:uuid:"):
                return value
        self.directory.mkdir(parents=True, exist_ok=True)
        value = f"urn:uuid:{uuid.uuid4()}"
        path.write_text(value, encoding="utf-8")
        return value


# ── OAuth helpers ───────────────────────────────────────────────────────


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def pkce_pair() -> tuple[str, str]:
    verifier = _b64url(secrets.token_bytes(48))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def decode_jwt_claims(token: str) -> dict[str, Any]:
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        value = json.loads(base64.urlsafe_b64decode(payload))
    except (IndexError, ValueError) as error:
        raise AssistError("invalid_id_token", "ChatGPT returned an unreadable ID token.") from error
    return value if isinstance(value, dict) else {}


def validate_id_token(token: str, *, client_id: str, nonce: str, now: float | None = None) -> dict[str, Any]:
    """Validate ID-token claims.

    The token comes straight from the token endpoint over TLS in an exchange
    this process initiated, so per OIDC Core 3.1.3.7 (6) TLS server validation
    stands in for the signature check; issuer, audience, expiry and nonce are
    still enforced.
    """
    claims = decode_jwt_claims(token)
    issuer = str(claims.get("iss", "")).rstrip("/")
    audience = claims.get("aud")
    audiences = audience if isinstance(audience, list) else [audience]
    current = time.time() if now is None else now
    if issuer != AUTH_BASE:
        raise AssistError("invalid_id_token", f"Unexpected token issuer {issuer!r}.")
    if client_id not in audiences:
        raise AssistError("invalid_id_token", "ID token audience does not match this Studio installation.")
    if float(claims.get("exp", 0)) <= current:
        raise AssistError("invalid_id_token", "ID token already expired.")
    if claims.get("nonce") != nonce:
        raise AssistError("invalid_id_token", "Sign-in nonce mismatch; please try again.")
    return claims


def _post_form(url: str, fields: dict[str, str], timeout: float = 30) -> dict[str, Any]:
    body = urllib.parse.urlencode(fields).encode("ascii")
    request = urllib.request.Request(
        url, data=body, method="POST", headers={"Content-Type": "application/x-www-form-urlencoded"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read() or b"{}")
        except ValueError:
            detail = {}
        code = str(detail.get("error") or f"http_{error.code}")
        raise AssistError(code, str(detail.get("error_description") or code), error.code) from error


def parse_sse_text(lines) -> str:
    """Collect Responses API streaming text; success only on response.completed."""
    parts: list[str] = []
    for raw_line in lines:
        line = raw_line.decode("utf-8") if isinstance(raw_line, bytes) else raw_line
        line = line.strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data or data == "[DONE]":
            continue
        try:
            event = json.loads(data)
        except ValueError:
            continue
        kind = event.get("type")
        if kind == "response.output_text.delta":
            parts.append(str(event.get("delta", "")))
        elif kind == "response.completed":
            return "".join(parts)
        elif kind in {"response.failed", "response.incomplete", "error"}:
            error = (event.get("response") or {}).get("error") or event.get("error") or {}
            code = str(error.get("code") or kind)
            raise AssistError(code, _friendly_error(code, str(error.get("message") or "")), 502)
    raise AssistError("stream_interrupted", "The ChatGPT response ended before it completed.", 502)


def _friendly_error(code: str, fallback: str) -> str:
    return {
        "subscription_sharing_usage_limit_exceeded": "Your ChatGPT usage limit for connected apps is reached. Try later or check ChatGPT Settings → Usage.",
        "subscription_sharing_usage_unavailable": "ChatGPT plan usage is temporarily unavailable. Try again shortly.",
        "subscription_sharing_user_not_eligible": "This ChatGPT account is not eligible for app usage sharing (Plus or Pro required).",
        "subscription_sharing_invalid_user": "The ChatGPT connection is no longer valid. Please reconnect.",
    }.get(code, fallback or code)


# ── ChatGPT session ─────────────────────────────────────────────────────


class ChatGPTSession:
    """Owns sign-in, token refresh/rotation, revocation and Responses calls."""

    def __init__(self, store: CredentialStore | None = None, open_browser=webbrowser.open) -> None:
        self.store = store or CredentialStore()
        self._open_browser = open_browser
        self._lock = threading.RLock()
        self._pending: dict[str, Any] | None = None
        self._last_error: str | None = None
        self._models: tuple[float, list[str]] | None = None

    # status ---------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        with self._lock:
            credentials = self._safe_load()
            pending = self._pending is not None and time.time() - self._pending["created"] < SIGN_IN_TIMEOUT_SECONDS
            return {
                "signed_in": bool(credentials and credentials.get("refresh_token")),
                "email": credentials.get("email") if credentials else None,
                "plan": credentials.get("plan") if credentials else None,
                "model": credentials.get("model") if credentials else None,
                "sign_in_pending": pending,
                "last_error": self._last_error,
            }

    def _safe_load(self) -> dict[str, Any] | None:
        try:
            return self.store.load()
        except OSError:
            self._last_error = "Stored ChatGPT credentials could not be decrypted; please reconnect."
            return None

    # sign-in --------------------------------------------------------------
    def begin_sign_in(self) -> dict[str, Any]:
        with self._lock:
            self._close_pending()
            credentials = self._safe_load() or {}
            verifier, challenge = pkce_pair()
            state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
            server = self._start_callback_server()
            redirect_uri = f"http://127.0.0.1:{server.server_port}{CALLBACK_PATH}"
            params = {
                "response_type": "code",
                "client_id": credentials.get("client_id") or DYNAMIC_CLIENT_ID,
                "redirect_uri": redirect_uri,
                "scope": SCOPE,
                "resource": RESOURCE,
                "state": state,
                "nonce": nonce,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "ext_agent_host_id": self.store.host_id(),
            }
            if credentials.get("client_id"):
                if credentials.get("id_token"):
                    params["id_token_hint"] = credentials["id_token"]
            else:
                params["agent_name_hint"] = AGENT_NAME
            url = f"{AUTHORIZE_URL}?{urllib.parse.urlencode(params)}"
            self._pending = {
                "state": state, "nonce": nonce, "verifier": verifier,
                "redirect_uri": redirect_uri, "server": server, "created": time.time(),
            }
            self._last_error = None
        opened = False
        try:
            opened = bool(self._open_browser(url))
        except Exception:  # noqa: BLE001 - a missing browser only changes the UX hint
            opened = False
        # The URL carries no secret (PKCE challenge only), so Studio may show it.
        return {"authorize_url": url, "opened": opened}

    def _start_callback_server(self) -> ThreadingHTTPServer:
        session = self

        class CallbackHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path != CALLBACK_PATH:
                    self.send_error(404)
                    return
                query = {key: values[0] for key, values in urllib.parse.parse_qs(parsed.query).items()}
                ok, message = session.complete_sign_in(query)
                body = _callback_page(ok, message).encode("utf-8")
                self.send_response(200 if ok else 400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                threading.Thread(target=session._close_pending, daemon=True).start()

            def log_message(self, *_args: Any) -> None:  # never log callback URLs (they hold codes)
                return

        try:
            server = ThreadingHTTPServer(("127.0.0.1", PREFERRED_CALLBACK_PORT), CallbackHandler)
        except OSError:
            server = ThreadingHTTPServer(("127.0.0.1", 0), CallbackHandler)  # only the port may vary
        threading.Thread(target=server.serve_forever, name="studio-chatgpt-callback", daemon=True).start()
        timer = threading.Timer(SIGN_IN_TIMEOUT_SECONDS, self._expire_pending, args=(server,))
        timer.daemon = True  # never keep the launcher alive for an abandoned sign-in
        timer.start()
        return server

    def _expire_pending(self, server: ThreadingHTTPServer) -> None:
        with self._lock:
            if self._pending and self._pending.get("server") is server:
                self._close_pending()

    def _close_pending(self) -> None:
        with self._lock:
            pending, self._pending = self._pending, None
        if pending:
            try:
                pending["server"].shutdown()
                pending["server"].server_close()
            except Exception:  # noqa: BLE001, S110 - closing an already-closed loopback listener
                pass

    def complete_sign_in(self, query: dict[str, str]) -> tuple[bool, str]:
        with self._lock:
            pending = self._pending
            if not pending or query.get("state") != pending["state"]:
                self._last_error = "Sign-in response did not match the request (state). Please try again."
                return False, self._last_error
            if query.get("error"):
                self._last_error = f"ChatGPT sign-in was not completed: {query.get('error_description') or query['error']}."
                return False, self._last_error
            code, client_id = query.get("code"), query.get("client_id")
            previous = self._safe_load() or {}
            client_id = client_id or previous.get("client_id")
            if not code or not client_id:
                self._last_error = "ChatGPT did not return an authorization code and client ID."
                return False, self._last_error
            try:
                tokens = _post_form(TOKEN_URL, {
                    "grant_type": "authorization_code", "client_id": client_id, "code": code,
                    "code_verifier": pending["verifier"], "redirect_uri": pending["redirect_uri"],
                    "resource": RESOURCE,
                })
                claims = validate_id_token(str(tokens.get("id_token", "")), client_id=client_id, nonce=pending["nonce"])
                granted = str(tokens.get("scope", "")).split()
                if PLAN_SCOPE not in granted:
                    raise AssistError("plan_usage_not_granted", "Signed in, but ChatGPT plan usage was not granted for this app.")
                self.store.save(self._credentials_from(tokens, client_id, claims, previous))
                self._models = None
                self._last_error = None
                return True, "Voicebox Studio is connected to ChatGPT. You can close this tab."
            except AssistError as error:
                self._last_error = str(error)
                return False, self._last_error

    @staticmethod
    def _credentials_from(tokens: dict[str, Any], client_id: str, claims: dict[str, Any], previous: dict[str, Any]):
        auth_claims = claims.get("https://api.openai.com/auth") or {}
        profile = claims.get("https://api.openai.com/profile") or {}
        return {
            "client_id": client_id,
            "access_token": tokens.get("access_token"),
            "refresh_token": tokens.get("refresh_token") or previous.get("refresh_token"),
            "id_token": tokens.get("id_token") or previous.get("id_token"),
            "expires_at": time.time() + float(tokens.get("expires_in") or 3600),
            "scope": tokens.get("scope") or previous.get("scope"),
            "email": claims.get("email") or profile.get("email") or previous.get("email"),
            "plan": auth_claims.get("chatgpt_plan_type") or previous.get("plan"),
            "model": previous.get("model"),
        }

    # tokens ---------------------------------------------------------------
    def access_token(self) -> str:
        with self._lock:  # serialized: refresh tokens rotate
            credentials = self._safe_load()
            if not credentials or not credentials.get("refresh_token"):
                raise AssistError("sign_in_required", "Connect ChatGPT first.", 401)
            if credentials.get("access_token") and float(credentials.get("expires_at", 0)) - time.time() > REFRESH_MARGIN_SECONDS:
                return str(credentials["access_token"])
            return self._refresh(credentials)

    def _refresh(self, credentials: dict[str, Any]) -> str:
        try:
            tokens = _post_form(TOKEN_URL, {
                "grant_type": "refresh_token", "client_id": credentials["client_id"],
                "refresh_token": credentials["refresh_token"], "resource": RESOURCE,
            })
        except AssistError as error:
            if error.code in {"invalid_grant", "refresh_token_reused", "refresh_token_expired", "refresh_token_invalidated"}:
                self.store.clear()
                self._last_error = "The ChatGPT connection expired. Please reconnect."
                raise AssistError("sign_in_required", self._last_error, 401) from error
            raise
        claims = decode_jwt_claims(tokens["id_token"]) if tokens.get("id_token") else {}
        self.store.save(self._credentials_from(tokens, credentials["client_id"], claims, credentials))
        return str(tokens["access_token"])

    def sign_out(self) -> None:
        with self._lock:
            credentials = self._safe_load()
            self.store.clear()
            self._models = None
        if not credentials or not credentials.get("refresh_token"):
            return
        try:
            with urllib.request.urlopen(DISCOVERY_URL, timeout=15) as response:
                endpoint = json.loads(response.read()).get("revocation_endpoint")
            if endpoint:
                _post_form(endpoint, {
                    "token": credentials["refresh_token"], "token_type_hint": "refresh_token",
                    "client_id": credentials["client_id"],
                })
        except (OSError, AssistError, ValueError):
            pass  # local credentials are already gone; revocation is best effort

    # inference ------------------------------------------------------------
    def models(self) -> list[str]:
        if self._models and time.time() - self._models[0] < 600:
            return self._models[1]
        request = urllib.request.Request(f"{API_BASE}/models", headers={"Authorization": f"Bearer {self.access_token()}"})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read())
        except urllib.error.HTTPError as error:
            raise AssistError(f"http_{error.code}", "Could not list ChatGPT models.", error.code) from error
        slugs = [
            str(item.get("slug") or item.get("id"))
            for item in payload.get("data", payload.get("models", []))
            if isinstance(item, dict) and item.get("visibility", "list") == "list" and (item.get("slug") or item.get("id"))
        ]
        self._models = (time.time(), slugs)
        return slugs

    def respond(self, instructions: str, text: str, model: str | None = None) -> tuple[str, str]:
        chosen = model or (self._safe_load() or {}).get("model") or next(iter(self.models()), None)
        if not chosen:
            raise AssistError("no_model", "No ChatGPT model is available for this account.", 503)
        body = json.dumps({
            "model": chosen,
            "instructions": instructions,
            "input": [{"role": "user", "content": text}],
            "store": False,
            "stream": True,
        }).encode("utf-8")
        for attempt in range(2):
            request = urllib.request.Request(
                f"{API_BASE}/responses", data=body, method="POST",
                headers={"Authorization": f"Bearer {self.access_token()}", "Content-Type": "application/json",
                         "Accept": "text/event-stream"},
            )
            try:
                with urllib.request.urlopen(request, timeout=180) as response:
                    return parse_sse_text(response), chosen
            except urllib.error.HTTPError as error:
                try:
                    detail = json.loads(error.read() or b"{}")
                except ValueError:
                    detail = {}
                err = detail.get("error") if isinstance(detail.get("error"), dict) else {}
                code = str(err.get("code") or detail.get("detail") or f"http_{error.code}")
                if error.code == 401 and attempt == 0:
                    with self._lock:
                        credentials = self._safe_load()
                        if credentials:
                            credentials["expires_at"] = 0
                            self.store.save(credentials)
                    continue
                raise AssistError(code, _friendly_error(code, str(err.get("message") or code)), error.code) from error
        raise AssistError("sign_in_required", "ChatGPT rejected the connection. Please reconnect.", 401)

    def set_model(self, model: str | None) -> None:
        with self._lock:
            credentials = self._safe_load()
            if not credentials:
                raise AssistError("sign_in_required", "Connect ChatGPT first.", 401)
            credentials["model"] = model or None
            self.store.save(credentials)


def _callback_page(ok: bool, message: str) -> str:
    color = "#54d6ad" if ok else "#ff6f79"
    safe = message.replace("&", "&amp;").replace("<", "&lt;")
    return (
        "<!doctype html><meta charset=utf-8><title>Voicebox Studio</title>"
        "<body style='font-family:Segoe UI,system-ui;background:#090b0e;color:#f4f5f7;display:grid;"
        "place-items:center;height:100vh;margin:0'><div style='max-width:460px;text-align:center'>"
        f"<h2 style='color:{color}'>{'Connected' if ok else 'Not connected'}</h2><p>{safe}</p></div>"
    )


# ── assistant facade (what the supervisor exposes) ──────────────────────


class StudioAssistant:
    def __init__(self, voicebox_url: str, session: ChatGPTSession | None = None) -> None:
        self.voicebox_url = voicebox_url.rstrip("/")
        self.chatgpt = session or ChatGPTSession()

    def status(self) -> dict[str, Any]:
        return {"chatgpt": self.chatgpt.status(), "local": {"available": True, "model": "Qwen3 1.7B (Voicebox server)"}}

    def complete(self, payload: dict[str, Any]) -> dict[str, Any]:
        instructions = str(payload.get("instructions") or "").strip()
        text = str(payload.get("input") or "").strip()
        provider = str(payload.get("provider") or "auto")
        if not instructions or not text:
            raise AssistError("invalid_request", "Both instructions and input are required.")
        if len(text) > MAX_INPUT_CHARS or len(instructions) > MAX_INPUT_CHARS:
            raise AssistError("invalid_request", "The request is too long for the Studio assistant.")
        if provider not in {"auto", "chatgpt", "local"}:
            raise AssistError("invalid_request", f"Unknown provider {provider!r}.")
        if provider == "chatgpt" or (provider == "auto" and self.chatgpt.status()["signed_in"]):
            output, model = self.chatgpt.respond(instructions, text, payload.get("model"))
            return {"text": output, "provider": "chatgpt", "model": model}
        return self._local(instructions, text, payload)

    def _local(self, instructions: str, text: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps({
            "system": instructions[:4000], "prompt": text,
            "model_size": payload.get("local_model_size") or "1.7B",
            "max_tokens": int(payload.get("max_tokens") or 512), "temperature": 0.4,
        }).encode("utf-8")
        request = urllib.request.Request(
            f"{self.voicebox_url}/llm/generate", data=body, method="POST", headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                result = json.loads(response.read())
        except urllib.error.HTTPError as error:
            raise AssistError("local_failed", "The local language model failed.", 502) from error
        except OSError as error:
            raise AssistError("local_unavailable", "The Voicebox server is not reachable.", 503) from error
        if result.get("downloading") or not result.get("text"):
            raise AssistError("local_unavailable", str(result.get("message") or "The local model is not ready yet."), 503)
        return {"text": result["text"], "provider": "local", "model": f"qwen3-{result.get('model_size', '1.7B')}"}
