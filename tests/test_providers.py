from meme_radar.providers.fourmeme import fetch_token_page
from meme_radar.providers.geckoterminal import fetch_new_pools
from meme_radar.providers.jupiter import fetch_recent_tokens


def test_jupiter_recent_adapter_normalizes_recent_token():
    def fake(url, params=None):
        assert url.endswith("/recent")
        return [{"id": "mint1", "name": "Meme", "symbol": "MEME", "usdPrice": 0.01, "organicScore": 82}]
    result = fetch_recent_tokens(fake)
    assert result.ok and result.items[0]["address"] == "mint1"
    assert result.items[0]["organic_score"] == 82


def test_geckoterminal_new_pool_adapter_joins_base_token():
    def fake(url, params=None):
        assert url.endswith("/networks/solana/new_pools")
        return {
            "data": [{
                "attributes": {"address": "pool1", "pool_created_at": "2026-12-07T10:00:00Z"},
                "relationships": {"base_token": {"data": {"id": "solana_mint1"}}},
            }],
            "included": [{"id": "solana_mint1", "type": "token", "attributes": {"address": "mint1", "symbol": "MEME"}}],
        }
    result = fetch_new_pools(transport=fake)
    assert result.items[0]["address"] == "mint1"
    assert result.items[0]["pool_address"] == "pool1"


def test_fourmeme_adapter_is_read_only_and_normalizes_token():
    def fake(url, body):
        assert url.endswith("/public/token/search")
        assert body["type"] == "NEW"
        return {"data": {"list": [{"tokenAddress": "0xabc", "shortName": "DOG"}]}}
    result = fetch_token_page(transport=fake)
    assert result.items[0]["chain"] == "bsc"
    assert result.items[0]["address"] == "0xabc"


def test_fourmeme_invalid_pagination_is_rejected_without_network():
    try:
        fetch_token_page(page_index=0, transport=lambda *_: None)
    except ValueError as exc:
        assert "invalid page index" in str(exc)
    else:
        raise AssertionError("invalid page index should fail")
