import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from urllib.request import Request, urlopen

from app.main import ComplaintStore, GREETING, classify, page_html, parse_received_date


class ComplaintStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = ComplaintStore(Path(self.temp_dir.name) / "test.db")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_classification_uses_controlled_labels(self):
        self.assertEqual(
            classify("My chequing account was charged an overdraft fee."),
            ["chequing_savings", "fees_charges"],
        )

    def test_ticket_persists_expected_data_and_deadline(self):
        ticket = self.store.create_ticket(
            "My chequing account was charged an overdraft fee.",
            date(2028, 1, 10),
            "web",
        )
        self.assertEqual(ticket["labels"], ["chequing_savings", "fees_charges"])
        self.assertEqual(ticket["deadline"], "2028-03-06")
        self.assertEqual(ticket["status"], "pending_human_review")
        self.assertIn("acknowledgement_draft", ticket)
        self.assertEqual(ticket["audit"][0]["action"], "ticket_created")

    def test_invalid_date_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "valid ISO date"):
            parse_received_date("not-a-date")

    def test_synthetic_fixture_date_is_accepted(self):
        self.assertEqual(parse_received_date("2028-01-10"), date(2028, 1, 10))

    def test_page_keeps_javascript_template_expressions(self):
        html = page_html()
        self.assertIn("Created ${result.id}", html)
        self.assertIn("/api/tickets/${button.dataset.review}/approve", html)
        self.assertIn("Complaint Clock Keeper | Team MCS", GREETING)
        self.assertIn("No complaints yet.", html)

    def test_approval_is_recorded_and_cannot_repeat(self):
        ticket = self.store.create_ticket("A fee was charged.", date(2028, 1, 10), "web")
        approved = self.store.approve_ticket(ticket["id"], "reviewer")
        self.assertEqual(approved["status"], "approved")
        self.assertEqual(approved["audit"][-1]["action"], "human_approval")
        self.assertIsNone(self.store.approve_ticket(ticket["id"], "reviewer"))


if __name__ == "__main__":
    unittest.main()
