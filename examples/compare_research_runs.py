"""Runnable CLI example: compare registered research runs.

Phase 1.0 — Task 1.10: Experiment Registry & Research Comparison.

Usage
-----
    python examples/compare_research_runs.py <run_id_1> <run_id_2> [<run_id_3> ...]

Compares two or more registered research runs side by side, showing strategy,
datasets, costs, portfolio config, performance metrics, and walk-forward
fold statistics where applicable.
"""

from __future__ import annotations

import sys

from vexora.quant.backtest.research import (
    ResearchRunRegistry,
    compare_runs,
)


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]

    if len(argv) < 2:
        print(
            "Usage: python examples/compare_research_runs.py <run_id_1> <run_id_2> [<run_id_3> ...]",
            file=sys.stderr,
        )
        return 2

    run_ids = tuple(argv)

    registry = ResearchRunRegistry()
    try:
        comparison = registry.compare_runs(run_ids)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        registry.close()

    print(f"Comparing {len(comparison.runs)} run(s):")
    for rid in comparison.run_ids:
        print(f"  {rid}")
    print()

    if not comparison.compatible:
        print("WARNING: Runs are NOT directly comparable:")
        for note in comparison.incompatibility_notes:
            print(f"  - {note}")
        print()

    print("Side-by-side comparison:")
    print("-" * 100)

    # Print header
    header = f"{'Metric':<30}"
    for i, rid in enumerate(comparison.run_ids):
        header += f"  Run {i+1} ({rid[:8]}...)"
    print(header)
    print("-" * 100)

    # Print rows
    for metric_name, values in comparison.side_by_side.items():
        row = f"{metric_name:<30}"
        for v in values:
            if v is None:
                row += f"  {'N/A':<20}"
            elif isinstance(v, float):
                row += f"  {v:<20.4f}"
            else:
                row += f"  {str(v):<20}"
        print(row)

    print()
    print("Compatibility: "
          + ("COMPATIBLE" if comparison.compatible else "INCOMPATIBLE"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
