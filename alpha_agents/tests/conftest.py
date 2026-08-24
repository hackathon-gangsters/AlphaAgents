import pytest

from alpha_agents.data.query import DataQueryWrapper


@pytest.fixture(scope="session")
def query():
    """Session-scoped DataQueryWrapper -- bootstraps DuckDB once."""
    return DataQueryWrapper()
