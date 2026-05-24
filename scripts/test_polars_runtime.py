"""
Smoke-test Polars runtime and NIBRS CSV parsing.

Run from the project root:
    python scripts/test_polars_runtime.py
"""

from pathlib import Path
from time import perf_counter

import polars as pl


def read_csv(path: Path) -> None:
    start = perf_counter()
    df = pl.read_csv(
        path,
        infer_schema_length=10000,
        ignore_errors=True,
        truncate_ragged_lines=True,
    )
    elapsed = perf_counter() - start
    print(f"{path.name}: rows={df.height:,}, cols={df.width}, seconds={elapsed:.3f}")
    print(f"columns={', '.join(df.columns[:8])}")


def main() -> None:
    start = perf_counter()
    print(f"polars_version={pl.__version__}")
    print(f"runtime_import_seconds={perf_counter() - start:.3f}")

    sample_dir = Path("data_lake/STAGE/nibrs_cleaned/AK-2024")
    if not sample_dir.exists():
        sample_dir = Path("data_lake/RAW/nibrs_extracted/AK-2024")

    read_csv(sample_dir / "NIBRS_incident.csv")
    read_csv(sample_dir / "NIBRS_OFFENSE.csv")
    read_csv(sample_dir / "NIBRS_OFFENSE_TYPE.csv")
    read_csv(sample_dir / "agencies.csv")


if __name__ == "__main__":
    main()
