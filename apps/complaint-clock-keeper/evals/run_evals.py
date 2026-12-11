from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import ComplaintStore, classify, parse_received_date


def run_mock_evals() -> dict:
    fixture_text = "My chequing account was charged an overdraft fee."
    fixture_date = parse_received_date("2028-01-10")
    labels = classify(fixture_text)

    with tempfile.TemporaryDirectory() as temp_dir:
        store = ComplaintStore(Path(temp_dir) / "eval.db")
        ticket = store.create_ticket(fixture_text, fixture_date, "web")
        approved = store.approve_ticket(ticket["id"], "eval-reviewer")

        checks = {
            "classification": labels == ["chequing_savings", "fees_charges"],
            "deadline": ticket["deadline"] == "2028-03-06",
            "human_review": ticket["status"] == "pending_human_review",
            "approval_audit": approved["audit"][-1]["action"] == "human_approval",
            "duplicate_approval_rejected": store.approve_ticket(ticket["id"], "eval-reviewer") is None,
        }
    return {
        "mode": "mock",
        "fixture": {
            "text": fixture_text,
            "received_date": fixture_date.isoformat(),
            "channel": "web",
        },
        "checks": checks,
        "passed": all(checks.values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mock", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    report = run_mock_evals()
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
