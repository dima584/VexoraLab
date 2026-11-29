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

CREATE TABLE IF NOT EXISTS funding_datasets (
    dataset_id                VARCHAR PRIMARY KEY,
    symbol                    VARCHAR NOT NULL,
    data_type                 VARCHAR NOT NULL,
    version                   VARCHAR NOT NULL,
    parquet_path              VARCHAR NOT NULL,
    manifest_path             VARCHAR NOT NULL,
    file_sha256               VARCHAR NOT NULL,
    content_sha256            VARCHAR NOT NULL,
    row_count                 INTEGER NOT NULL,
    first_funding_time_utc    TIMESTAMP NOT NULL,
    last_funding_time_utc     TIMESTAMP NOT NULL,
    created_utc               TIMESTAMP NOT NULL,
    provenance                JSON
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
    # OHLCV Registration
    # ------------------------------------------------------------------

    def register_dataset(self, manifest_path: pathlib.Path | str) -> str:
        """Register a committed OHLCV dataset version from its manifest.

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

        existing = self.con.execute(
            "SELECT dataset_id FROM datasets WHERE dataset_id = ?", [dataset_id]
        ).fetchone()
        if existing is not None:
            raise CatalogError(
                f"Dataset {dataset_id} is already registered in the catalog."
            )

        parquet_path = manifest.get("parquet_path")
        if parquet_path is None:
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
    # Funding Registration
    # ------------------------------------------------------------------

    def register_funding_dataset(
        self, manifest_path: pathlib.Path | str
    ) -> str:
        """Register a committed funding rate dataset version from its manifest.

        Parameters
        ----------
        manifest_path : pathlib.Path | str
            Path to a funding manifest.json file.

        Returns
        -------
        str
            The dataset_id of the registered funding dataset.

        Raises
        ------
        CatalogError
            If the manifest is missing, the dataset is already registered,
            or the Parquet file cannot be verified.
        """
        from vexora.data.funding.manifest import read_funding_manifest

        manifest = read_funding_manifest(manifest_path)
        dataset_id = manifest["dataset_id"]

        existing = self.con.execute(
            "SELECT dataset_id FROM funding_datasets WHERE dataset_id = ?",
            [dataset_id],
        ).fetchone()
        if existing is not None:
            raise CatalogError(
                f"Funding dataset {dataset_id} is already registered "
                f"in the catalog."
            )

        parquet_path = manifest.get("parquet_path")
        if parquet_path is None:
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

        if not pathlib.Path(parquet_path).exists():
            raise CatalogError(
                f"Parquet file not found for funding dataset "
                f"{dataset_id}: {parquet_path}"
            )

        provenance = manifest.get("provenance", {})
        provenance_json = json.dumps(provenance) if provenance else None

        self.con.execute(
            """
            INSERT INTO funding_datasets
            (dataset_id, symbol, data_type, version, parquet_path,
             manifest_path, file_sha256, content_sha256, row_count,
             first_funding_time_utc, last_funding_time_utc,
             created_utc, provenance)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                dataset_id,
                manifest["symbol"],
                manifest.get("data_type", "funding_rate"),
                manifest.get("version", ""),
                parquet_path,
                str(manifest_path),
                manifest["file_sha256"],
                manifest["content_sha256"],
                manifest["row_count"],
                manifest["first_funding_time_utc"],
                manifest["last_funding_time_utc"],
                manifest["created_utc"],
                provenance_json,
            ],
        )
        return dataset_id

    # ------------------------------------------------------------------
    # OHLCV Queries
    # ------------------------------------------------------------------

    def list_datasets(self) -> list[dict]:
        """Return all registered OHLCV datasets as a list of dicts."""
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

    # ------------------------------------------------------------------
    # Funding Queries
    # ------------------------------------------------------------------

    def list_funding_datasets(self) -> list[dict]:
        """Return all registered funding datasets as a list of dicts."""
        rows = self.con.execute(
            """
            SELECT dataset_id, symbol, data_type, version, row_count,
                   first_funding_time_utc, last_funding_time_utc,
                   created_utc, provenance
            FROM funding_datasets
            ORDER BY symbol, first_funding_time_utc
            """
        ).fetchall()
        columns = [
            "dataset_id", "symbol", "data_type", "version", "row_count",
            "first_funding_time_utc", "last_funding_time_utc",
            "created_utc", "provenance",
        ]
        result = []
        for row in rows:
            d = dict(zip(columns, row))
            d["first_funding_time_utc"] = self._restore_utc(
                d["first_funding_time_utc"]
            )
            d["last_funding_time_utc"] = self._restore_utc(
                d["last_funding_time_utc"]
            )
            d["created_utc"] = self._restore_utc(d["created_utc"])
            result.append(d)
        return result

    def query_funding(
        self,
        symbol: str,
        start_utc: datetime.datetime | None = None,
        end_utc: datetime.datetime | None = None,
        dataset_id: str | None = None,
    ) -> list[dict]:
        """Query funding rate events from registered Parquet files.

        Parameters
        ----------
        symbol : str
            Canonical Vexora symbol.
        start_utc : datetime.datetime | None
            Inclusive lower bound on funding_time_utc.
        end_utc : datetime.datetime | None
            Exclusive upper bound on funding_time_utc.
        dataset_id : str | None
            If provided, only query the specific registered dataset version.
            If None, query all registered funding datasets matching symbol.

        Returns
        -------
        list[dict]
            Funding events ordered by funding_time_utc ascending.
        """
        if dataset_id is not None:
            rows = self.con.execute(
                """
                SELECT parquet_path FROM funding_datasets
                WHERE dataset_id = ? AND symbol = ?
                """,
                [dataset_id, symbol],
            ).fetchall()
        else:
            rows = self.con.execute(
                """
                SELECT parquet_path FROM funding_datasets
                WHERE symbol = ?
                ORDER BY first_funding_time_utc
                """,
                [symbol],
            ).fetchall()

        if not rows:
            return []

        paths = [c[0].replace("\\", "/") for c in rows]
        placeholders = ", ".join(["?"] * len(paths))
        sql = f"""
            SELECT canonical_symbol, exchange_symbol, funding_time_utc,
                   funding_rate, mark_price, rate_type
            FROM read_parquet([{placeholders}])
            WHERE canonical_symbol = ?
        """
        params: list = [*paths, symbol]

        if start_utc is not None:
            sql += " AND funding_time_utc >= ?"
            params.append(start_utc.isoformat())
        if end_utc is not None:
            sql += " AND funding_time_utc < ?"
            params.append(end_utc.isoformat())

        sql += " ORDER BY funding_time_utc"

        rows = self.con.execute(sql, params).fetchall()
        columns = [
            "canonical_symbol", "exchange_symbol", "funding_time_utc",
            "funding_rate", "mark_price", "rate_type",
        ]
        result = []
        for row in rows:
            d = dict(zip(columns, row))
            d["funding_time_utc"] = self._restore_utc(d["funding_time_utc"])
            result.append(d)
        return result


__all__: list[str] = [
    "DatasetCatalog",
]
