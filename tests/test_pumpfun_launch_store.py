from meme_radar.storage.pumpfun_launch_store import PumpfunLaunchStore


def test_launch_store_records_deduplicated_events_and_returns_latest(tmp_path):
    store = PumpfunLaunchStore(str(tmp_path / "launches.sqlite3"))
    event = {
        "chain": "solana",
        "address": "mint-1",
        "symbol": "MEME",
        "name": "Meme Token",
        "creator": "creator-1",
        "transaction_signature": "signature-1",
        "observed_at": "2026-12-07T10:00:00+00:00",
        "created_timestamp": 1796641200,
    }
    assert store.record(event) is True
    assert store.record(event) is False
    rows = store.latest()
    assert len(rows) == 1
    assert rows[0]["address"] == "mint-1"
    assert rows[0]["symbol"] == "MEME"
    assert rows[0]["observed_at"] == "2026-12-07T10:00:00+00:00"


def test_launch_store_rejects_unbounded_query(tmp_path):
    store = PumpfunLaunchStore(str(tmp_path / "launches.sqlite3"))
    try:
        store.latest(5001)
    except ValueError as exc:
        assert "limit" in str(exc)
    else:
        raise AssertionError("unbounded query was accepted")
