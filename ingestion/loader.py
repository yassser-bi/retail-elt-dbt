"""Load landing files into the RAW schema in Snowflake.

Rules
-----
* Every file is identified by the SHA-256 of its content. A file whose hash is
  already in RAW.LOAD_AUDIT is skipped, so a byte-identical resent file is never
  loaded twice (even under a new file name).
* Files are uploaded to an internal stage with PUT and loaded with COPY INTO.
  Each row gets lineage columns: _SOURCE_FILE, _FILE_HASH, _LOADED_AT.
* RAW tables are append-only. Changed records and overlapping exports are
  resolved later in dbt (latest version per business key wins).

Usage:
    python -m ingestion.loader --landing data/landing
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("loader")

STAGE = "RAW.LANDING_STAGE"

# file-name prefix -> (raw table, file format, number of CSV columns or None for JSON)
ROUTES: dict[str, tuple[str, str, int | None]] = {
    "sap_sales_orders": ("RAW.SAP_SALES_ORDERS", "RAW.SAP_CSV", 9),
    "sap_customers": ("RAW.SAP_CUSTOMERS", "RAW.SAP_CSV", 6),
    "sap_materials": ("RAW.SAP_MATERIALS", "RAW.SAP_CSV", 5),
    "shop_orders": ("RAW.SHOP_ORDERS", "RAW.SHOP_JSON", None),
}

_SAFE_NAME = re.compile(r"^[A-Za-z0-9_.\-]+$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class LandingFile:
    path: Path
    file_hash: str
    route_key: str

    @property
    def table(self) -> str:
        return ROUTES[self.route_key][0]


def file_sha256(path: Path, chunk_size: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def route_for(path: Path) -> str:
    """Return the ROUTES key for a file name, longest prefix first."""
    for key in sorted(ROUTES, key=len, reverse=True):
        if path.name.startswith(key + "_"):
            return key
    raise ValueError(f"No route for file {path.name!r}")


def discover(landing: Path) -> list[LandingFile]:
    files = sorted(p for p in landing.rglob("*") if p.is_file() and p.suffix in {".csv", ".jsonl"})
    return [LandingFile(p, file_sha256(p), route_for(p)) for p in files]


def plan_loads(files: list[LandingFile], loaded_hashes: set[str]) -> tuple[list[LandingFile], list[LandingFile]]:
    """Split files into (to_load, skipped).

    A file is skipped when its content hash was loaded in an earlier run or
    appears earlier in this same batch.
    """
    seen = set(loaded_hashes)
    to_load, skipped = [], []
    for f in files:
        if f.file_hash in seen:
            skipped.append(f)
        else:
            seen.add(f.file_hash)
            to_load.append(f)
    return to_load, skipped


def build_copy_sql(f: LandingFile) -> str:
    """COPY INTO statement for one staged file, adding lineage columns."""
    if not _SAFE_NAME.match(f.path.name) or not _SHA256.match(f.file_hash):
        raise ValueError(f"Unsafe file name or hash: {f.path.name}")
    table, file_format, n_cols = ROUTES[f.route_key]
    staged = f"@{STAGE}/{f.route_key}/{f.path.name}.gz"
    if n_cols is None:
        select_cols = "$1"
    else:
        select_cols = ", ".join(f"${i}" for i in range(1, n_cols + 1))
    return (
        f"COPY INTO {table} FROM ("
        f"SELECT {select_cols}, METADATA$FILENAME, '{f.file_hash}', CURRENT_TIMESTAMP()::TIMESTAMP_NTZ "
        f"FROM {staged}) "
        f"FILE_FORMAT = (FORMAT_NAME = '{file_format}') "
        f"ON_ERROR = 'ABORT_STATEMENT' FORCE = TRUE"
    )


# ---------------------------------------------------------------- Snowflake I/O
def connect():  # pragma: no cover - needs a Snowflake account
    import snowflake.connector

    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        password=os.environ["SNOWFLAKE_PASSWORD"],
        role=os.environ.get("SNOWFLAKE_ROLE", "TRANSFORMER"),
        warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE", "COMPUTE_WH"),
        database=os.environ.get("SNOWFLAKE_DATABASE", "RETAIL"),
    )


def load_file(cur, f: LandingFile) -> int:  # pragma: no cover
    cur.execute(
        f"PUT 'file://{f.path.resolve().as_posix()}' @{STAGE}/{f.route_key}/ AUTO_COMPRESS = TRUE OVERWRITE = TRUE"
    )
    cur.execute(build_copy_sql(f))
    rows_loaded = sum(int(r[3]) for r in cur.fetchall() if r and r[3] is not None)
    cur.execute(
        "INSERT INTO RAW.LOAD_AUDIT (FILE_NAME, FILE_HASH, TARGET_TABLE, ROW_COUNT, LOADED_AT) "
        "VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP()::TIMESTAMP_NTZ)",
        (f.path.name, f.file_hash, f.table, rows_loaded),
    )
    return rows_loaded


def run(landing: Path) -> None:  # pragma: no cover
    files = discover(landing)
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT FILE_HASH FROM RAW.LOAD_AUDIT")
        loaded = {r[0] for r in cur.fetchall()}
        to_load, skipped = plan_loads(files, loaded)
        for f in skipped:
            log.info("SKIP  %-45s already loaded (hash %s…)", f.path.name, f.file_hash[:12])
        for f in to_load:
            n = load_file(cur, f)
            log.info("LOAD  %-45s -> %-24s %5d rows", f.path.name, f.table, n)
        log.info("Done: %d loaded, %d skipped", len(to_load), len(skipped))
    finally:
        conn.close()


def main() -> None:  # pragma: no cover
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--landing", type=Path, default=Path("data/landing"))
    run(parser.parse_args().landing)


if __name__ == "__main__":
    main()
