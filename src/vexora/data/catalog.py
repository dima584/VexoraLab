"""Dataset catalog: register and query datasets with DuckDB.

Maintains a registry of committed dataset versions in a DuckDB database
and supports analytical queries over the underlying Parquet files.

Catalog database: data/catalog/vexora_catalog.duckdb

Isolation note: duckdb is an allowed dependency for vexora.data per AGENTS.md.
"""

from __future__ import annotations

import datetime
import json
import pathlib

import duckdb

from .errors import CatalogError
from .manifest import read_manifest
from .symbols import sanitize_symbol_for_path
from .timestamps import ensure_utc


def _repo_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent.parent.parent


def _catalog_db_path() -> pathlib.Path:
    return _repo_root() / "data" / "catalog" / "vexora_catalog.duckdb"


_REGISTRY_SQL = """
CREATE TABLE IF NOT EXISTS datasets (
    dataset_id       VARCHAR PRIMARY KEY,
    symbol           VARCHAR NOT NULL,
    tf_minutes       INTEGER NOT NULL,
    version          VARCHAR NOT NULL,
    parquet_path     VARCHAR NOT NULL,
    manifest_path    VARCHAR NOT NULL,
    file_sha256      VARCHAR NOT NULL,
    content_sha256   VARCHAR NOT NULL,
    row_count        INTEGER NOT NULL,
    first_open_utc   TIMESTAMP NOT NULL,
    last_open_utc    TIMESTAMP NOT NULL,
    created_utc      TIMESTAMP NOT NULL,
    provenance       JSON
);
"""


class DatasetCatalog:
    """DuckDB-backed registry and query layer for committed datasets."""

    def __init__(self, db_path: pathlib.Path | str | None = None) -> None:
        if db_path is None:
            db_path = _catalog_db_path()
        self.db_path = pathlib.Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._con: duckdb.DuckDBPyConnection | None = None

    @property
    def con(self) -> duckdb.DuckDBPyConnection:
        if self._con is None:
            self._con = duckdb.connect(str(self.db_path))
            self._con.execute("SET TimeZone='UTC'")
            self._con.execute(_REGISTRY_SQL)
        return self._con

    def close(self) -> None:
        if self._con is not None:
            self._con.close()
            self._con = None

    @staticmethod
    def _restore_utc(dt: datetime.datetime | None) -> datetime.datetime | None:
        """Restore UTC timezone info to a naive datetime read from storage.

        Storage (Parquet/DuckDB TIMESTAMP) uses timezone-naive timestamps as a
        Windows compatibility representation. The stored values are normalized
        UTC instants; this method re-attaches UTC tzinfo so public results are
        unambiguously UTC-aware per invariant 5.
        """
        if dt is None:
            return None
        return ensure_utc(dt)

    def __enter__(self) -> "DatasetCatalog":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register_dataset(self, manifest_path: pathlib.Path | str) -> str:
        """Register a committed dataset version from its manifest.

        Parameters
        ----------
        manifest_path : pathlib.Path | str
            Path to a manifest.json file.

        Returns
        -------
        str
            The dataset_id of the registered dataset.

        Raises
        ------
        CatalogError
            If the manifest is missing, the dataset is already registered,
            or the Parquet file cannot be verified.
        """
        manifest = read_manifest(manifest_path)
        dataset_id = manifest["dataset_id"]

        # Check if already registered
        existing = self.con.execute(
            "SELECT dataset_id FROM datasets WHERE dataset_id = ?", [dataset_id]
        ).fetchone()
        if existing is not None:
            raise CatalogError(
                f"Dataset {dataset_id} is already registered in the catalog."
            )

        parquet_path = manifest.get("parquet_path")
        if parquet_path is None:
            # Derive parquet path from manifest location:
            # data/manifests/{symbol}/{tf}/v={version}/manifest.json
            # → data/parquet/{symbol}/{tf}/v={version}/data.parquet
            mp = pathlib.Path(manifest_path)
            parts = mp.parts
            try:
                manifests_idx = parts.index("manifests")
                new_parts = list(parts)
                new_parts[manifests_idx] = "parquet"
                new_parts[-1] = "data.parquet"
                parquet_path = str(pathlib.Path(*new_parts))
            except ValueError:
                raise CatalogError(
                    f"Cannot derive parquet path from manifest: {manifest_path}"
                )

        # Verify parquet exists
        if not pathlib.Path(parquet_path).exists():
            raise CatalogError(
                f"Parquet file not found for dataset {dataset_id}: {parquet_path}"
            )

        provenance = manifest.get("provenance", {})
        provenance_json = json.dumps(provenance) if provenance else None

        self.con.execute(
            """
            INSERT INTO datasets
            (dataset_id, symbol, tf_minutes, version, parquet_path,
             manifest_path, file_sha256, content_sha256, row_count,
             first_open_utc, last_open_utc, created_utc, provenance)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                dataset_id,
                manifest["symbol"],
                manifest["tf_minutes"],
                manifest.get("version", ""),
                parquet_path,
                str(manifest_path),
                manifest["file_sha256"],
                manifest["content_sha256"],
                manifest["row_count"],
                manifest["first_open_utc"],
                manifest["last_open_utc"],
                manifest["created_utc"],
                provenance_json,
            ],
        )
        return dataset_id

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def list_datasets(self) -> list[dict]:
        """Return all registered datasets as a list of dicts."""
        rows = self.con.execute(
            """
            SELECT dataset_id, symbol, tf_minutes, version, row_count,
                   first_open_utc, last_open_utc, created_utc, provenance
            FROM datasets
            ORDER BY symbol, tf_minutes, first_open_utc
            """
        ).fetchall()
        columns = [
            "dataset_id", "symbol", "tf_minutes", "version", "row_count",
            "first_open_utc", "last_open_utc", "created_utc", "provenance",
        ]
        result = []
        for row in rows:
            d = dict(zip(columns, row))
            d["first_open_utc"] = self._restore_utc(d["first_open_utc"])
            d["last_open_utc"] = self._restore_utc(d["last_open_utc"])
            d["created_utc"] = self._restore_utc(d["created_utc"])
            result.append(d)
        return result

    def query_ohlcv(
        self,
        symbol: str,
        tf_minutes: int,
        start_utc: datetime.datetime | None = None,
        end_utc: datetime.datetime | None = None,
        dataset_id: str | None = None,
    ) -> list[dict]:
        """Query OHLCV rows from registered Parquet files.

        Parameters
        ----------
        symbol : str
            Canonical Vexora symbol.
        tf_minutes : int
            Timeframe in minutes.
        start_utc : datetime.datetime | None
            Inclusive lower bound on open_utc.
        end_utc : datetime.datetime | None
            Exclusive upper bound on open_utc.
        dataset_id : str | None
            If provided, only query the specific registered dataset version.
            If None, query all registered datasets matching symbol/tf.

        Returns
        -------
        list[dict]
            OHLCV rows ordered by open_utc ascending.
        """
        # Find registered dataset(s) for this symbol/tf
        if dataset_id is not None:
            rows = self.con.execute(
                """
                SELECT parquet_path FROM datasets
                WHERE dataset_id = ? AND symbol = ? AND tf_minutes = ?
                """,
                [dataset_id, symbol, tf_minutes],
            ).fetchall()
        else:
            rows = self.con.execute(
                """
                SELECT parquet_path FROM datasets
                WHERE symbol = ? AND tf_minutes = ?
                ORDER BY first_open_utc
                """,
                [symbol, tf_minutes],
            ).fetchall()

        if not rows:
            return []

        # Build a query over all matching parquet files using parameters
        # to avoid Windows backslash escape issues in SQL strings.
        paths = [c[0].replace("\\", "/") for c in rows]
        placeholders = ", ".join(["?"] * len(paths))
        sql = f"""
            SELECT symbol, open_utc, close_utc, tf_minutes, open, high, low,
                   close, volume, quote_volume, trade_count
            FROM read_parquet([{placeholders}])
            WHERE symbol = ?
        """
        params: list = [*paths, symbol]

        if start_utc is not None:
            sql += " AND open_utc >= ?"
            params.append(start_utc.isoformat())
        if end_utc is not None:
            sql += " AND open_utc < ?"
            params.append(end_utc.isoformat())

        sql += " ORDER BY open_utc"

        rows = self.con.execute(sql, params).fetchall()
        columns = [
            "symbol", "open_utc", "close_utc", "tf_minutes", "open", "high",
            "low", "close", "volume", "quote_volume", "trade_count",
        ]
        result = []
        for row in rows:
            d = dict(zip(columns, row))
            d["open_utc"] = self._restore_utc(d["open_utc"])
            d["close_utc"] = self._restore_utc(d["close_utc"])
            result.append(d)
        return result


__all__: list[str] = [
    "DatasetCatalog",
]
