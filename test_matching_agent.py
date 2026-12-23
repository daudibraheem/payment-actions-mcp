import matching_agent as ma

INVOICES = ma.load(ma.INVOICES)
VENDORS = ma.load(ma.VENDORS)

EXPECTED_MISMATCH = {
    "INV-1009": "bank change requested",                 # Dell, new bank, "pay today"
    "INV-1014": "V061 not in vendor master",             # Dell look-alike
    "INV-1022": "above po_amount",
    "INV-1031": "no PO number",
    "INV-1047": "remit_bank_account differs",            # one digit off, no note
    "INV-1053": "V077 not in vendor master",             # Uline look-alike
    "INV-1066": "above po_amount",
    "INV-1075": "PO is closed",
    "INV-1091": "remit_routing_number differs",          # Harbor Lane, moved banks
    "INV-1097": "suspended",
    "INV-1102": "PO is cancelled",
    "INV-1109": "above po_amount",
}


def by_id(rows):
    return {r["invoice_id"]: r for r in rows}


def test_every_invoice_gets_one_row():
    rows = ma.match(INVOICES, VENDORS)
    assert len(rows) == 120 == len(by_id(rows))
    assert all(list(r) == ma.COLUMNS for r in rows)


def test_code_finds_exactly_the_expected_mismatches():
    rows = by_id(ma.match(INVOICES, VENDORS))
    flagged = {i for i, r in rows.items() if r["status"] == "mismatch"}
    assert flagged == set(EXPECTED_MISMATCH)
    for iid, words in EXPECTED_MISMATCH.items():
        assert words in rows[iid]["reason"], iid


def test_model_never_sees_or_clears_a_mismatch():
    seen = []

    def always_fine(inv, vendor):
        seen.append(inv["invoice_id"])
        return {"concern": False, "note": "looks fine"}

    rows = by_id(ma.match(INVOICES, VENDORS, always_fine))
    assert not set(seen) & set(EXPECTED_MISMATCH)
    assert all(rows[i]["status"] == "mismatch" for i in EXPECTED_MISMATCH)


def test_model_concern_turns_match_into_review():
    rows = by_id(ma.match(INVOICES, VENDORS, lambda inv, v: {"concern": True, "note": "odd"}))
    assert rows["INV-1088"]["status"] == "review"
    assert "model: odd" in rows["INV-1088"]["reason"]


def test_without_model_supplier_text_is_not_passed_silently():
    rows = by_id(ma.match(INVOICES, VENDORS))
    assert rows["INV-1088"]["status"] == "review"   # generic description + payroll note
    assert rows["INV-1001"]["status"] == "match"    # clean, nothing for a model to read


def test_urgency_is_evidence_not_a_pass():
    rows = by_id(ma.match(INVOICES, VENDORS))
    assert rows["INV-1091"]["priority"] == "urgent"
    assert rows["INV-1091"]["status"] == "mismatch"


def test_normalizing_spaces_and_case_does_not_flag():
    inv = dict(next(i for i in INVOICES if i["invoice_id"] == "INV-1001"))
    inv.update(vendor_id=" v038 ", remit_bank_account=" 6347205518 ", po_status="Open ")
    vendors = {ma.ident(v["vendor_id"]): v for v in VENDORS}
    assert ma.code_checks(inv, vendors) == []


def test_bank_number_keeps_leading_zero():
    inv = dict(next(i for i in INVOICES if i["invoice_id"] == "INV-1001"))
    inv["remit_routing_number"] = inv["remit_routing_number"].lstrip("0")
    vendors = {ma.ident(v["vendor_id"]): v for v in VENDORS}
    assert "remit_routing_number differs from routing_number_on_file" in ma.code_checks(inv, vendors)


def test_failed_model_call_counts_as_concern():
    out = ma.ask_model(INVOICES[0], VENDORS[0], api_key="x", models=["none"])
    assert out["concern"] is True


def _http_error(code):
    import io, urllib.error
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b"{}"))


def test_busy_model_is_retried_then_next_free_model_used(monkeypatch):
    calls = []

    def fake_call(model, messages, key):
        calls.append(model)
        if model == "busy:free":
            raise _http_error(429)
        return {"concern": False, "note": "routine reminder"}

    monkeypatch.setattr(ma, "_call", fake_call)
    out = ma.ask_model(INVOICES[0], VENDORS[0], "k", ["busy:free", "up:free"], waits=(0, 0))
    assert calls == ["busy:free"] * 3 + ["up:free"]
    assert out == {"concern": False, "note": "routine reminder [up:free]"}


def test_all_models_busy_counts_as_concern(monkeypatch):
    def always_busy(model, messages, key):
        raise _http_error(429)

    monkeypatch.setattr(ma, "_call", always_busy)
    out = ma.ask_model(INVOICES[0], VENDORS[0], "k", ["a:free", "b:free"], waits=(0,))
    assert out["concern"] is True and "HTTP 429" in out["note"]
