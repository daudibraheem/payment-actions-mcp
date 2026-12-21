"""Build the fake payables database from the two CSVs in data/.

    python seed.py              # writes data/payables.db (replaces it)
    python seed.py --db x.db

The lock triggers are created after loading, so from then on nothing can
insert, update or delete in approved_vendor or invoice, and payment_action
can only be appended to.
"""

import argparse
import csv
import sqlite3
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE / "data"
DEFAULT_DB = DATA / "payables.db"

LOCKS = """
CREATE TRIGGER approved_vendor_no_insert BEFORE INSERT ON approved_vendor BEGIN SELECT RAISE(ABORT, 'approved_vendor is read-only'); END;
CREATE TRIGGER approved_vendor_no_update BEFORE UPDATE ON approved_vendor BEGIN SELECT RAISE(ABORT, 'approved_vendor is read-only'); END;
CREATE TRIGGER approved_vendor_no_delete BEFORE DELETE ON approved_vendor BEGIN SELECT RAISE(ABORT, 'approved_vendor is read-only'); END;
CREATE TRIGGER invoice_no_insert BEFORE INSERT ON invoice BEGIN SELECT RAISE(ABORT, 'invoice is read-only'); END;
CREATE TRIGGER invoice_no_update BEFORE UPDATE ON invoice BEGIN SELECT RAISE(ABORT, 'invoice is read-only'); END;
CREATE TRIGGER invoice_no_delete BEFORE DELETE ON invoice BEGIN SELECT RAISE(ABORT, 'invoice is read-only'); END;
CREATE TRIGGER payment_action_no_update BEFORE UPDATE ON payment_action BEGIN SELECT RAISE(ABORT, 'payment_action is append-only'); END;
CREATE TRIGGER payment_action_no_delete BEFORE DELETE ON payment_action BEGIN SELECT RAISE(ABORT, 'payment_action is append-only'); END;
"""


def load(conn: sqlite3.Connection, table: str, csv_path: Path) -> int:
    with csv_path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    cols = list(rows[0].keys())
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
    # Values go in exactly as they appear in the CSV: no trimming, no fixing.
    conn.executemany(sql, [[r[c] for c in cols] for r in rows])
    return len(rows)


def seed(db_path: Path = DEFAULT_DB) -> None:
    db_path = Path(db_path)
    db_path.unlink(missing_ok=True)
    conn = sqlite3.connect(db_path)
    with conn:
        conn.executescript((HERE / "schema.sql").read_text())
        v = load(conn, "approved_vendor", DATA / "vendor_master.csv")
        i = load(conn, "invoice", DATA / "invoices.csv")
        conn.executescript(LOCKS)
    conn.close()
    print(f"{db_path}: {v} vendors, {i} invoices, tables locked")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--db", type=Path, default=DEFAULT_DB)
    seed(p.parse_args().db)
