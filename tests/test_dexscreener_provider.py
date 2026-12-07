# isort: skip_file
from meme_radar.providers.dexscreener import fetch_token_quote


TOKEN = "So11111111111111111111111111111111111111112"


def test_selects_highest_liquidity_pair_and_returns_price_snapshot():
    def fake(url):
        assert url.endswith(f"/solana/{TOKEN}")
        return [
            {
                "chainId": "solana",
                "baseToken": {"address": TOKEN, "symbol": "TOK", "name": "Token"},
                "quoteToken": {"address": "USDC", "symbol": "USDC"},
                "priceUsd": "0.25",
                "liquidity": {"usd": 10000},
                "volume": {"h24": 50000},
                "marketCap": 1000000,
                "fdv": 1200000,
                "pairAddress": "pool-low",
                "pairCreatedAt": 1790000000000,
                "dexId": "raydium",
                "url": "https://dexscreener.com/solana/pool-low",
            },
            {
                "chainId": "solana",
                "baseToken": {"address": TOKEN, "symbol": "TOK", "name": "Token"},
                "quoteToken": {"address": "USDC", "symbol": "USDC"},
                "priceUsd": "0.26",
                "liquidity": {"usd": 25000},
                "volume": {"h24": 70000},
                "marketCap": 1100000,
                "fdv": 1300000,
                "pairAddress": "pool-high",
                "pairCreatedAt": 1790000000000,
                "dexId": "orca",
                "url": "https://dexscreener.com/solana/pool-high",
            },
        ]

    item = fetch_token_quote("solana", TOKEN, fake).items[0]
    assert item["price_usd"] == 0.26
    assert item["liquidity_usd"] == 25000
    assert item["market_data_source"] == "dexscreener"
    assert item["pool_address"] == "pool-high"


def test_computes_price_when_requested_token_is_quote_asset():
    def fake(_url):
        return [{
            "baseToken": {"address": "BASE", "symbol": "BASE"},
            "quoteToken": {"address": TOKEN, "symbol": "TOK"},
            "priceUsd": "2.0",
            "priceNative": "4.0",
            "liquidity": {"usd": 5000},
            "volume": {"h24": 9000},
        }]

    item = fetch_token_quote("solana", TOKEN, fake).items[0]
    assert item["price_usd"] == 0.5


def test_empty_pair_list_returns_successful_no_quote_result():
    result = fetch_token_quote("solana", TOKEN, lambda _url: [])
    assert result.ok
    assert result.items == ()


def test_rejects_unsupported_chain():
    try:
        fetch_token_quote("unknown", TOKEN, lambda _url: [])
    except ValueError as exc:
        assert "unsupported" in str(exc)
    else:
        raise AssertionError("unsupported chain was accepted")
