from pathlib import Path

import pytest

from ingestion.loader import (
    LandingFile,
    build_copy_sql,
    discover,
    file_sha256,
    plan_loads,
    route_for,
)


def _lf(name: str, h: str) -> LandingFile:
    return LandingFile(Path(name), h, route_for(Path(name)))


def test_route_for_picks_the_right_table():
    assert route_for(Path("sap_sales_orders_20261102.csv")) == "sap_sales_orders"
    assert route_for(Path("sap_customers_20261102.csv")) == "sap_customers"
    assert route_for(Path("shop_orders_20261102_resend.jsonl")) == "shop_orders"


def test_route_for_rejects_unknown_files():
    with pytest.raises(ValueError):
        route_for(Path("invoices_20261102.csv"))


def test_identical_content_has_identical_hash(tmp_path):
    a = tmp_path / "a.csv"
    b = tmp_path / "b.csv"
    a.write_text("VBELN;POSNR\n1;10\n")
    b.write_text("VBELN;POSNR\n1;10\n")
    assert file_sha256(a) == file_sha256(b)


def test_plan_skips_files_loaded_in_earlier_runs():
    files = [_lf("sap_sales_orders_1.csv", "a" * 64), _lf("sap_sales_orders_2.csv", "b" * 64)]
    to_load, skipped = plan_loads(files, loaded_hashes={"a" * 64})
    assert [f.path.name for f in to_load] == ["sap_sales_orders_2.csv"]
    assert [f.path.name for f in skipped] == ["sap_sales_orders_1.csv"]


def test_plan_skips_duplicates_inside_the_same_batch():
    files = [_lf("sap_sales_orders_1.csv", "c" * 64), _lf("sap_sales_orders_1_resend.csv", "c" * 64)]
    to_load, skipped = plan_loads(files, loaded_hashes=set())
    assert len(to_load) == 1 and len(skipped) == 1


def test_copy_sql_adds_lineage_columns():
    sql = build_copy_sql(_lf("sap_sales_orders_20261102.csv", "d" * 64))
    assert "COPY INTO RAW.SAP_SALES_ORDERS" in sql
    assert "$9, METADATA$FILENAME" in sql
    assert "d" * 64 in sql
    assert "RAW.SAP_CSV" in sql


def test_copy_sql_rejects_unsafe_names():
    bad = LandingFile(Path("sap_sales_orders_x';drop.csv"), "e" * 64, "sap_sales_orders")
    with pytest.raises(ValueError):
        build_copy_sql(bad)


def test_discover_on_generated_data(generated_landing):
    files = discover(generated_landing)
    to_load, skipped = plan_loads(files, set())
    # the two *_resend files of day 3 are byte-identical copies of day 2 files
    assert sorted(f.path.name for f in skipped) == [
        "sap_sales_orders_20261103_resend.csv",
        "shop_orders_20261103_resend.jsonl",
    ]
    assert len(to_load) == len(files) - 2
