"""Configuration models for trading costs and portfolio accounting.

Phase 1.0 — Task 1.2: Trading Costs & Portfolio Accounting.

All configuration values are plain real numbers (float) and are validated
for finiteness and sensible ranges at construction time. These are
simulation assumptions, not claims about any live exchange's fees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class TradingCostConfig:
    """Per-side trading cost assumptions for USD-M linear futures.

    Parameters
    ----------
    taker_fee_rate : float
        Taker fee rate applied to notional on each executed side
        (entry and exit). Example: 0.0004 (0.04%).
    slippage_rate : float
        Adverse slippage rate applied to the reference fill price.
        Example: 0.0005 (0.05%).

    Both must be finite and non-negative.
    """

    taker_fee_rate: float
    slippage_rate: float

    def __post_init__(self) -> None:
        for field_name, value in (
            ("taker_fee_rate", self.taker_fee_rate),
            ("slippage_rate", self.slippage_rate),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(
                    f"TradingCostConfig.{field_name} must be a real number"
                )
            if not math.isfinite(value):  # type: ignore[arg-type]
                raise ValueError(
                    f"TradingCostConfig.{field_name} must be finite"
                )
            if value < 0:  # type: ignore[operator]
                raise ValueError(
                    f"TradingCostConfig.{field_name} must be non-negative"
                )


@dataclass(frozen=True)
class PortfolioConfig:
    """Portfolio / margin configuration for the execution engine.

    Parameters
    ----------
    initial_balance : float
        Starting wallet balance in USDT. Default: 1000.0.
    leverage : float
        Leverage multiplier. Initial margin = entry notional / leverage.
        Leverage affects margin only, not position PnL. Default: 1.
    max_margin_utilization : float
        Maximum fraction of equity that may be reserved as initial margin.
        Default: 0.60 (60%).

    All values must be finite. initial_balance >= 0, leverage > 0,
    0 < max_margin_utilization <= 1.
    """

    initial_balance: float = 1000.0
    leverage: float = 1.0
    max_margin_utilization: float = 0.60

    def __post_init__(self) -> None:
        for field_name, value in (
            ("initial_balance", self.initial_balance),
            ("leverage", self.leverage),
            ("max_margin_utilization", self.max_margin_utilization),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"PortfolioConfig.{field_name} must be a real number")
            if not math.isfinite(value):  # type: ignore[arg-type]
                raise ValueError(f"PortfolioConfig.{field_name} must be finite")
        if self.initial_balance < 0:  # type: ignore[operator]
            raise ValueError("PortfolioConfig.initial_balance must be non-negative")
        if self.leverage <= 0:  # type: ignore[operator]
            raise ValueError("PortfolioConfig.leverage must be positive")
        if not 0.0 < self.max_margin_utilization <= 1.0:  # type: ignore[operator]
            raise ValueError(
                "PortfolioConfig.max_margin_utilization must be in (0, 1]"
            )


ZERO_COST_CONFIG = TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0)
DEFAULT_PORTFOLIO_CONFIG = PortfolioConfig()

__all__: list[str] = [
    "TradingCostConfig",
    "PortfolioConfig",
    "ZERO_COST_CONFIG",
    "DEFAULT_PORTFOLIO_CONFIG",
]
