"""Evidence-based client success scoring and retention actions.

This module operates on a user-supplied CSV snapshot. It never contacts clients,
writes to a CRM, or treats an unsupported score as verified. Every usable
health assessment requires a row-level evidence note.
"""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional


WEIGHTS = {
    "outcome_score": 30,
    "delivery_score": 20,
    "adoption_pct": 15,
    "sponsor_status": 15,
    "support_status": 10,
    "payment_status": 10,
}
SPONSOR_SCORES = {"engaged": 100.0, "quiet": 50.0, "changed": 20.0, "unknown": None}
SUPPORT_SCORES = {"healthy": 100.0, "elevated": 60.0, "critical": 0.0, "unknown": None}
PAYMENT_SCORES = {"current": 100.0, "overdue": 0.0, "unknown": None}
ONBOARDING_STATES = {"not_started", "in_progress", "complete", "unknown"}
REQUIRED_COLUMNS = (
    "id", "company", "owner", "onboarding_status",
    "outcome_score", "delivery_score", "adoption_pct",
    "sponsor_status", "support_status", "payment_status",
    "last_checkin_date", "renewal_date", "evidence_note",
)
HEALTH_FIELDS = [
    "id", "company", "owner", "health_state", "health_score",
    "coverage_percent", "days_since_checkin", "days_to_renewal",
    "onboarding_status", "sponsor_status", "support_status",
    "payment_status", "evidence_note", "primary_action", "warnings",
]
ACTION_FIELDS = ["client_id", "company", "owner", "priority", "action", "due_date", "reason"]


def _parse_score(value: str, field_name: str, warnings: list[str]) -> Optional[float]:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        number = float(raw)
    except ValueError:
        warnings.append(f"{field_name} is not numeric")
        return None
    if not 0 <= number <= 100:
        warnings.append(f"{field_name} must be between 0 and 100")
        return None
    return number


def _choice(value: str, allowed: set[str], field_name: str,
            warnings: list[str]) -> str:
    raw = (value or "").strip().lower() or "unknown"
    if raw not in allowed:
        warnings.append(f"{field_name} has unsupported value {raw!r}")
        return "unknown"
    return raw


def _parse_date(value: str, field_name: str, warnings: list[str]) -> Optional[date]:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        warnings.append(f"{field_name} must use YYYY-MM-DD")
        return None


def read_clients_csv(path: str | Path) -> list[dict]:
    """Read a client snapshot and retain the source row number."""
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"clients file not found: {source}")
    with source.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("clients CSV is empty or has no header")
        fields = [field.strip() for field in reader.fieldnames if field]
        missing = [field for field in REQUIRED_COLUMNS if field not in fields]
        if missing:
            raise ValueError("clients CSV missing required columns: " + ", ".join(missing))
        records = []
        for row_number, raw in enumerate(reader, start=1):
            row = {
                (key or "").strip(): (value.strip() if isinstance(value, str) else "")
                for key, value in raw.items() if key
            }
            row["_row_number"] = row_number
            records.append(row)
    return records


def evaluate_client(row: dict, run_date: date) -> tuple[dict, list[dict]]:
    """Return a health record and recommended actions for one client."""
    warnings: list[str] = []
    row_number = row.get("_row_number", 1)
    client_id = (row.get("id") or "").strip() or f"row-{row_number}"
    company = (row.get("company") or "").strip() or "Unknown company"
    owner = (row.get("owner") or "").strip() or "UNASSIGNED"
    evidence_note = (row.get("evidence_note") or "").strip()
    evidence_valid = bool(evidence_note)

    onboarding = _choice(
        row.get("onboarding_status", ""), ONBOARDING_STATES,
        "onboarding_status", warnings,
    )
    sponsor = _choice(
        row.get("sponsor_status", ""), set(SPONSOR_SCORES),
        "sponsor_status", warnings,
    )
    support = _choice(
        row.get("support_status", ""), set(SUPPORT_SCORES),
        "support_status", warnings,
    )
    payment = _choice(
        row.get("payment_status", ""), set(PAYMENT_SCORES),
        "payment_status", warnings,
    )

    numeric_values = {
        "outcome_score": _parse_score(row.get("outcome_score", ""), "outcome_score", warnings),
        "delivery_score": _parse_score(row.get("delivery_score", ""), "delivery_score", warnings),
        "adoption_pct": _parse_score(row.get("adoption_pct", ""), "adoption_pct", warnings),
    }
    metric_values = {
        **numeric_values,
        "sponsor_status": SPONSOR_SCORES[sponsor],
        "support_status": SUPPORT_SCORES[support],
        "payment_status": PAYMENT_SCORES[payment],
    }

    # Without an evidence reference, supplied scores/statuses are not trusted.
    covered_weight = sum(
        WEIGHTS[name] for name, value in metric_values.items()
        if value is not None
    ) if evidence_valid else 0
    coverage_percent = round(covered_weight, 1)
    if covered_weight >= 70:
        health_score = round(
            sum(WEIGHTS[name] * value for name, value in metric_values.items()
                if value is not None) / covered_weight,
            1,
        )
        if payment == "overdue" or support == "critical":
            health_state = "RED"
        elif health_score < 60:
            health_state = "RED"
        elif health_score < 80:
            health_state = "AMBER"
        else:
            health_state = "GREEN"
    else:
        health_score = None
        health_state = "UNKNOWN"
        if not evidence_valid:
            warnings.append("evidence_note is required before scoring this snapshot")
        else:
            warnings.append("less than 70% of weighted health inputs are evidenced")

    last_checkin = _parse_date(row.get("last_checkin_date", ""), "last_checkin_date", warnings)
    renewal = _parse_date(row.get("renewal_date", ""), "renewal_date", warnings)
    days_since_checkin = (run_date - last_checkin).days if last_checkin else None
    days_to_renewal = (renewal - run_date).days if renewal else None
    if days_since_checkin is not None and days_since_checkin < 0:
        warnings.append("last_checkin_date is in the future")
    if days_to_renewal is not None and days_to_renewal < 0:
        warnings.append("renewal_date has passed")

    actions: list[dict] = []

    def add_action(priority: str, action: str, due_in_days: int, reason: str) -> None:
        actions.append({
            "client_id": client_id,
            "company": company,
            "owner": owner,
            "priority": priority,
            "action": action,
            "due_date": (run_date + timedelta(days=max(0, due_in_days))).isoformat(),
            "reason": reason,
        })

    if not evidence_valid:
        add_action(
            "P0", "Attach evidence and revalidate the client snapshot", 1,
            "Health scoring is withheld until a dated evidence note is supplied.",
        )
    else:
        if payment == "overdue":
            add_action("P0", "Verify receivable and agree a finance recovery next step", 1,
                       "The evidenced payment status is overdue.")
        if support == "critical":
            add_action("P0", "Open a same-day client service recovery review", 1,
                       "The evidenced support status is critical.")
        if onboarding in {"not_started", "in_progress"}:
            add_action("P1", "Complete the remaining client onboarding checklist", 2,
                       f"onboarding_status={onboarding}.")
        if sponsor == "changed":
            add_action("P1", "Reconfirm sponsor, success criteria and decision cadence", 2,
                       "The recorded executive sponsor has changed.")
        elif sponsor == "quiet":
            add_action("P2", "Prepare a sponsor check-in and confirm engagement", 3,
                       "The recorded sponsor status is quiet.")
        if days_since_checkin is None or days_since_checkin > 14:
            add_action("P1", "Prepare weekly client status and schedule a check-in", 2,
                       "No check-in is recorded in the last 14 days.")
        if health_state in {"RED", "AMBER"}:
            add_action("P1" if health_state == "RED" else "P2",
                       "Create an evidence-based client recovery plan", 2,
                       f"Current calculated health state is {health_state}.")
        if days_to_renewal is not None and days_to_renewal <= 45:
            add_action("P1" if days_to_renewal < 0 else "P2",
                       "Prepare renewal and measured-value review", 1 if days_to_renewal < 0 else 5,
                       "Renewal is due or within the 45-day planning window.")

    actions.sort(key=lambda item: (
        {"P0": 0, "P1": 1, "P2": 2, "P3": 3}.get(item["priority"], 9),
        item["due_date"], item["action"],
    ))
    primary_action = actions[0]["action"] if actions else "Continue the agreed client success cadence"

    health_record = {
        "id": client_id,
        "company": company,
        "owner": owner,
        "health_state": health_state,
        "health_score": "" if health_score is None else health_score,
        "coverage_percent": coverage_percent,
        "days_since_checkin": "" if days_since_checkin is None else days_since_checkin,
        "days_to_renewal": "" if days_to_renewal is None else days_to_renewal,
        "onboarding_status": onboarding,
        "sponsor_status": sponsor,
        "support_status": support,
        "payment_status": payment,
        "evidence_note": evidence_note,
        "primary_action": primary_action,
        "warnings": "; ".join(warnings),
    }
    return health_record, actions


def write_client_success_reports(out_dir: str | Path, clients: list[dict],
                                 actions: list[dict], run_date: date) -> None:
    """Write deterministic CSV and Markdown reports; no source files are modified."""
    destination = Path(out_dir)
    destination.mkdir(parents=True, exist_ok=True)

    with (destination / "client_health.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=HEALTH_FIELDS)
        writer.writeheader()
        writer.writerows(clients)

    with (destination / "client_actions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=ACTION_FIELDS)
        writer.writeheader()
        writer.writerows(actions)

    counts = {state: sum(1 for client in clients if client["health_state"] == state)
              for state in ("GREEN", "AMBER", "RED", "UNKNOWN")}
    lines = [
        "# Client success review",
        "",
        f"Run date: {run_date.isoformat()}",
        f"Clients reviewed: {len(clients)}",
        "",
        "## Health distribution",
        "",
        f"- Green: {counts['GREEN']}",
        f"- Amber: {counts['AMBER']}",
        f"- Red: {counts['RED']}",
        f"- Unknown / insufficient evidence: {counts['UNKNOWN']}",
        f"- Follow-up actions: {len(actions)}",
        "",
        "## Priority actions",
        "",
    ]
    if actions:
        for action in actions:
            lines.append(
                f"- **{action['priority']} — {action['company']}**: "
                f"{action['action']} (owner: {action['owner']}; due: {action['due_date']}). "
                f"{action['reason']}"
            )
    else:
        lines.append("_No follow-up actions were generated._")
    lines.extend([
        "",
        "Health scores are a decision aid, not a guarantee of renewal or customer sentiment.",
        "Unknown or weakly evidenced data is not treated as healthy.",
        "This command generates local reports only; it does not contact clients or update a CRM.",
        "",
    ])
    (destination / "client_success.md").write_text("\n".join(lines), encoding="utf-8")
