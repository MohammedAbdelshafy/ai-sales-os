"""Client-success scoring, evidence gates and deterministic reports."""
import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path

from ai_sales_os.client_success import (
    evaluate_client,
    read_clients_csv,
    write_client_success_reports,
)

RUN = date(2026, 12, 21)


def client(**overrides):
    row = {
        "id": "c-1",
        "company": "Example Co",
        "owner": "CSM",
        "onboarding_status": "complete",
        "outcome_score": "90",
        "delivery_score": "90",
        "adoption_pct": "90",
        "sponsor_status": "engaged",
        "support_status": "healthy",
        "payment_status": "current",
        "last_checkin_date": "2026-12-18",
        "renewal_date": "2027-06-01",
        "evidence_note": "KPI dashboard and support log reviewed 2026-12-21",
        "_row_number": 1,
    }
    row.update(overrides)
    return row


class TestClientSuccess(unittest.TestCase):
    def test_healthy_evidenced_client_scores_green(self):
        health, actions = evaluate_client(client(), RUN)
        self.assertEqual(health["health_state"], "GREEN")
        self.assertEqual(health["health_score"], 90.0)
        self.assertEqual(health["coverage_percent"], 100)
        self.assertEqual(actions, [])

    def test_overdue_payment_and_critical_support_force_red(self):
        health, actions = evaluate_client(
            client(payment_status="overdue", support_status="critical"), RUN
        )
        self.assertEqual(health["health_state"], "RED")
        self.assertEqual(actions[0]["priority"], "P0")
        self.assertIn("receivable", actions[0]["action"].lower())
        self.assertTrue(any("service recovery" in item["action"].lower() for item in actions))

    def test_missing_evidence_withholds_score_and_only_requests_evidence(self):
        health, actions = evaluate_client(client(evidence_note=""), RUN)
        self.assertEqual(health["health_state"], "UNKNOWN")
        self.assertEqual(health["health_score"], "")
        self.assertEqual(health["coverage_percent"], 0)
        self.assertEqual(len(actions), 1)
        self.assertIn("evidence", actions[0]["action"].lower())

    def test_incomplete_onboarding_creates_task(self):
        health, actions = evaluate_client(client(onboarding_status="in_progress"), RUN)
        self.assertTrue(any("onboarding" in item["action"].lower() for item in actions))

    def test_stale_checkin_and_renewal_create_actions(self):
        health, actions = evaluate_client(
            client(last_checkin_date="2026-11-20", renewal_date="2027-01-10"), RUN
        )
        action_text = " ".join(item["action"].lower() for item in actions)
        self.assertIn("check-in", action_text)
        self.assertIn("renewal", action_text)

    def test_low_coverage_is_unknown_not_green(self):
        health, actions = evaluate_client(
            client(
                outcome_score="",
                delivery_score="",
                adoption_pct="",
                sponsor_status="unknown",
                support_status="healthy",
                payment_status="current",
            ),
            RUN,
        )
        self.assertEqual(health["health_state"], "UNKNOWN")
        self.assertEqual(health["health_score"], "")
        self.assertLess(health["coverage_percent"], 70)

    def test_invalid_values_fail_closed_with_warnings(self):
        health, actions = evaluate_client(
            client(
                outcome_score="150",
                sponsor_status="maybe",
                last_checkin_date="not-a-date",
            ),
            RUN,
        )
        self.assertIn("outcome_score must be between 0 and 100", health["warnings"])
        self.assertIn("unsupported value", health["warnings"])
        self.assertIn("YYYY-MM-DD", health["warnings"])

    def test_csv_requires_declared_columns_and_preserves_row_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "clients.csv"
            path.write_text(
                "id,company\nc-1,Example Co\n", encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "missing required columns"):
                read_clients_csv(path)

    def test_reports_are_deterministic_and_do_not_modify_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "clients.csv"
            source.write_text(
                "id,company,owner,onboarding_status,outcome_score,delivery_score,"
                "adoption_pct,sponsor_status,support_status,payment_status,"
                "last_checkin_date,renewal_date,evidence_note\n"
                "c-1,Example Co,CSM,complete,90,90,90,engaged,healthy,current,"
                "2026-12-18,2027-06-01,KPI dashboard 2026-12-21\n",
                encoding="utf-8",
            )
            original = source.read_bytes()
            rows = read_clients_csv(source)
            evaluated = [evaluate_client(row, RUN)[0] for row in rows]
            actions = [action for row in rows for action in evaluate_client(row, RUN)[1]]
            first, second = root / "out1", root / "out2"
            write_client_success_reports(first, evaluated, actions, RUN)
            write_client_success_reports(second, evaluated, actions, RUN)
            for filename in ("client_health.csv", "client_actions.csv", "client_success.md"):
                self.assertEqual((first / filename).read_bytes(), (second / filename).read_bytes())
            self.assertEqual(source.read_bytes(), original)
            with (first / "client_health.csv").open(newline="", encoding="utf-8") as handle:
                saved = list(csv.DictReader(handle))
            self.assertEqual(saved[0]["health_state"], "GREEN")


if __name__ == "__main__":
    unittest.main()
