"""Shared immutable contracts for backtest data acquisition."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FrozenBacktestContract(BaseModel):
    """Strict, immutable values shared by data acquisition and execution."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class MarketDataRequest(FrozenBacktestContract):
    """Planner-owned, explicitly dated Yahoo Finance request semantics."""

    provider: Literal["yfinance"] = "yfinance"
    test_start_date: date
    test_end_date: date
    date_selection_rationale: str = Field(min_length=1)
    warmup_trading_days: int = Field(ge=0)
    interval: Literal["1d"] = "1d"
    auto_adjust: bool
    actions: bool
    repair: bool
    prepost: bool

    @model_validator(mode="after")
    def dates_must_form_a_completed_window(self) -> MarketDataRequest:
        if self.test_end_date <= self.test_start_date:
            raise ValueError("test_end_date must be after test_start_date")
        if self.test_end_date > date.today():
            raise ValueError("test_end_date cannot be in the future")
        return self
