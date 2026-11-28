"""Explicit Binance USD-M futures instrument identity and legacy symbol provenance.

Defines the canonical Vexora symbol form and a registry of known instruments.
Symbols are never silently transformed or aliased — lookup requires an exact
canonical match. Legacy aliases from the original trading bot must carry
explicit source provenance.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .errors import SymbolError


@dataclass(frozen=True)
class InstrumentIdentity:
    """Immutable instrument identity for a Binance USD-M perpetual contract.

    Attributes
    ----------
    symbol : str
        Canonical Vexora symbol form (e.g. "BTC/USDT:USDT").
    exchange_base_unit : str
        Binance-quoted base asset (e.g. "BTC" or "1000PEPE").
    underlying_token : str
        Actual underlying token (e.g. "BTC" or "PEPE").
    underlying_token_multiplier : int
        Scaling factor between base unit and token. 1 exchange unit of
        "1000PEPE" equals 1000 actual PEPE tokens. Metadata only — prices
        and volumes are stored UNSCALED as quoted by the exchange.
    """

    symbol: str
    exchange_base_unit: str
    underlying_token: str
    underlying_token_multiplier: int


# ---------------------------------------------------------------------------
# Known instrument registry (exact canonical symbol match only)
# ---------------------------------------------------------------------------

_KNOWN_INSTRUMENTS: dict[str, InstrumentIdentity] = {
    "BTC/USDT:USDT": InstrumentIdentity(
        symbol="BTC/USDT:USDT",
        exchange_base_unit="BTC",
        underlying_token="BTC",
        underlying_token_multiplier=1,
    ),
    "1000PEPE/USDT:USDT": InstrumentIdentity(
        symbol="1000PEPE/USDT:USDT",
        exchange_base_unit="1000PEPE",
        underlying_token="PEPE",
        underlying_token_multiplier=1000,
    ),
}

# Legacy symbol aliases from the original trading bot, each with explicit
# source provenance. These are NOT silently resolved — callers must explicitly
# request a legacy alias and acknowledge its provenance.
_LEGACY_ALIASES: dict[str, dict[str, Any]] = {
    "BTCUSDT": {
        "canonical": "BTC/USDT:USDT",
        "source_provenance": "Vexora_Audit_Source — legacy config.py spot/futures mapping",
        "note": "Spot symbol BTCUSDT is NOT the same as futures BTC/USDT:USDT. "
                "Explicit provenance required before use.",
    },
    "PEPEUSDT": {
        "canonical": "1000PEPE/USDT:USDT",
        "source_provenance": "Vexora_Audit_Source — legacy config.py symbol alias",
        "note": "PEPEUSDT Spot is NOT the same as 1000PEPE/USDT:USDT perpetual. "
                "Never silently map; explicit provenance required.",
    },
}


def get_instrument(symbol: str) -> InstrumentIdentity:
    """Look up an instrument by its canonical Vexora symbol.

    Parameters
    ----------
    symbol : str
        Exact canonical symbol (e.g. "BTC/USDT:USDT").

    Returns
    -------
    InstrumentIdentity
        The instrument's immutable identity.

    Raises
    ------
    SymbolError
        If the symbol is not a known canonical instrument.
    """
    if symbol not in _KNOWN_INSTRUMENTS:
        raise SymbolError(
            f"Unknown instrument symbol: {symbol!r}. "
            f"Known symbols: {sorted(_KNOWN_INSTRUMENTS)}. "
            f"Symbols must be matched exactly — no silent aliasing."
        )
    return _KNOWN_INSTRUMENTS[symbol]


def is_known_symbol(symbol: str) -> bool:
    """Return True if the symbol is a known canonical instrument."""
    return symbol in _KNOWN_INSTRUMENTS


def resolve_legacy_alias(alias: str) -> dict[str, Any]:
    """Resolve a legacy symbol alias with explicit provenance.

    Parameters
    ----------
    alias : str
        Legacy symbol string (e.g. "BTCUSDT", "PEPEUSDT").

    Returns
    -------
    dict
        {"canonical": str, "source_provenance": str, "note": str}

    Raises
    ------
    SymbolError
        If the alias is not a known legacy mapping.
    """
    if alias not in _LEGACY_ALIASES:
        raise SymbolError(
            f"Unknown legacy alias: {alias!r}. "
            f"Known aliases: {sorted(_LEGACY_ALIASES)}."
        )
    return dict(_LEGACY_ALIASES[alias])


def sanitize_symbol_for_path(symbol: str) -> str:
    """Convert a canonical symbol to a filesystem-safe path component.

    Replaces characters that are invalid on Windows (e.g. ":", "/") with "_".
    """
    return symbol.replace("/", "_").replace(":", "_")


__all__: list[str] = [
    "InstrumentIdentity",
    "get_instrument",
    "is_known_symbol",
    "resolve_legacy_alias",
    "sanitize_symbol_for_path",
]
