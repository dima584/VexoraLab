"""Typed data-layer exceptions for Vexora Lab.

All exceptions in vexora.data inherit from VexoraDataError so callers
can catch any data-layer failure with a single except clause.
"""


class VexoraDataError(Exception):
    """Base exception for all vexora.data errors."""


class ValidationError(VexoraDataError):
    """Raised when OHLCV data fails integrity validation."""


class StorageError(VexoraDataError):
    """Raised when Parquet storage operations fail."""


class ManifestError(VexoraDataError):
    """Raised when dataset manifest operations fail."""


class CatalogError(VexoraDataError):
    """Raised when DuckDB catalog operations fail."""


class SymbolError(VexoraDataError):
    """Raised when a symbol is unknown or invalid."""


class TimestampError(VexoraDataError):
    """Raised when timestamp constraints are violated."""


__all__: list[str] = [
    "VexoraDataError",
    "ValidationError",
    "StorageError",
    "ManifestError",
    "CatalogError",
    "SymbolError",
    "TimestampError",
]
