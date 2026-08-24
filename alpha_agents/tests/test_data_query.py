import pandas as pd

from alpha_agents.data.query import compact_exploration_context


def test_compact_exploration_context():
    payload = {
        "metrics": [{"label": "Companies", "value": "5"}],
        "priceTrend": [
            {"label": "2015-01", "value": 40.0},
            {"label": "2015-06", "value": 50.0},
        ],
        "returnsDistribution": [{"label": "0%", "value": 120}],
        "volatilitySeries": [{"label": "2015-01", "value": 0.18}],
        "topMovers": [
            {"symbol": "AAPL", "returnPct": 55.3},
            {"symbol": "MSFT", "returnPct": -10.2},
        ],
    }
    compact = compact_exploration_context(payload)
    assert compact["metrics"] == payload["metrics"]
    assert compact["generalTrend"]["changePct"] == 25.0
    assert len(compact["topGainers"]) == 1
    assert compact["topGainers"][0]["symbol"] == "AAPL"
    assert len(compact["worstMovers"]) == 1
    assert compact["worstMovers"][0]["symbol"] == "MSFT"
    assert len(compact["volatilityTail"]) == 1


def test_compact_exploration_context_empty():
    compact = compact_exploration_context({})
    assert compact["metrics"] == []
    assert compact["generalTrend"] == {}
    assert compact["topGainers"] == []
    assert compact["worstMovers"] == []
    assert compact["volatilityTail"] == []


def test_query_symbols_and_bars(query):
    sectors = query.get_sectors()
    assert len(sectors) > 5
    assert "Information Technology" in sectors

    symbols = query.get_symbols_by_sector("Information Technology")
    assert len(symbols) > 50
    assert all(isinstance(s, str) for s in symbols)

    assert query.get_symbols_by_sector("Nonexistent Sector XYZ") == []

    df = query.get_bars(symbols[:5], "2015-01-01", "2015-12-31")
    assert not df.empty
    assert set(df.columns) >= {"symbol", "date", "adj_close"}
    assert df["date"].min() >= "2015-01-01"
    assert df["date"].max() <= "2015-12-31"
    assert set(df["symbol"].unique()).issubset(set(symbols[:5]))


def test_compute_exploration_payload_structure(query):
    symbols = query.get_symbols_by_sector("Information Technology")[:10]
    df = query.get_bars(symbols, "2014-01-01", "2015-12-31")
    payload = query.compute_exploration_payload(df)

    assert set(payload.keys()) == {
        "metrics",
        "priceTrend",
        "returnsDistribution",
        "volatilitySeries",
        "topMovers",
    }

    assert len(payload["metrics"]) >= 3
    for m in payload["metrics"]:
        assert "label" in m and "value" in m

    for key in ("priceTrend", "returnsDistribution", "volatilitySeries"):
        assert len(payload[key]) > 0
        assert "label" in payload[key][0] and "value" in payload[key][0]

    assert len(payload["topMovers"]) > 0
    mover = payload["topMovers"][0]
    assert "symbol" in mover and "returnPct" in mover
    assert isinstance(mover["returnPct"], float)


def test_search_symbols_and_industries(query):
    by_sector = query.search_symbols(sector="Information Technology")
    assert len(by_sector) > 50

    by_industry = query.search_symbols(industry="Semiconductor")
    assert len(by_industry) > 0
    assert "AMD" in by_industry

    by_name = query.search_symbols(name_search="Apple")
    assert "AAPL" in by_name

    combined = query.search_symbols(
        sector="Information Technology", industry="Software"
    )
    assert len(combined) > 0
    assert set(combined).issubset(set(by_sector))

    assert query.search_symbols() == []

    all_industries = query.get_industries()
    assert len(all_industries) > 20

    tech_industries = query.get_industries(sector="Information Technology")
    assert len(tech_industries) > 0
    assert any("Semiconductor" in i for i in tech_industries)
    assert set(tech_industries).issubset(set(all_industries))


def test_compute_exploration_payload_empty(query):
    payload = query.compute_exploration_payload(pd.DataFrame())
    for key in (
        "metrics",
        "priceTrend",
        "returnsDistribution",
        "volatilitySeries",
        "topMovers",
    ):
        assert payload[key] == []
