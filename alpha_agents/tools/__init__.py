"""Tool registry. Import all tool modules here to register them."""

from alpha_agents.tools.backtest_tools import (
    plan_strategy,
    run_backtest,
)
from alpha_agents.tools.data_tools import (
    get_available_filters,
    get_price_summary,
    get_symbols,
)

ALL_TOOLS = [
    get_available_filters,
    get_symbols,
    get_price_summary,
    plan_strategy,
    run_backtest,
]
