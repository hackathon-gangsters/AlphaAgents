import json

import pytest

from alpha_agents.tools.data_tools import (
    get_available_filters,
    get_price_summary,
    get_symbols,
)


def test_tools_invoke_and_payload():
    filters_raw = get_available_filters.invoke({})
    filters = json.loads(filters_raw)
    assert len(filters["sectors"]) > 5
    assert len(filters["industries"]) > 20

    symbols_raw = get_symbols.invoke({"industry": "Semiconductor"})
    symbols = json.loads(symbols_raw)
    assert symbols["count"] > 0
    assert "AMD" in symbols["symbols"]

    summary_raw = get_price_summary.invoke(
        {
            "symbols": symbols["symbols"][:5],
            "start_date": "2015-01-01",
            "end_date": "2015-12-31",
        }
    )
    payload = json.loads(summary_raw)
    assert set(payload.keys()) == {
        "metrics",
        "priceTrend",
        "returnsDistribution",
        "volatilitySeries",
        "topMovers",
    }
    assert len(payload["topMovers"]) > 0


def test_get_price_summary_with_industry_filter():
    summary_raw = get_price_summary.invoke(
        {
            "industry": "Semiconductor",
            "start_date": "2015-01-01",
            "end_date": "2015-12-31",
        }
    )
    payload = json.loads(summary_raw)
    assert set(payload.keys()) == {
        "metrics",
        "priceTrend",
        "returnsDistribution",
        "volatilitySeries",
        "topMovers",
    }
    assert len(payload["topMovers"]) > 0


def test_get_price_summary_with_sector_filter():
    summary_raw = get_price_summary.invoke(
        {
            "sector": "Information Technology",
            "start_date": "2015-01-01",
            "end_date": "2015-12-31",
        }
    )
    payload = json.loads(summary_raw)
    assert len(payload["metrics"]) > 0
    assert len(payload["topMovers"]) > 0


def test_get_price_summary_prefers_explicit_symbols_over_filters():
    summary_raw = get_price_summary.invoke(
        {
            "symbols": ["AAPL", "MSFT"],
            "industry": "Semiconductor",
            "start_date": "2015-01-01",
            "end_date": "2015-12-31",
        }
    )
    payload = json.loads(summary_raw)
    companies_metric = next(
        metric for metric in payload["metrics"] if metric["label"] == "Companies"
    )
    assert companies_metric["value"] == "2"


def test_get_price_summary_requires_symbols_or_filters():
    with pytest.raises(ValueError, match="Provide either symbols"):
        get_price_summary.invoke(
            {
                "start_date": "2015-01-01",
                "end_date": "2015-12-31",
            }
        )
