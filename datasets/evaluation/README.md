# Reviewed category evaluation set

`category_review_v1.csv` is a separate, human-review-gated evaluation fixture. It is not imported by any training or dataset-preparation script. The 48 examples were drafted for coverage and are **not ground truth**: every row starts with `review_status=pending` and is excluded from evaluation until reviewed and approved.

## Review before approval

For each row, a reviewer should read the title, description, rationale, expected category, and expected support team. Confirm that the example is realistic and that its primary issue belongs to the stated category under the support ownership policy. In boundary cases, verify that the rationale correctly identifies the primary issue even where other technologies are mentioned. Check that `expected_team` agrees with the current `RoutingService.route_category` mapping.

After review, set `review_status` to `approved` or `rejected`, enter a reviewer identifier and review date, and record any necessary correction or rejection reason in `review_notes`. Corrected examples must be reviewed again. Do not approve an example solely because it agrees with the model or a keyword rule. The evaluator scores only approved rows; pending and rejected rows are never treated as labeled ground truth.

The dataset is intentionally separate from `datasets/processed/` and should remain a held-out evaluation set. Do not copy these examples into model training data.

## Run

From the repository root in PowerShell:

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'backend')
python .\ml\evaluate_category_reviewed.py
```

The evaluator uses `TriageService`, which loads the currently configured category and priority artifacts. It calls the normal triage service and reports category probabilities/confidence as well as predicted category and routed team. It does not train, write artifacts, or modify records. If there are no approved examples, it reports that metrics are unavailable and exits successfully without inventing results.

Metrics from this small dataset are preliminary coverage checks, not definitive estimates of real-world accuracy. The examples are intentionally authored for evaluation and may not capture the full distribution of production tickets.
