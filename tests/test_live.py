import os

import pytest

from app.schema import BriefingResponse
from helpers import check_invariants


@pytest.mark.live
def test_live_aapl_end_to_end():
    if os.environ.get("RUN_LIVE") != "1":
        pytest.skip("set RUN_LIVE=1")
    from app.pipeline import build_briefing
    resp = build_briefing("AAPL")
    assert isinstance(resp, BriefingResponse)
    check_invariants(resp)
    assert resp.company.cik == "0000320193"
    assert any(c.origin == "computed" for c in resp.claims)
    assert resp.models.summary is not None, "expected a Gemini key for the live test"
    assert any(c.origin == "llm" for c in resp.claims)
