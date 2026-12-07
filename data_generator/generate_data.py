"""Generate realistic sample source files for the pipeline.

Simulates what a German company typically sends:
  * SAP ERP exports (semicolon CSV, German decimal comma, dates as YYYYMMDD,
    SAP field names: VBELN, POSNR, KUNNR, MATNR, ...)
  * Online shop orders as JSON Lines

The generator deliberately includes the cases a real pipeline must survive:
  * day 1  -> first full load (customers, materials, orders)
  * day 2  -> delta export: new orders + changed order lines (AEDAT set),
              changed customer master data, updated shop orders
  * day 3  -> a byte-identical resent file (must be skipped at ingestion) and
              an export whose window overlaps day 2 (same records, new file:
              must be deduplicated in dbt)

Usage:
    python data_generator/generate_data.py --out data/landing --days 3
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

SEED = 42
START_DATE = date(2026, 11, 2)

CITIES = [
    "Hamburg",
    "Berlin",
    "München",
    "Köln",
    "Frankfurt am Main",
    "Stuttgart",
    "Düsseldorf",
    "Leipzig",
    "Bremen",
    "Hannover",
    "Nürnberg",
    "Dortmund",
]
COMPANY_WORDS = ["Nord", "Elb", "Rhein", "Alpen", "Hansa", "Spree", "Main", "Weser"]
COMPANY_TYPES = ["Handel GmbH", "Technik AG", "Logistik GmbH", "Bau GmbH & Co. KG", "Systeme GmbH"]
PRODUCT_GROUPS = {
    "TOOLS": ["Akkuschrauber", "Bohrhammer", "Winkelschleifer", "Stichsäge", "Schlagschrauber"],
    "SAFETY": ["Schutzhelm", "Arbeitshandschuhe", "Schutzbrille", "Gehörschutz", "Warnweste"],
    "FASTEN": ["Schrauben-Set", "Dübel-Set", "Nieten-Set", "Kabelbinder", "Gewindestangen"],
    "STORAGE": ["Werkzeugkoffer", "Sortimentskasten", "Regalsystem", "Werkbank", "Rollcontainer"],
    "ELECTRIC": ["Verlängerungskabel", "Kabeltrommel", "LED-Strahler", "Multimeter", "Steckdosenleiste"],
}

SAP_ORDER_FIELDS = ["VBELN", "POSNR", "ERDAT", "AEDAT", "KUNNR", "MATNR", "KWMENG", "NETWR", "WAERK"]
SAP_CUSTOMER_FIELDS = ["KUNNR", "NAME1", "ORT01", "PSTLZ", "LAND1", "ERDAT"]
SAP_MATERIAL_FIELDS = ["MATNR", "MAKTX", "MATKL", "MEINS", "ERDAT"]


def de_decimal(value: float, places: int = 2) -> str:
    """Format a number the way SAP exports it in German locale: 1.234,50"""
    text = f"{value:,.{places}f}"
    return text.replace(",", "X").replace(".", ",").replace("X", ".")


def sap_date(d: date) -> str:
    return d.strftime("%Y%m%d")


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, delimiter=";", quoting=csv.QUOTE_MINIMAL)
        writer.writeheader()
        writer.writerows(rows)


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


class Generator:
    def __init__(self, seed: int = SEED) -> None:
        self.rng = random.Random(seed)
        self.customers: dict[str, dict] = {}
        self.materials: dict[str, dict] = {}
        self.prices: dict[str, float] = {}
        self.order_lines: dict[tuple[str, str], dict] = {}
        self.shop_orders: dict[str, dict] = {}
        self.next_vbeln = 5000001
        self.next_shop = 1

    # ---------- master data ----------
    def build_master_data(self, day: date) -> None:
        for i in range(1, 41):
            kunnr = f"{100000 + i:010d}"
            name = (
                f"{self.rng.choice(COMPANY_WORDS)}{self.rng.choice(['tec', 'werk', 'bau', 'mark', 'log'])} "
                f"{self.rng.choice(COMPANY_TYPES)}"
            )
            self.customers[kunnr] = {
                "KUNNR": kunnr,
                "NAME1": name,
                "ORT01": self.rng.choice(CITIES),
                "PSTLZ": f"{self.rng.randint(10000, 99999)}",
                "LAND1": "DE",
                "ERDAT": sap_date(day),
            }
        n = 10001
        for group, names in PRODUCT_GROUPS.items():
            for product in names:
                matnr = f"MAT-{n}"
                self.materials[matnr] = {
                    "MATNR": matnr,
                    "MAKTX": product,
                    "MATKL": group,
                    "MEINS": "ST",
                    "ERDAT": sap_date(day),
                }
                self.prices[matnr] = round(self.rng.uniform(4.5, 389.0), 2)
                n += 1

    # ---------- transactions ----------
    def new_sap_orders(self, day: date, n_orders: int) -> list[dict]:
        rows = []
        for _ in range(n_orders):
            vbeln = f"{self.next_vbeln:010d}"
            self.next_vbeln += 1
            kunnr = self.rng.choice(list(self.customers))
            for pos in range(1, self.rng.randint(1, 4) + 1):
                matnr = self.rng.choice(list(self.materials))
                qty = self.rng.randint(1, 25)
                line = {
                    "VBELN": vbeln,
                    "POSNR": f"{pos * 10:06d}",
                    "ERDAT": sap_date(day),
                    "AEDAT": "",
                    "KUNNR": kunnr,
                    "MATNR": matnr,
                    "KWMENG": de_decimal(qty, 3),
                    "NETWR": de_decimal(qty * self.prices[matnr]),
                    "WAERK": "EUR",
                }
                self.order_lines[(vbeln, line["POSNR"])] = line
                rows.append(line)
        return rows

    def change_sap_orders(self, day: date, n_changes: int, created_on: date) -> list[dict]:
        candidates = [k for k, v in self.order_lines.items() if v["ERDAT"] == sap_date(created_on)]
        changed = []
        for key in self.rng.sample(candidates, min(n_changes, len(candidates))):
            line = dict(self.order_lines[key])
            old_qty = round(float(line["KWMENG"].replace(".", "").replace(",", ".")))
            qty = self.rng.choice([q for q in range(1, 26) if q != old_qty])
            line["KWMENG"] = de_decimal(qty, 3)
            line["NETWR"] = de_decimal(qty * self.prices[line["MATNR"]])
            line["AEDAT"] = sap_date(day)
            self.order_lines[key] = line
            changed.append(line)
        return changed

    def change_customers(self, day: date, n: int) -> list[dict]:
        changed = []
        for kunnr in self.rng.sample(list(self.customers), n):
            cust = dict(self.customers[kunnr])
            cust["ORT01"] = self.rng.choice([c for c in CITIES if c != cust["ORT01"]])
            cust["PSTLZ"] = f"{self.rng.randint(10000, 99999)}"
            self.customers[kunnr] = cust
            changed.append(cust)
        return changed

    def new_shop_orders(self, day: date, n: int) -> list[dict]:
        records = []
        for _ in range(n):
            order_id = f"SO-2026-{self.next_shop:06d}"
            self.next_shop += 1
            created = datetime.combine(day, datetime.min.time()) + timedelta(minutes=self.rng.randint(0, 1439))
            lines = []
            for _ in range(self.rng.randint(1, 3)):
                sku = self.rng.choice(list(self.materials))
                lines.append({"sku": sku, "quantity": self.rng.randint(1, 5), "unit_price_net": self.prices[sku]})
            rec = {
                "order_id": order_id,
                "created_at": created.isoformat(),
                "updated_at": created.isoformat(),
                "customer_email": f"kunde{self.rng.randint(1, 500)}@example.de",
                "currency": "EUR",
                "status": "paid",
                "lines": lines,
            }
            self.shop_orders[order_id] = rec
            records.append(rec)
        return records

    def update_shop_orders(self, day: date, n: int, created_on: date) -> list[dict]:
        candidates = [k for k, v in self.shop_orders.items() if v["created_at"].startswith(created_on.isoformat())]
        updated = []
        for order_id in self.rng.sample(candidates, min(n, len(candidates))):
            rec = json.loads(json.dumps(self.shop_orders[order_id]))
            rec["lines"][0]["quantity"] = rec["lines"][0]["quantity"] + 1
            rec["updated_at"] = datetime.combine(day, datetime.min.time()).replace(hour=9).isoformat()
            self.shop_orders[order_id] = rec
            updated.append(rec)
        return updated


def generate(out: Path, days: int = 3, seed: int = SEED) -> list[Path]:
    gen = Generator(seed)
    written: list[Path] = []
    prev_orders: list[dict] = []
    for d in range(days):
        day = START_DATE + timedelta(days=d)
        tag = sap_date(day)
        folder = out / day.isoformat()

        if d == 0:
            gen.build_master_data(day)
            customers = list(gen.customers.values())
            materials = list(gen.materials.values())
            orders = gen.new_sap_orders(day, 30)
            shop = gen.new_shop_orders(day, 20)
        else:
            customers = gen.change_customers(day, 2) if d == 1 else []
            materials = []
            prev_day = day - timedelta(days=1)
            orders = gen.new_sap_orders(day, 25) + gen.change_sap_orders(day, 8, prev_day)
            if d >= 2:
                # overlapping export window: 5 unchanged rows from yesterday's file appear again
                orders = prev_orders[:5] + orders
            shop = gen.new_shop_orders(day, 18) + gen.update_shop_orders(day, 3, prev_day)

        if customers:
            p = folder / f"sap_customers_{tag}.csv"
            write_csv(p, SAP_CUSTOMER_FIELDS, customers)
            written.append(p)
        if materials:
            p = folder / f"sap_materials_{tag}.csv"
            write_csv(p, SAP_MATERIAL_FIELDS, materials)
            written.append(p)
        p = folder / f"sap_sales_orders_{tag}.csv"
        write_csv(p, SAP_ORDER_FIELDS, orders)
        written.append(p)
        p = folder / f"shop_orders_{tag}.jsonl"
        write_jsonl(p, shop)
        written.append(p)

        if d >= 2:
            # the source system resends yesterday's files unchanged under a new name
            prev_folder = out / (day - timedelta(days=1)).isoformat()
            prev_tag = sap_date(day - timedelta(days=1))
            for name in (f"sap_sales_orders_{prev_tag}.csv", f"shop_orders_{prev_tag}.jsonl"):
                src = prev_folder / name
                stem, ext = name.rsplit(".", 1)
                dst = folder / f"{stem}_resend.{ext}"
                shutil.copyfile(src, dst)
                written.append(dst)
        prev_orders = orders
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path("data/landing"))
    parser.add_argument("--days", type=int, default=3)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    files = generate(args.out, args.days, args.seed)
    for f in files:
        print(f)


if __name__ == "__main__":
    main()
