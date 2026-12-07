# isort: skip_file
import pytest

from meme_radar.modules.performance_postgres import (
    PostgresPerformanceStore,
    _PostgresConnection,
)


class FakeConnection:
    def __init__(self):
        self.query = None
        self.params = None

    def execute(self, query, params=()):
        self.query = query
        self.params = params
        return "cursor"

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def test_postgres_connection_adapter_translates_qmark_parameters():
    raw = FakeConnection()
    adapter = _PostgresConnection(raw)
    assert adapter.execute("SELECT * FROM tokens WHERE chain = ? AND address = ?", ("solana", "mint")) == "cursor"
    assert raw.query == "SELECT * FROM tokens WHERE chain = %s AND address = %s"
    assert raw.params == ("solana", "mint")


def test_postgres_store_rejects_non_postgres_url():
    with pytest.raises(ValueError, match="PostgreSQL"):
        PostgresPerformanceStore("sqlite:///not-postgres.db")
