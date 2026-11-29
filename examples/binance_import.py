"""Runnable CLI example: Binance USD-M historical data ingestion.

Phase 1.0 — Task 1.5: Binance USD-M Historical Data Ingestion.

Usage
-----
    python examples/binance_import.py BTCUSDT 1h 2025-01-01T00:00:00Z 2025-12-31T23:59:59Z [--page-size 1000]

Example target
--------------
    BTCUSDT 1h — previous year

The script:
  1. Validates arguments (symbol, timeframe, start/end UTC).
  2. Fetches real historical candles from Binance USD-M Futures (public API).
  3. Validates the data (chronology, gaps, OHLC relationships, no future data).
  4. Stores the dataset to immutable versioned Parquet.
  5. Writes its manifest with provenance metadata.
  6. Registers it in the DuckDB catalog.
  7. Prints dataset_id, row count, time range and storage location.

No API keys. No private endpoints. No live trading. No synthetic production data.
If Binance is unreachable, the script reports a clear error and exits non-zero.
"""

from __future__ import annotations

import argparse
import datetime
import sys

from vexora.data.catalog import DatasetCatalog

from vexora.data.ingestion import (
    BinanceRestClient,
    IngestionPipeline,
    interval_to_minutes,
)
from vexora.data.ingestion.pipeline import _vexora_to_binance_symbol


def _parse_utc(value: str) -> datetime.datetime:
    """Parse an ISO-8601 UTC datetime string."""
    dt = datetime.datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Import Binance USD-M Futures historical OHLCV data."
    )
    parser.add_argument("symbol", help="Vexora canonical symbol (e.g. BTC/USDT:USDT)")
    parser.add_argument("interval", help="Binance interval (e.g. 1h, 4h, 1d)")
    parser.add_argument(
        "start_utc",
        help="Inclusive start UTC (ISO-8601, e.g. 2025-01-01T00:00:00Z)",
    )
    parser.add_argument("end_utc", help="Exclusive end UTC (ISO-8601)")
    parser.add_argument(
        "--page-size",
        type=int,
        default=1000,
        help="Max candles per Binance request (default: 1000, max: 1000)",
    )
    parser.add_argument(
        "--catalog-db",
        type=str,
        default=None,
        help="Path to DuckDB catalog (default: data/catalog/vexora_catalog.duckdb)",
    )
    args = parser.parse_args(argv)

    # Validate the Binance interval and derive internal timeframe.
    try:
        tf_minutes = interval_to_minutes(args.interval)
    except Exception as exc:
        print(f"ERROR: Invalid interval {args.interval!r}: {exc}", file=sys.stderr)
        return 2

    # Parse and validate the date range.
    try:
        start_utc = _parse_utc(args.start_utc)
        end_utc = _parse_utc(args.end_utc)
    except ValueError as exc:
        print(f"ERROR: Invalid timestamp: {exc}", file=sys.stderr)
        return 2

    if start_utc >= end_utc:
        print(
            f"ERROR: start_utc {start_utc.isoformat()} must be before "
            f"end_utc {end_utc.isoformat()}",
            file=sys.stderr,
        )
        return 2

    # Map Vexora canonical symbol to Binance exchange symbol.
    try:
        binance_symbol = _vexora_to_binance_symbol(args.symbol)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    # Build client and pipeline.
    client = BinanceRestClient(timeout_seconds=30.0, max_retries=5)
    if args.catalog_db is not None:
        from pathlib import Path

        catalog = DatasetCatalog(db_path=Path(args.catalog_db))
    else:
        catalog = DatasetCatalog()
    pipeline = IngestionPipeline(client=client, catalog=catalog)

    try:
        result = pipeline.ingest(
            symbol=args.symbol,
            tf_minutes=tf_minutes,
            start_utc=start_utc,
            end_utc=end_utc,
            page_size=min(args.page_size, 1000),
        )
    except Exception as exc:
        print(f"ERROR: Ingestion failed: {exc}", file=sys.stderr)
        catalog.close()
        return 1

    catalog.close()

    print(f"dataset_id:   {result.dataset_id}")
    print(f"symbol:       {result.symbol} (exchange: {result.exchange_symbol})")
    print(f"interval:     {result.interval} ({result.tf_minutes} min)")
    print(f"row_count:    {result.row_count}")
    print(f"first_open:   {result.first_open_utc.isoformat()}")
    print(f"last_close:   {result.last_open_utc.isoformat()}")
    print(f"partition:    {result.partition_path}")
    print(f"manifest:     {result.manifest_path}")
    print(f"file_sha256:  {result.file_sha256}")
    print(f"content_sha256: {result.content_sha256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
