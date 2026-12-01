"""Dataset listing endpoint for the Alpha Research Dashboard API.

Phase 1.0 — Task 1.11: Alpha Research Dashboard.

Lists available OHLCV and funding datasets from the DatasetCatalog.
"""

from __future__ import annotations

from fastapi import APIRouter

from ..deps import get_catalog
from ..schemas import DatasetListResponse, DatasetSummary

router = APIRouter()


@router.get(
    "/datasets",
    response_model=DatasetListResponse,
    summary="List available datasets",
    description="Returns all registered OHLCV and funding datasets "
    "from the DatasetCatalog.",
)
async def list_datasets() -> DatasetListResponse:
    """List all registered datasets."""
    catalog = get_catalog()

    datasets: list[DatasetSummary] = []

    # OHLCV datasets
    for d in catalog.list_datasets():
        datasets.append(
            DatasetSummary(
                dataset_id=d["dataset_id"],
                symbol=d["symbol"],
                exchange="Binance USD-M Futures",
                data_type="ohlcv",
                tf_minutes=d["tf_minutes"],
                row_count=d["row_count"],
                first_timestamp_utc=(
                    d["first_open_utc"].isoformat()
                    if d["first_open_utc"]
                    else ""
                ),
                last_timestamp_utc=(
                    d["last_open_utc"].isoformat()
                    if d["last_open_utc"]
                    else ""
                ),
                created_utc=d["created_utc"].isoformat()
                if d["created_utc"]
                else "",
            )
        )

    # Funding datasets
    for d in catalog.list_funding_datasets():
        datasets.append(
            DatasetSummary(
                dataset_id=d["dataset_id"],
                symbol=d["symbol"],
                exchange="Binance USD-M Futures",
                data_type="funding_rate",
                tf_minutes=None,
                row_count=d["row_count"],
                first_timestamp_utc=(
                    d["first_funding_time_utc"].isoformat()
                    if d["first_funding_time_utc"]
                    else ""
                ),
                last_timestamp_utc=(
                    d["last_funding_time_utc"].isoformat()
                    if d["last_funding_time_utc"]
                    else ""
                ),
                created_utc=d["created_utc"].isoformat()
                if d["created_utc"]
                else "",
            )
        )

    return DatasetListResponse(datasets=datasets)


__all__: list[str] = ["router"]
