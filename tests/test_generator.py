import csv
import json

from data_generator.generate_data import de_decimal


def test_german_number_format():
    assert de_decimal(1234.5) == "1.234,50"
    assert de_decimal(3, 3) == "3,000"


def test_sap_files_are_semicolon_csv_with_sap_fields(generated_landing):
    path = generated_landing / "2026-11-02" / "sap_sales_orders_20261102.csv"
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh, delimiter=";"))
    assert rows, "day 1 must contain orders"
    assert set(rows[0]) == {"VBELN", "POSNR", "ERDAT", "AEDAT", "KUNNR", "MATNR", "KWMENG", "NETWR", "WAERK"}
    assert all(r["AEDAT"] == "" for r in rows), "first load has no changed records"


def test_day2_contains_changed_lines(generated_landing):
    path = generated_landing / "2026-11-03" / "sap_sales_orders_20261103.csv"
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh, delimiter=";"))
    changed = [r for r in rows if r["AEDAT"]]
    assert len(changed) == 8
    assert all(r["ERDAT"] == "20261102" for r in changed)


def test_day3_overlaps_previous_export(generated_landing):
    def keys(day, tag):
        p = generated_landing / day / f"sap_sales_orders_{tag}.csv"
        with p.open(encoding="utf-8") as fh:
            return {(r["VBELN"], r["POSNR"], r["NETWR"]) for r in csv.DictReader(fh, delimiter=";")}

    overlap = keys("2026-11-03", "20261103") & keys("2026-11-04", "20261104")
    assert len(overlap) == 5


def test_shop_updates_reuse_order_ids(generated_landing):
    def ids(day, tag):
        p = generated_landing / day / f"shop_orders_{tag}.jsonl"
        return [json.loads(line)["order_id"] for line in p.read_text(encoding="utf-8").splitlines()]

    assert len(set(ids("2026-11-02", "20261102")) & set(ids("2026-11-03", "20261103"))) == 3
