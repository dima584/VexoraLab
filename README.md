# Vexora Lab

Quantitative trading research platform — early development.

## Status

Early development. Phase 1.0 (project skeleton) is complete; the Data Layer has
not yet been implemented. There are no releases yet.

## Architecture

`src/` layout with a single importable package:

```
VexoraLab/
├── src/vexora/
│   ├── __init__.py        # Package root, __version__
│   ├── quant/             # Quantitative engine skeleton (pure, deterministic)
│   └── data/              # Data infrastructure skeleton (not yet implemented)
├── tests/
│   └── unit/data/         # Offline unit tests — stdlib only, no installed packages
├── docs/
│   └── architecture.md    # Phase 0 audit + Phase 1.0 design decisions
├── pyproject.toml
├── .gitignore
└── README.md
```

- `vexora.quant` — pure deterministic quantitative engine; stdlib-first at
  runtime (polars, pyarrow, pydantic declared as dependencies).
- `vexora.data` — market data contracts and immutable Parquet storage (planned,
  not yet implemented).
- `vexora.web` / `vexora.db` — FastAPI + SQLAlchemy/PostgreSQL, Phase 2+.

Module isolation (verified by an AST scan — no packages need to be installed):
- `vexora.quant` and `vexora.data` must not import: telegram, ccxt, requests,
  aiohttp, yfinance, fastapi, sqlalchemy, alembic, psycopg, redis, arq,
  sqlite3, config, executor.

## Planned precision policy

- OHLCV market-series prices and volume columns use Float64.
- Exchange metadata and exact contract/order constraints (tick size, step size, min/max quantity, min notional, contract size) use `decimal.Decimal`.
- This is a design decision for the upcoming Data Layer; it is not yet implemented.

## Python and tooling

- Python: `>=3.12,<3.13` (verified locally with Python 3.12.10)
- Build backend: hatchling (`src/` layout)
- Package manager: uv (not installed in this environment — `uv.lock` is not
  generated and must not be fabricated)
- No runtime dependencies are installed in this environment.

## Declared dependencies (not installed)

Core: polars, pyarrow, duckdb, pydantic.
Optional `legacy-import` extra: pandas, numpy (restricted internal pkl adapter).
Dev: pytest, mypy, ruff, pip-tools.

## Test commands

Run the unit test suite (stdlib only — works without installing any package):

```
py -3.12 -m unittest discover -s tests -p "test_*.py" -v
```

Compile-check all source:

```
py -3.12 -m compileall -q src tests
```

Validate `pyproject.toml` with Python 3.12 `tomllib`:

```
py -3.12 -c "import tomllib; tomllib.load(open('pyproject.toml', 'rb')); print('pyproject.toml OK')"
```

## License

None. There is no `LICENSE` file and no license classifier in `pyproject.toml`.
Do not assume any license applies.

## Forbidden operations

Do not connect to Binance or any external API without authorization, do not
install packages without authorization, and do not access or modify
`Vexora_Audit_Source`. See `AGENTS.md` for the full rules.
