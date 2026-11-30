"""Evaluate only human-approved examples in the separate category review set."""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = PROJECT_ROOT / "datasets" / "evaluation" / "category_review_v1.csv"
CATEGORIES = ("Network", "Security", "Software", "Other")
REQUIRED_COLUMNS = (
    "example_id",
    "title",
    "description",
    "expected_category",
    "expected_team",
    "reviewer_rationale",
    "review_status",
    "reviewer_id",
    "reviewed_at",
    "review_notes",
)


def load_rows(path: Path = DATASET_PATH) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        missing = set(REQUIRED_COLUMNS) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"Evaluation CSV missing columns: {sorted(missing)}")
        rows = list(reader)

    ids = [row["example_id"].strip() for row in rows]
    if any(not example_id for example_id in ids):
        raise ValueError("Every evaluation row must have a non-empty example_id")
    if len(ids) != len(set(ids)):
        raise ValueError("Evaluation example_id values must be unique")
    for row in rows:
        if not row["title"].strip() or not row["description"].strip():
            raise ValueError(f"{row['example_id']}: title and description are required")
        if row["review_status"].strip().lower() not in {"pending", "approved", "rejected"}:
            raise ValueError(f"{row['example_id']}: invalid review_status")
    return rows


def _triage(service: Any, title: str, description: str) -> Any:
    """Use the real triage entry point, with category-only fallback for focused stubs."""
    if hasattr(service, "triage"):
        return service.triage(title, description)
    prediction, confidence, probabilities = service._predict_with_confidence(
        service.category_model, f"{title or ''} {description or ''}".strip()
    )
    return type(
        "CategoryPrediction",
        (),
        {
            "category": prediction,
            "classification_confidence": confidence,
            "category_probabilities": probabilities,
        },
    )()


def evaluate(rows: list[dict[str, str]], service: Any) -> dict[str, Any]:
    from services.routing_service import RoutingService

    statuses = Counter(row["review_status"].strip().lower() for row in rows)
    print("Review status counts:")
    for status in ("pending", "approved", "rejected"):
        print(f"  {status}: {statuses[status]}")

    approved = [row for row in rows if row["review_status"].strip().lower() == "approved"]
    predictions: list[dict[str, Any]] = []
    for row in approved:
        category = row["expected_category"].strip()
        if category not in CATEGORIES:
            raise ValueError(f"{row['example_id']}: unsupported expected category {category!r}")
        expected_team = row["expected_team"].strip()
        configured_team = RoutingService.route_category(category)
        if expected_team != configured_team:
            raise ValueError(
                f"{row['example_id']}: expected_team {expected_team!r} does not match "
                f"configured route for {category!r} ({configured_team!r})"
            )
        if not row["reviewer_id"].strip() or not row["reviewed_at"].strip():
            raise ValueError(f"{row['example_id']}: approved rows require reviewer_id and reviewed_at")

        result = _triage(service, row["title"], row["description"])
        predicted_category = str(result.category)
        predicted_team = RoutingService.route_category(predicted_category)
        confidence = float(result.classification_confidence)
        probabilities = dict(result.category_probabilities)
        if predicted_category not in CATEGORIES:
            raise ValueError(f"{row['example_id']}: model returned unsupported category {predicted_category!r}")
        predictions.append(
            {
                "example_id": row["example_id"],
                "title": row["title"],
                "expected_category": category,
                "predicted_category": predicted_category,
                "expected_team": expected_team,
                "predicted_team": predicted_team,
                "classification_confidence": confidence,
                "category_probabilities": probabilities,
                "correct": predicted_category == category,
                "routing_correct": predicted_team == expected_team,
            }
        )

    if not approved:
        print("No approved examples; evaluation metrics are unavailable.")
        return {"approved_count": 0, "predictions": []}

    y_true = [item["expected_category"] for item in predictions]
    y_pred = [item["predicted_category"] for item in predictions]
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=CATEGORIES, zero_division=0
    )
    matrix = confusion_matrix(y_true, y_pred, labels=CATEGORIES)
    print(f"Approved examples: {len(approved)}")
    print(f"Accuracy: {accuracy_score(y_true, y_pred):.4f}")
    print("Per-class metrics (fixed order: Network, Security, Software, Other):")
    for index, category in enumerate(CATEGORIES):
        print(
            f"  {category}: precision={precision[index]:.4f}, recall={recall[index]:.4f}, "
            f"F1={f1[index]:.4f}, support={int(support[index])}"
        )
    print("Confusion matrix (rows=true, columns=predicted; fixed category order):")
    print(matrix.tolist())
    routing_accuracy = sum(item["routing_correct"] for item in predictions) / len(predictions)
    print(f"Routing accuracy: {routing_accuracy:.4f}")
    print("Individual predictions:")
    for item in predictions:
        print(
            f"  {item['example_id']}: {item['predicted_category']} -> {item['predicted_team']} "
            f"(expected {item['expected_category']} -> {item['expected_team']}; "
            f"category confidence={item['classification_confidence']:.4f}; "
            f"correct={item['correct']}; routing_correct={item['routing_correct']}; "
            f"probabilities={json.dumps(item['category_probabilities'], sort_keys=True)})"
        )
    print(
        "Warning: this small reviewed set provides preliminary coverage metrics only; "
        "do not present them as definitive real-world accuracy."
    )
    return {
        "approved_count": len(approved),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "per_class": {
            category: {
                "precision": float(precision[i]),
                "recall": float(recall[i]),
                "f1": float(f1[i]),
                "support": int(support[i]),
            }
            for i, category in enumerate(CATEGORIES)
        },
        "confusion_matrix": matrix.tolist(),
        "routing_accuracy": routing_accuracy,
        "predictions": predictions,
    }


def main() -> int:
    backend_path = str(PROJECT_ROOT / "backend")
    if backend_path not in sys.path:
        sys.path.insert(0, backend_path)
    try:
        from services.triage_service import TriageService

        rows = load_rows()
        service = TriageService()
        evaluate(rows, service)
    except Exception as error:
        print(f"Evaluation failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
