# isort: skip_file
from meme_radar.providers.rugcheck import fetch_rugcheck_summary
from meme_radar.providers.solana_sellability import SOL_MINT, fetch_jupiter_sell_route


MINT = "So11111111111111111111111111111111111111112"


def test_rugcheck_summary_keeps_lp_lock_as_unverified():
    def fake(url, params=None):
        assert url.endswith(f"/{MINT}/report/summary")
        assert params is None
        return {
            "lpLockedPct": 100,
            "score": 300,
            "score_normalised": 30,
            "tokenProgram": "Tokenz",
            "risks": [{"name": "Low liquidity", "level": "warn"}],
        }

    item = fetch_rugcheck_summary(MINT, fake).items[0]
    assert item["rugcheck_lp_locked_pct"] == 100
    assert item["security_evidence"]["lp_locked"] is None
    assert item["rugcheck_risks"][0]["name"] == "Low liquidity"


def test_rugcheck_invalid_lock_percentage_is_rejected():
    def fake(*_args, **_kwargs):
        return {"lpLockedPct": 101}

    try:
        fetch_rugcheck_summary(MINT, fake)
    except ValueError as exc:
        assert "lpLockedPct" in str(exc)
    else:
        raise AssertionError("out-of-range LP percentage was accepted")


def test_jupiter_quote_requests_token_to_sol_without_taker():
    def fake(url, params=None):
        assert url.endswith("/swap/v2/order")
        assert params == {
            "inputMint": MINT,
            "outputMint": SOL_MINT,
            "amount": "1000000",
        }
        return {
            "router": "metis",
            "inAmount": "1000000",
            "outAmount": "250000",
            "priceImpactPct": "0.4",
            "feeBps": 10,
            "transaction": None,
        }

    item = fetch_jupiter_sell_route(MINT, 1_000_000, fake).items[0]
    assert item["jupiter_sell_route_available"] is True
    assert item["jupiter_sell_quote_out_amount_raw"] == "250000"
    assert item["security_evidence"]["sell_enabled"] is None
    assert item["jupiter_sell_quote_source"].endswith("no taker")


def test_jupiter_no_route_does_not_claim_honeypot():
    item = fetch_jupiter_sell_route(
        MINT, 1, lambda *_args, **_kwargs: {"outAmount": "0"}
    ).items[0]
    assert item["jupiter_sell_route_available"] is False
    assert item["security_evidence"]["sell_enabled"] is None


def test_jupiter_rejects_invalid_probe_amount():
    try:
        fetch_jupiter_sell_route(MINT, 0, lambda *_args, **_kwargs: {})
    except ValueError as exc:
        assert "positive integer" in str(exc)
    else:
        raise AssertionError("zero probe amount was accepted")
