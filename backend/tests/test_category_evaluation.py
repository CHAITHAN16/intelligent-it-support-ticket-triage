import csv
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml"))

from evaluate_category_reviewed import evaluate, load_rows  # noqa: E402


class StubService:
    def triage(self, title, description):
        del title, description
        return type(
            "Result",
            (),
            {
                "category": "Software",
                "classification_confidence": 0.72,
                "category_probabilities": {
                    "Network": 0.08,
                    "Security": 0.10,
                    "Software": 0.72,
                    "Other": 0.10,
                },
            },
        )()


def _row(**overrides):
    row = {
        "example_id": "CAT-EVAL-TEST-001",
        "title": "Application fails",
        "description": "The application fails while opening a report.",
        "expected_category": "Software",
        "expected_team": "Software Support",
        "reviewer_rationale": "A single application is failing.",
        "review_status": "approved",
        "reviewer_id": "reviewer-a",
        "reviewed_at": "2026-11-30",
        "review_notes": "",
    }
    row.update(overrides)
    return row


def test_dataset_has_48_pending_balanced_examples_and_valid_routes():
    rows = load_rows()
    assert len(rows) == 48
    assert {status: sum(r["review_status"] == status for r in rows) for status in ("pending", "approved", "rejected")} == {
        "pending": 48,
        "approved": 0,
        "rejected": 0,
    }
    assert {category: sum(r["expected_category"] == category for r in rows) for category in ("Network", "Security", "Software", "Other")} == {
        "Network": 12,
        "Security": 12,
        "Software": 12,
        "Other": 12,
    }


def test_pending_rows_produce_no_metrics(capsys):
    result = evaluate([_row(review_status="pending", reviewer_id="", reviewed_at="")], StubService())
    assert result == {"approved_count": 0, "predictions": []}
    assert "metrics are unavailable" in capsys.readouterr().out


def test_approved_rows_report_classification_routing_and_predictions(capsys):
    result = evaluate([_row()], StubService())
    output = capsys.readouterr().out
    assert result["approved_count"] == 1
    assert result["accuracy"] == 1.0
    assert result["routing_accuracy"] == 1.0
    assert "precision=1.0000" in output
    assert "CAT-EVAL-TEST-001" in output
    assert "preliminary" in output


def test_approved_rows_reject_team_mismatch():
    with pytest.raises(ValueError, match="does not match configured route"):
        evaluate([_row(expected_team="Network Infrastructure")], StubService())


def test_approved_rows_require_reviewer_metadata():
    with pytest.raises(ValueError, match="require reviewer_id and reviewed_at"):
        evaluate([_row(reviewer_id="")], StubService())


def test_csv_loader_rejects_duplicate_example_ids(tmp_path):
    rows = [_row(review_status="pending"), _row(review_status="pending")]
    path = tmp_path / "duplicate.csv"
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError, match="must be unique"):
        load_rows(path)
