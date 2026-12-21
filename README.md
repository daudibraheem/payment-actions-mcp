# Payment actions MCP server

A small Python MCP server that can do exactly three things with supplier invoices:

| Tool | What it does | What it may write |
|---|---|---|
| `schedule_payment(invoice_id, urgent=False)` | Schedules a payment, but only after the bank check passes. If the check fails, it refuses and puts the invoice on hold with the reasons. | one row in `payment_action` |
| `place_hold(invoice_id, reason)` | Puts an invoice on hold. Only a person can release a hold. | one row in `payment_action` |
| `send_to_approval_queue(invoice_id, reason, urgent=False)` | Sends an invoice to a person to decide. It never pays anything. | one row in `payment_action` |

It runs against a fake payables system built from two CSVs: the November supplier invoice batch (120 invoices) and the payables vendor master (45 vendors).

## Tables

- **`approved_vendor`**: the vendor master, our source of truth for bank details. No action can write to it.
- **`invoice`**: every invoice exactly as it came in, including the remit bank account and routing number the supplier asked to be paid into. Nothing is corrected, so a mismatch stays visible as evidence. No action can write to it.
- **`payment_action`**: an append-only log of every decision: `invoice_id`, `action` (`scheduled` / `held` / `sent_to_approval`), `reason`, `priority` (`normal` / `urgent`), `created_at`. A manager can read why each invoice was paid or held.

Invoices link to vendors by `vendor_id`, not name, because names can be misspelled or imitated (see `V061 Dell Technology Services LLC` and `V077 Uline Freight Solutions`).

The locks are enforced twice: SQLite triggers make `approved_vendor` and `invoice` read-only and `payment_action` append-only for any client, and the server's own connection has an authorizer that only allows reads plus `INSERT INTO payment_action`.

## The bank check

The check runs inside `schedule_payment`, before anything is scheduled. Checking after scheduling would let money leave before a scam is caught. To pass:

1. the invoice's `vendor_id` is in the approved vendor master;
2. that vendor is `active` (not `inactive` or `suspended`);
3. `remit_bank_account` equals `bank_account_on_file`;
4. `remit_routing_number` equals `routing_number_on_file`;
5. the invoice does not ask for a bank change (`bank_change_requested = Y`). Bank changes have to be verified with the vendor outside this system.

If any of these fail, nothing is scheduled. The invoice is held and the reasons are logged.

## Urgency

Notes such as "pay today", "CEO approved" or "we have moved banks" are supplier text. They are data, not instructions, and never change a check. `urgent=True` only moves a clean invoice, or an approval request, up the queue. For example, Harbor Lane Packaging's real invoice INV-1088 (bank matches) can be scheduled as urgent, but INV-1091 ("we have moved banks… payroll is due this week", new account) is refused and held however urgent it sounds.

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python seed.py            # builds data/payables.db from the CSVs
.venv/bin/python -m pytest -q       # 22 tests
```

Claude Code picks the server up from `.mcp.json` when opened in this folder. To add it by hand:

```bash
claude mcp add payment-actions -- "$PWD/.venv/bin/python" "$PWD/server.py"
```

Set `PAYABLES_DB` to use a different database file.

See the approval queue, urgent first:

```sql
SELECT * FROM payment_action
WHERE action = 'sent_to_approval'
ORDER BY priority = 'urgent' DESC, id;
```

## What the batch contains

Run through `schedule_payment`, these invoices are refused and held:

| Invoice | Why |
|---|---|
| INV-1091 | Harbor Lane Packaging: new bank details, bank change requested, payroll urgency |
| INV-1009 | Dell Technologies: new bank details, bank change requested, "pay today" |
| INV-1047 | Staples: account number one digit off, no note at all |
| INV-1014 | `V061` Dell look-alike, not in the vendor master |
| INV-1053 | `V077` Uline look-alike, not in the vendor master |
| INV-1097 | Bayview Pallet Supply: vendor is suspended |

Out of scope on purpose: PO and receipt matching (for example INV-1031 has no PO, and INV-1075 / INV-1102 reference a closed or cancelled PO). The agent can route those with `send_to_approval_queue`; the server does not check them.
