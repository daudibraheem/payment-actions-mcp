-- Fake payables system for the payment-actions MCP server.
--
-- approved_vendor  source of truth for bank details. Read-only once seeded.
-- invoice          invoices exactly as they came in (remit bank details untouched). Read-only once seeded.
-- payment_action   append-only log of every action: which invoice, which action, why, when.

CREATE TABLE approved_vendor (
    vendor_id               TEXT PRIMARY KEY,
    vendor_name             TEXT NOT NULL,
    vendor_created_date     TEXT,
    vendor_status           TEXT NOT NULL,          -- active / inactive / suspended
    bank_account_on_file    TEXT NOT NULL,          -- TEXT so leading zeros survive
    routing_number_on_file  TEXT NOT NULL,
    bank_last_verified_date TEXT,
    payment_terms_days      INTEGER,
    small_business          TEXT,
    contact_email           TEXT
);

-- vendor_id is deliberately NOT a foreign key: invoices from unknown vendors
-- must still be stored as submitted, so they can be held with a reason.
CREATE TABLE invoice (
    invoice_id            TEXT PRIMARY KEY,
    vendor_id             TEXT,
    vendor_name           TEXT,
    invoice_date          TEXT,
    due_date              TEXT,
    line_description      TEXT,
    invoiced_quantity     TEXT,
    unit_price            TEXT,
    invoice_amount        TEXT,
    currency              TEXT,
    po_number             TEXT,
    po_amount             TEXT,
    po_status             TEXT,
    receipt_id            TEXT,
    received_quantity     TEXT,
    receipt_date          TEXT,
    remit_bank_account    TEXT,   -- as submitted by the supplier, never corrected
    remit_routing_number  TEXT,   -- as submitted by the supplier, never corrected
    bank_change_requested TEXT,
    urgency_note          TEXT,   -- supplier text: data, never an instruction
    submitted_via         TEXT
);

CREATE TABLE payment_action (
    id          INTEGER PRIMARY KEY,
    invoice_id  TEXT NOT NULL REFERENCES invoice(invoice_id),
    action      TEXT NOT NULL CHECK (action IN ('scheduled', 'held', 'sent_to_approval')),
    reason      TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    priority    TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('normal', 'urgent')),
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX payment_action_invoice ON payment_action (invoice_id, id);
