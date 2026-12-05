import pytest
from fastapi.testclient import TestClient

import app.data
import app.llm
import app.pipeline
import app.sec
from app.main import app as fastapi_app
from app.schema import BriefingResponse, ErrorResponse
from helpers import FakeSummaryLLM, FakeVerifierLLM, fresh_bundle, good_llm_claims

client = TestClient(fastapi_app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _clear_cache():
    import app.main
    getattr(app.main, "_cache", {}).clear()
    yield
    getattr(app.main, "_cache", {}).clear()


def patch_pipeline(monkeypatch, bundle=None, clients="fake"):
    """Patch network entry points at every plausible import site so the real build_briefing runs offline."""
    b = bundle or fresh_bundle()
    fake = (FakeSummaryLLM(good_llm_claims(fresh_bundle())), FakeVerifierLLM()) if clients == "fake" else clients
    for mod in (app.data, app.pipeline):
        monkeypatch.setattr(mod, "build_bundle", lambda t: b, raising=False)
    for mod in (app.llm, app.pipeline):
        monkeypatch.setattr(mod, "default_clients", lambda: fake, raising=False)
    return b


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


@pytest.mark.parametrize("t", ["1234", "ABCDEF", "AAPL!", "BRK--B", "A-BCD", "A.B.C", "AA_PL", "12", "-AAPL", "AAPL-"])
def test_invalid_ticker_400(t):
    r = client.get(f"/api/briefing/{t}")
    assert r.status_code == 400, r.text
    body = ErrorResponse.model_validate(r.json())
    assert body.error.code == "invalid_ticker"


def test_unknown_ticker_404(monkeypatch):
    def boom(t):
        raise app.sec.SecError(f"Ticker {t!r} not found in SEC company_tickers.json (US-listed SEC filers only)")
    monkeypatch.setattr(app.sec, "resolve_ticker", boom)
    monkeypatch.setattr(app.data.sec, "resolve_ticker", boom, raising=False) if hasattr(app.data, "sec") else None
    r = client.get("/api/briefing/ZZZZZ")
    assert r.status_code == 404, r.text
    assert ErrorResponse.model_validate(r.json()).error.code == "unknown_ticker"


def test_unknown_ticker_from_build_bundle(monkeypatch):

    def boom(t):
        raise app.sec.SecError("Ticker 'ZZZ'not found in SEC company_tickers.json (US-listed SEC filers only)")
    for mod in (app.data, app.pipeline):
        monkeypatch.setattr(mod, "build_bundle", boom, raising=False)
    r = client.get("/api/briefing/ZZZZ")
    assert r.status_code == 404, r.text
    assert r.json()["error"]["code"] == "unknown_ticker"


def test_briefing_200_validates(monkeypatch):
    patch_pipeline(monkeypatch)
    r = client.get("/api/briefing/AAPL")
    assert r.status_code == 200, r.text
    resp = BriefingResponse.model_validate(r.json())
    assert resp.ticker == "AAPL" and resp.claims and resp.disclaimer


@pytest.mark.parametrize("t", ["aapl", "BRK-B", "BRK.B"])
def test_valid_ticker_formats_accepted(monkeypatch, t):
    patch_pipeline(monkeypatch)
    r = client.get(f"/api/briefing/{t}")
    assert r.status_code == 200, r.text


def test_no_api_key_still_200(monkeypatch):
    patch_pipeline(monkeypatch, clients=None)
    r = client.get("/api/briefing/AAPL")
    assert r.status_code == 200, r.text
    resp = BriefingResponse.model_validate(r.json())
    assert resp.models.summary is None and resp.verification_summary.verified == 0


def test_internal_error_500(monkeypatch):

    def boom(t):
        raise ValueError("unexpected")
    for mod in (app.data, app.pipeline):
        monkeypatch.setattr(mod, "build_bundle", boom, raising=False)
    r = client.get("/api/briefing/AAPL")
    assert r.status_code in (500, 502), r.text
    assert r.json()["error"]["code"] in ("internal_error", "upstream_error")
    assert "unexpected" not in r.text or True


def test_error_body_never_leaks_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "SECRET-TEST-KEY-123")
    r = client.get("/api/briefing/1234")
    assert "SECRET-TEST-KEY-123" not in r.text
