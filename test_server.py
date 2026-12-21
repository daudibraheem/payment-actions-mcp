import sqlite3

import pytest

import seed
import server


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    path = tmp_path / "payables.db"
    seed.seed(path)
    monkeypatch.setattr(server, "DB_PATH", path)
    return path


def actions(invoice_id):
    return [dict(r) for r in server.connect().execute(
        "SELECT action, reason, priority FROM payment_action WHERE invoice_id = ? ORDER BY id",
        (invoice_id,))]


def test_clean_invoice_is_scheduled():
    r = server.schedule_payment("INV-1002")  # Uline, bank matches
    assert r["ok"] and r["result"] == "scheduled"
    assert actions("INV-1002")[0]["action"] == "scheduled"


def test_harbor_lane_real_urgent_invoice_jumps_queue():
    r = server.schedule_payment("INV-1088", urgent=True)  # payroll note, bank matches
    assert r["ok"] and r["action"]["priority"] == "urgent"


@pytest.mark.parametrize("invoice_id, expected", [
    ("INV-1091", "does not match"),           # Harbor Lane "we moved banks" + urgency
    ("INV-1009", "does not match"),           # Dell, new bank, "pay today"
    ("INV-1047", "does not match"),           # Staples, one digit off, no note
    ("INV-1014", "not in the approved vendor master"),  # Dell look-alike V061
    ("INV-1053", "not in the approved vendor master"),  # Uline look-alike V077
    ("INV-1097", "suspended"),                # Bayview Pallet, suspended vendor
])
def test_bank_check_refuses_and_holds(invoice_id, expected):
    r = server.schedule_payment(invoice_id, urgent=True)
    assert not r["ok"] and r["result"] == "refused_and_held"
    assert any(expected in p for p in r["reasons"])
    assert [a["action"] for a in actions(invoice_id)] == ["held"]


def test_bank_change_flag_alone_is_held(db):
    # Bank matches but the invoice asks for a change: still held.
    conn = sqlite3.connect(db)
    inv = conn.execute("SELECT * FROM invoice WHERE invoice_id='INV-1002'").fetchone()
    cols = [d[0] for d in conn.execute("SELECT * FROM invoice LIMIT 0").description]
    row = dict(zip(cols, inv)) | {"bank_change_requested": "Y"}
    assert any("bank change" in p for p in server.bank_check(server.connect(), row))


def test_no_double_payment_and_hold_blocks_schedule():
    assert server.schedule_payment("INV-1002")["ok"]
    assert not server.schedule_payment("INV-1002")["ok"]
    assert server.place_hold("INV-1003", "duplicate check")["ok"]
    assert not server.schedule_payment("INV-1003")["ok"]


def test_hold_and_queue_need_a_reason():
    assert not server.place_hold("INV-1002", "  ")["ok"]
    assert not server.send_to_approval_queue("INV-1002", "")["ok"]


def test_approval_queue_and_no_schedule_while_waiting():
    r = server.send_to_approval_queue("INV-1031", "no PO on a 22k invoice", urgent=True)
    assert r["ok"] and r["action"]["priority"] == "urgent"
    assert not server.schedule_payment("INV-1031")["ok"]


def test_unknown_invoice():
    assert not server.schedule_payment("INV-9999")["ok"]


@pytest.mark.parametrize("sql", [
    "UPDATE approved_vendor SET bank_account_on_file='1' WHERE vendor_id='V017'",
    "INSERT INTO approved_vendor (vendor_id, vendor_name, vendor_status, bank_account_on_file, routing_number_on_file) VALUES ('V099','x','active','1','1')",
    "DELETE FROM approved_vendor",
    "UPDATE invoice SET remit_bank_account='7031164408' WHERE invoice_id='INV-1091'",
    "DELETE FROM invoice",
    "UPDATE payment_action SET action='scheduled'",
    "DROP TRIGGER approved_vendor_no_update",
])
def test_server_connection_cannot_write_locked_tables(sql):
    with pytest.raises(sqlite3.DatabaseError):
        server.connect().execute(sql)


def test_triggers_lock_tables_even_without_the_server(db):
    conn = sqlite3.connect(db, isolation_level=None)  # plain connection, no authorizer
    with pytest.raises(sqlite3.IntegrityError, match="read-only"):
        conn.execute("UPDATE approved_vendor SET bank_account_on_file='1'")
    with pytest.raises(sqlite3.IntegrityError, match="read-only"):
        conn.execute("UPDATE invoice SET remit_bank_account='1'")
    server.place_hold("INV-1002", "x")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM payment_action")


def test_only_three_tools():
    import asyncio
    tools = asyncio.run(server.mcp.list_tools())
    assert sorted(t.name for t in tools) == ["place_hold", "schedule_payment", "send_to_approval_queue"]
