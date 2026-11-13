"""Tests for the Studio assistant companion module (Sign in with ChatGPT + local path).

No network: token/HTTP calls are monkeypatched. The Windows DPAPI round-trip
runs for real on Windows hosts.
"""

from __future__ import annotations

import base64
import importlib.util
import io
import json
import sys
import time
import urllib.parse
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[2] / "tools" / "studio" / "assist.py"
_SPEC = importlib.util.spec_from_file_location("voicebox_studio_assist_test", _PATH)
assist = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = assist
_SPEC.loader.exec_module(assist)


def _jwt(claims: dict) -> str:
    def part(value: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'none'})}.{part(claims)}.sig"


class _DummyServer:
    server_port = 1455

    def shutdown(self) -> None:
        pass

    def server_close(self) -> None:
        pass


@pytest.fixture
def session(tmp_path: Path):
    store = assist.CredentialStore(tmp_path)
    opened: list[str] = []
    value = assist.ChatGPTSession(store, open_browser=lambda url: opened.append(url) or True)
    value.opened = opened  # type: ignore[attr-defined]
    return value


def _pending(session, nonce="n-1", state="s-1"):
    session._pending = {
        "state": state, "nonce": nonce, "verifier": "v", "redirect_uri": "http://127.0.0.1:1455/auth/callback",
        "server": _DummyServer(), "created": time.time(),
    }


def _tokens(client_id="oaiapp_123", nonce="n-1", scope=assist.SCOPE, refresh="r-1"):
    return {
        "access_token": "a-1", "refresh_token": refresh, "expires_in": 3600, "scope": scope, "token_type": "Bearer",
        "id_token": _jwt({"iss": "https://auth.openai.com", "aud": [client_id], "exp": time.time() + 600,
                          "nonce": nonce, "email": "user@example.com",
                          "https://api.openai.com/auth": {"chatgpt_plan_type": "plus"}}),
    }


def test_store_encrypts_on_windows_and_round_trips(tmp_path: Path) -> None:
    store = assist.CredentialStore(tmp_path)
    store.save({"refresh_token": "secret-value"})
    assert store.load() == {"refresh_token": "secret-value"}
    if sys.platform == "win32":
        assert b"secret-value" not in store.path.read_bytes(), "DPAPI must not leave plaintext tokens on disk"
    assert store.host_id().startswith("urn:uuid:")
    assert store.host_id() == store.host_id()
    store.clear()
    assert store.load() is None


def test_first_sign_in_uses_dynamic_registration_and_pkce(session) -> None:
    result = session.begin_sign_in()
    try:
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(result["authorize_url"]).query))
        assert result["opened"] is True
        assert query["client_id"] == "dynamic_agent_client"
        assert query["agent_name_hint"] == "Voicebox Studio"
        assert query["code_challenge_method"] == "S256"
        assert query["scope"] == assist.SCOPE
        assert query["resource"] == "https://api.openai.com/v1"
        assert query["ext_agent_host_id"].startswith("urn:uuid:")
        assert query["redirect_uri"].startswith("http://127.0.0.1:")
        assert query["redirect_uri"].endswith("/auth/callback")
        assert "id_token_hint" not in query
        assert session.status()["sign_in_pending"] is True
    finally:
        session._close_pending()


def test_callback_exchanges_with_issued_client_and_stores_tokens(session, monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(assist, "_post_form", lambda url, fields, timeout=30: calls.append((url, fields)) or _tokens())
    _pending(session)
    ok, _ = session.complete_sign_in({"state": "s-1", "code": "c-1", "client_id": "oaiapp_123"})
    assert ok
    url, fields = calls[0]
    assert url == assist.TOKEN_URL
    assert fields["client_id"] == "oaiapp_123"
    assert fields["grant_type"] == "authorization_code"
    assert fields["code_verifier"] == "v"
    status = session.status()
    assert status["signed_in"] is True
    assert status["email"] == "user@example.com"
    assert status["plan"] == "plus"
    assert "access_token" not in status, "tokens never reach the browser"
    assert "refresh_token" not in status


def test_callback_rejects_wrong_state_nonce_and_missing_plan_scope(session, monkeypatch) -> None:
    _pending(session)
    assert session.complete_sign_in({"state": "evil", "code": "c", "client_id": "x"})[0] is False
    _pending(session)
    monkeypatch.setattr(assist, "_post_form", lambda *a, **k: _tokens(nonce="other"))
    assert session.complete_sign_in({"state": "s-1", "code": "c", "client_id": "oaiapp_123"})[0] is False
    _pending(session)
    monkeypatch.setattr(assist, "_post_form", lambda *a, **k: _tokens(scope="openid profile email"))
    ok, message = session.complete_sign_in({"state": "s-1", "code": "c", "client_id": "oaiapp_123"})
    assert ok is False
    assert "plan usage" in message
    assert session.status()["signed_in"] is False


def test_refresh_rotates_tokens_and_expired_refresh_requires_sign_in(session, monkeypatch) -> None:
    session.store.save({"client_id": "oaiapp_123", "access_token": "old", "refresh_token": "r-1", "expires_at": 0})
    seen = []

    def rotate(url, fields, timeout=30):
        seen.append(fields)
        return {**_tokens(refresh="r-2"), "access_token": "a-2"}

    monkeypatch.setattr(assist, "_post_form", rotate)
    assert session.access_token() == "a-2"
    assert seen[0]["grant_type"] == "refresh_token"
    assert seen[0]["client_id"] == "oaiapp_123"
    assert "scope" not in seen[0]
    assert session.store.load()["refresh_token"] == "r-2"
    assert session.access_token() == "a-2", "fresh token is reused without another refresh"
    assert len(seen) == 1

    session.store.save({**session.store.load(), "expires_at": 0})

    def expired(url, fields, timeout=30):
        raise assist.AssistError("refresh_token_expired", "expired", 400)

    monkeypatch.setattr(assist, "_post_form", expired)
    with pytest.raises(assist.AssistError) as error:
        session.access_token()
    assert error.value.code == "sign_in_required"
    assert session.store.load() is None


def test_sse_parser_requires_completion() -> None:
    lines = [
        b"event: response.output_text.delta",
        b'data: {"type":"response.output_text.delta","delta":"Warm "}',
        b'data: {"type":"response.output_text.delta","delta":"voice."}',
        b'data: {"type":"response.completed","response":{}}',
    ]
    assert assist.parse_sse_text(lines) == "Warm voice."
    with pytest.raises(assist.AssistError) as interrupted:
        assist.parse_sse_text(lines[:2])
    assert interrupted.value.code == "stream_interrupted"
    failed = [b'data: {"type":"response.failed","response":{"error":{"code":"subscription_sharing_usage_limit_exceeded"}}}']
    with pytest.raises(assist.AssistError, match="usage limit") as limited:
        assist.parse_sse_text(failed)
    assert limited.value.code == "subscription_sharing_usage_limit_exceeded"


def test_assistant_routes_one_function_to_chatgpt_or_local(session, monkeypatch) -> None:
    assistant = assist.StudioAssistant("http://127.0.0.1:17493", session)
    requests = []

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout=0):
        requests.append(request)
        return FakeResponse(json.dumps({"text": "Calm male voice.", "model_size": "1.7B"}).encode())

    monkeypatch.setattr(assist.urllib.request, "urlopen", fake_urlopen)
    result = assistant.complete({"instructions": "Rewrite", "input": "ruhiger Erzähler", "provider": "auto"})
    assert result == {"text": "Calm male voice.", "provider": "local", "model": "qwen3-1.7B"}
    assert requests[0].full_url.endswith("/llm/generate")
    assert json.loads(requests[0].data)["system"] == "Rewrite"

    with pytest.raises(assist.AssistError) as error:
        assistant.complete({"instructions": "Rewrite", "input": "x", "provider": "chatgpt"})
    assert error.value.code == "sign_in_required"

    session.store.save({"client_id": "c", "access_token": "a", "refresh_token": "r", "expires_at": time.time() + 3600})
    monkeypatch.setattr(session, "respond", lambda instructions, text, model=None: ("Polished.", "gpt-test"))
    assert assistant.complete({"instructions": "Rewrite", "input": "x"})["provider"] == "chatgpt"
    assert assistant.complete({"instructions": "Rewrite", "input": "x", "provider": "local"})["provider"] == "local"
    with pytest.raises(assist.AssistError):
        assistant.complete({"instructions": "", "input": "x"})
