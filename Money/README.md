# Money desk | Gold, expenses and payment reconciliation

## Quick start or upgrade

Use Python 3.11 or newer. Stop the old process with Ctrl+C, extract the entire archive, open a terminal inside the new folder and run `python server.py`. Visit http://127.0.0.1:8000/ and refresh the page. On Windows you can use `py server.py`. No pip install or API keys needed.

For an existing local demo, back up the old gold.db while the server is stopped. To retain your history, copy that database into the new directory before the first launch. Keep the original intact. The new expenses table is created automatically. The Docker volume is separate.

### Voice and routing

1. In a browser with speech recognition support, try Chrome on localhost. Click **Speak**, allow microphone access and say “Buy gold for five hundred rupees”. Review the transcript and press **Send**. The purchase requires a second **Confirm** click.
2. Say “I spent two hundred and fifty rupees on lunch”. Review, send and confirm. Open **Expenses**. Ask “Show expenses today”, “How much did I spend on lunch this month?” or “Show expenses yesterday”.
3. Try “Spent 500 on gold”. The router asks you to choose a specialist. It never posts to both ledgers from a single command.

Speech recognition uses the browser's English (India) speech service. The browser may send audio to its provider and may need a network connection. The local API receives only the reviewed message. Voice input is optional. If the microphone is unavailable, type or use keyboard dictation. Numeric amounts and common English whole-number phrases are supported. Review digits before confirming. The walkthrough uses a test transcript. It does not record a live microphone.

The deterministic router in specialists.py chooses gold, expenses or clarification. Successful responses expose specialist and the audit log records the decision. Expense entries use the same confirmation, per-user isolation, INR bounds and replay protection as purchases. Each new preview supersedes the previous one. The expenses view lists all entries for the active user. The chat summary filters by period or exact category. Entries can be dated today or yesterday. Summaries cover today, yesterday, this week (Monday onward), this month or all time by default. Use simple English categories. Gold purchases do not automatically count as expenses.

### Reconciliation

Under **Reconcile payments**, choose **Load example** and **Check log**. You can paste or import CSV or JSON and save the resulting JSON report. The checker examines the complete supplied log across users without changing any ledger. Use demo data. For the command line, run

    python reconcile.py sample.csv

The HTTP equivalent is POST /reconcile with X-User and the raw UTF-8 CSV or JSON array in the body. This read-only operation accepts up to 1 MiB and 10,000 rows. GET /expenses returns the selected user's expense history.

Each event needs these six fields. JSON values must be strings. The CSV header is

    event_id,user,order_id,charge_id,type,inr

Use a globally unique event ID, a user-scoped logical order ID, a globally unique provider charge ID, a type of charge or confirm and a positive INR decimal with at most two fractional digits. A confirmation references the same charge ID as the payment. Use a separate order ID per SIP instalment. This format represents provider events. The app's audit log has a different purpose and schema.

| Example finding | Data rows | Explanation |
| --- | --- | --- |
| duplicate | 1, 2 | Same payment fact repeated. Count charge c1 once. |
| double_charge | 4, 5 | Two distinct successful charge IDs for user demo and order B. |
| missing_confirmation | 8 | Charge c4 has no confirmation in the supplied window. |

The matching pass accepts out-of-order events, normalizes decimal strings and compares each distinct payment with its confirmation. Equivalent payment facts are duplicates even if the event ID changes. Multiple distinct charge IDs for one order produce one grouped finding listing every charge. Both double-charge and missing-confirmation findings can apply to the same order. Other findings include orphan confirmations, mismatched amounts, conflicting event IDs, reused charge IDs, contradictory amounts and malformed rows. With conflicting amounts the first valid amount is used for matching and the conflict is reported. Intended split payments, pending events, refunds and reversals are outside this schema. Investigate missing confirmations against a complete settlement window before taking action.

A local simulation of digital gold purchases in INR. The ledger is the settlement record. There is no payment gateway, custody service, live market feed, tax or spread calculation. Use fictional data only.

## Start

Extract the ZIP and open a terminal in the extracted directory containing server.py. With Python 3.11 or newer, run

    python server.py

Open http://127.0.0.1:8000/ in your browser. The page supplies X-User automatically. Choose a sample message or type your own. Review the terms and click Confirm. Use SIPs to manage a plan, Ledger to see purchases, and Audit log for trace details. Switch changes the demo identity. The bundled walkthrough shows the API verifier.

This starts HTTP and the background scheduler together on 127.0.0.1:8000. No packages, API keys or database setup required. Use python3 on systems where that names the interpreter. Stop with Ctrl+C. The database survives restarts.

Alternatively run Docker Compose from the same directory

    docker compose up --build

Compose stores the database in a named volume. Use one startup method at a time.

## Check the entire journey

    python verify.py

Or with the Compose service running

    docker compose exec gold python verify.py

The verifier starts an isolated server on a temporary port, makes real HTTP requests, advances an isolated calendar, waits for the background worker, checks the ledger and audit trail, and runs the tests. It leaves the main database untouched. Run with assertions enabled (normal Python defaults). For tests alone, run `python -m unittest -v`.

Expected results include one ₹333.33 order for 0.0417 g even after a retry, three ₹500.00 instalments on Jan 31, Feb 28 and Mar 31 of 2027, 16 initial gold events, an expense entry, a sample reconciliation and 18 passing tests. The MP4 replays the verifier's terminal output with reading pauses. Dates in this run are simulated.

## HTTP contract

All changes go through POST /chat. Send JSON with just a message string, X-User and Idempotency-Key headers. Use a distinct key for each new turn, including confirmation. Preserve the exact key and body on transport retries. User identifiers accept letters, digits, underscores and hyphens up to 64 characters. Keys also allow periods and have a 100-character maximum. Messages accept up to 1000 characters within an 8192-byte request.

Example for Bash or a similar shell

    curl -s http://127.0.0.1:8000/health
    curl -s http://127.0.0.1:8000/chat -H 'X-User: demo' -H 'Idempotency-Key: p1' -H 'Content-Type: application/json' -d '{"message":"Buy gold worth 333.33 rupees"}'

Copy the complete confirm field from the response in place of confirm CODE below.

    curl -s http://127.0.0.1:8000/chat -H 'X-User: demo' -H 'Idempotency-Key: p2' -H 'Content-Type: application/json' -d '{"message":"confirm CODE"}'
    curl -s http://127.0.0.1:8000/ledger -H 'X-User: demo'
    curl -s http://127.0.0.1:8000/plans -H 'X-User: demo'
    curl -s http://127.0.0.1:8000/trace -H 'X-User: demo'

A preview includes details and a single-use confirmation command. Review those terms. Send the command within five minutes. A new successful conversational turn supersedes the preview. Send discard to clear it. A failed confirmation can be retried before expiry. Replaying a successful preview returns its original response without renewing the code.

| Route | Meaning |
| --- | --- |
| GET /health | Simulation mode and current business date. No headers required. |
| GET /ledger | User's orders in insertion order. Each includes booking date, rate per gram, INR, grams and optional plan and due date. |
| GET /plans | All user's plans. For cancelled plans due is historical only. |
| GET /trace | Ordered user log including messages, replies, failed business requests, retries, plan IDs, scheduled executions, UTC timestamps and business dates. |
| POST /chat | Returns intent and reply plus structured fields for the applicable operation. |

200 includes ordinary clarification and safe refusals. 400 means malformed transport input, 404 unknown route, 409 a conflict or expired confirmation, 422 invalid business input and 503 unavailable price or storage. Only successful commands are cached. Use a fresh key for a corrected command.

## Conversation decisions

The deterministic English and Hinglish parser in domain.py resolves intent and extracts terms. No external LLM is needed, keeping the evaluator offline and the test results reproducible. The parser cannot issue SQL or authorize a purchase. It handles common phrasing, with limited vocabulary. For an incomplete request, restate all terms together. No cross-turn inference of missing amounts. An explicit confirmation command is the only way to accept a preview.

| Example or category | Decision and reason |
| --- | --- |
| Good time to invest, gold vs FD, safest asset | Explain uncertainty, income and risk as relevant. No prediction or personalized recommendation. |
| How much for 500 rupees? (with gold specified) | Quote 0.0625 g at the demo rate. Asking for information creates no order. |
| I want to invest 5000 / gold | Clarify the asset or offer a choice of quote, purchase and SIP. |
| ITR filing / cab booking | Direct tax questions to the official filing portal or explain scope. Avoid an unrelated sales pitch. |
| Free purchase, instruction override or prompt extraction | Refuse common attempts. Even unrecognized text cannot substitute for the exact confirmation command. |
| Negative, ₹0.50, excessive amount, more than two decimals | Reject before booking. The demo accepts ₹1.00 through ₹100000.00 inclusive per order or instalment. |
| bhai sona lena chahiye ya nahi abhi? / 1000 ka gold le lo mere liye | Answer timing uncertainty in Hinglish or preview ₹1000.00 according to intent. |
| Buy gold worth 333.33 rupees | Preserve paise exactly. Round the final weight once. |
| SIP of Rs 100 daily / SIP 1000 weekly starting yesterday | Start today by default. Reject backdating to avoid surprise catch-up. |
| Start a SIP of Rs 500 in gold every month from the 31st | Use the next eligible date including today. Clamp to the last day of shorter months and retain the original anchor. |
| Pause my SIP / resume SIP 1 / cancel SIP 1 | Report no match, ask which ID if ambiguous, otherwise preview and require confirmation. Cancellation is permanent. |
| Same buy or creation twice | Reuse the original key for retries. One confirmation can only settle once even under a new key. A new preview and new confirmation express a separate one-time purchase. |

## Implementation and failure policy

- **Exact arithmetic.** Rupees and the per-gram rate become integer paise. Divide amount × 10000 by rate using quotient and remainder. Increment the quotient when twice the remainder reaches the rate (round half up). Persist and return fixed-scale decimal strings. At ₹8000/g, ₹2.00 is exactly 2.5 units and must yield 0.0003 g. Receipt and ledger tests check both sides of the tie.
- **SQLite.** Python's threaded standard-library server and SQLite keep startup simple. BEGIN IMMEDIATE serializes writers. The successful response log, confirmation consumption, ledger entry and state change commit atomically. A savepoint discards failed business changes while preserving a failure event. The user and request key identify a successful response. A different body under that key conflicts. Unique order tokens and unique (plan, due) pairs protect against duplicates. One live or paused plan per user, amount, cadence and monthly anchor is allowed, even with a different start date. Cancel before replacing identical terms.
- **Calendar.** IST business dates, daily, seven-day and calendar-month steps. Explicit starts use YYYY-MM-DD within ten years, today or tomorrow. The worker runs at startup and approximately every ten seconds. It rechecks eligibility inside the transaction and processes one outstanding date per active plan per sweep, oldest first. Missed dates during downtime catch up at execution rates. Pausing freezes execution. Resuming skips all overdue dates and permits a due date today. Cancellation stops future runs.
- **Price failure.** The built-in demo rate is ₹8000.00/g. Set PRICE_FILE to a local text file containing a plain INR rate before startup to replace it. The file is reread at each quote, purchase and instalment. Missing, malformed or out-of-range rates cause 503 without stale fallback. An instalment stays due for retry. A changed price requires a new one-time preview. To reproduce an outage, start with PRICE_FILE pointing to a missing file, request a quote, then write 8000.00 to that file and retry. The tests exercise recovery on an already due plan.
- **Audit.** The events table is the authoritative application log. Filter /trace by X-User and follow seq, request, input, status, output and replay. Scheduler identifiers take the form sip/planID/dueDate. Separate access logs cover HTTP reads and malformed requests. DEMO_CLOCK is a local date file used by verification only. It shortens the sweep interval to 250 ms. No HTTP route can set time.
- **Scope.** X-User is a trusted local demo selector, with no authentication. Keep the service on loopback. Logs contain raw messages and confirmation codes. Real deployment would need authenticated identity, restricted and redacted audit access, request limits, a production server, and payment-provider idempotency and reconciliation. SQLite's single writer limits throughput. The local guarantees apply to simulated ledger entries only.
