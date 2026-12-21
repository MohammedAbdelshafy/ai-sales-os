# SalesOS

A small command-line tool that takes an approved opportunities CSV and creates a reviewable qualification queue, next-action list and exception report. It shows the evidence behind each rule and keeps follow-up drafts for a person to review.
It organizes records you supply; it does not send outreach automatically or prove that an opportunity will convert.

Brand: **SalesOS**. The repository, package and command identifiers remain unchanged.

## Install

Requires Python 3.9+ (stdlib only, no dependencies).

```bash
git clone https://github.com/MohammedAbdelshafy/ai-sales-os.git
cd ai-sales-os
```

## Usage

```bash
python3 -m ai_sales_os qualify \
  --opps samples/opportunities.csv \
  --icp samples/icp.yaml \
  --out ./out \
  --run-date 2026-10-06
```

Expected result with the sample data: `evaluated 7 rows, 1 qualified -> ./out`

Exit codes: `0` = success; `2` = input or usage error (missing file, bad
`--run-date`, unreadable config, unwritable output directory). Error details
go to stderr; no traceback is printed for these expected failures.

## Inputs

- `opportunities.csv` — one row per opportunity. Recognized columns: `id`,
  `company`, `contact`, `stage`, `value`, `last_touch_date`, `owner`, `source`,
  `suppressed`. Unknown columns are ignored; missing recognized columns are
  treated as blank.
- ICP config (`icp.yaml` or JSON):
  - `min_value` / `max_value` — deal-size band (numbers)
  - `allowed_stages` — list of stage names considered workable
  - `required_fields` — list of columns that must be non-empty
  - `excluded_domains` — email domains that are never worked
  - `stale_after_days` — deals older than this since last touch are stale
  - `suppressed_values` (optional) — strings treated as "suppressed" in the
    `suppressed` column

## Outputs (in `--out`)

- `next_actions.csv` — `id, action, deadline, reason`. Deadlines derive from
  (stage, days-since-last-touch, `--run-date`) only.
- `exceptions.md` — manager report: missing required data, stale or
  future-dated deals, value outside the ICP band, suppressed/excluded
  records. A `last_touch_date` in the future fails the freshness rule and is
  listed here (it is not treated as stale).
- `qualified.json` — full per-row evidence: each rule's pass/fail + evidence,
  score, and provenance (source file, row number, ICP file used).
- `run_meta.json` — run id, run date, run timestamp, input file checksums.

## Determinism / idempotency

Re-running with the same inputs and the same `--run-date` produces
byte-identical `next_actions.csv`, `exceptions.md` and `qualified.json`.
Timestamps and random run ids go only into `run_meta.json`. Omit
`--run-date` to default to today's date.

## Tests

```bash
python3 -m unittest discover -s tests
```

Covers: ICP pass/fail rules, deadline computation, exception detection
(stale + missing fields), and idempotency (two runs → identical outputs).

## Limits

- Reads CSV and YAML/JSON from local files only; it does not connect to any
  CRM. Updating CRM records is deliberately out of scope — export the CSVs
  and re-import after human review.
- The built-in YAML parser supports only simple mappings, nested mappings
  and lists; complex YAML features are rejected — use JSON in that case.
- Value parsing handles plain numbers and `$1,250.00`-style amounts; dates
  accept `YYYY-MM-DD` plus a few common variants. Unparseable values fail
  closed with evidence rather than being guessed.
- Recommendations are for a human to review. The tool never sends email,
  messages, or calls.

## License

MIT — see [LICENSE](LICENSE).

## Client success / retention review

SalesOS can also evaluate a local, evidence-backed client snapshot and produce
health and next-action reports. This is an offline review tool: it does not
write to a CRM, email or message clients, or make renewal decisions.

```bash
python3 -m ai_sales_os client-success \
  --clients samples/clients.csv \
  --out ./client-success-out \
  --run-date 2026-12-21
```

Required CSV columns:

`id, company, owner, onboarding_status, outcome_score, delivery_score,
adoption_pct, sponsor_status, support_status, payment_status,
last_checkin_date, renewal_date, evidence_note`.

- Scores are 0–100. Empty or invalid scores stay unknown.
- `onboarding_status`: `not_started | in_progress | complete | unknown`.
- `sponsor_status`: `engaged | quiet | changed | unknown`.
- `support_status`: `healthy | elevated | critical | unknown`.
- `payment_status`: `current | overdue | unknown`.
- Dates use `YYYY-MM-DD`; blank dates stay unknown.
- `evidence_note` must identify the dated source for the snapshot. Without it,
  the client is `UNKNOWN` and the only generated task is to attach evidence.
- A weighted health score is shown only when at least 70% of the weighted
  indicators are evidenced. Overdue payment or critical support forces RED.
- Outputs: `client_health.csv`, `client_actions.csv` and
  `client_success.md`. Existing inputs are never modified.

Health thresholds are operating defaults, not customer sentiment or renewal
predictions. Calibrate them against accepted delivery and renewal history before
using them for commercial decisions.
