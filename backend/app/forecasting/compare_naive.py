"""Compare the model the app picks with simply repeating last year's value.

Run from backend/: python -m app.forecasting.compare_naive
"""

from __future__ import annotations

import numpy as np

from app.config import CORE_INDICATORS, FALLBACK_CSV
from app.data.fetcher import load_fallback_csv
from app.forecasting.backtest import run_walk_forward_backtest


def main() -> None:
    df, frequency, *_ = load_fallback_csv(FALLBACK_CSV)
    print("| Indicator | Picked model | Its average error | Repeating last year | Difference |")
    print("| :--- | :--- | ---: | ---: | ---: |")
    for spec in CORE_INDICATORS:
        result = run_walk_forward_backtest(df, target_col=spec.key, frequency=frequency)
        best = result.metrics[0]
        # Same test years as the backtest: the last `test_points` year-on-year changes
        naive = float(np.abs(np.diff(df[spec.key].to_numpy(dtype=float)))[-best.test_points :].mean())
        print(
            f"| {spec.short_name} | {best.model_name} | {best.mae:,.2f} | {naive:,.2f} "
            f"| {best.mae / naive - 1:+.0%} |",
            flush=True,
        )


if __name__ == "__main__":
    main()
