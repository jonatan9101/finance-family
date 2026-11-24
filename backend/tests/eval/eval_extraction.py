import json
from pathlib import Path
import pytest
from backend.app.domain.shared.enums import SourceType
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.ai.extraction.hybrid_extractor import HybridFinancialExtractor
from backend.app.infrastructure.ai.extraction.rule_based_extractor import RuleBasedExtractor
from backend.app.infrastructure.ai.llm.mock_llm import MockLLMAdapter
from backend.tests.async_helper import run_sync


def load_dataset():
    path = Path(__file__).resolve().parent.parent.parent.parent / "docs" / "evaluation" / "dataset.json"
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def test_evaluate_extraction_precision_recall_f1():
    dataset = load_dataset()
    samples = dataset["extraction_samples"]

    rules_extractor = RuleBasedExtractor()
    mock_llm = MockLLMAdapter()
    hybrid_extractor = HybridFinancialExtractor(mock_llm)

    # Metrics counters
    tp = 0
    fp = 0
    fn = 0
    tn = 0
    attribute_matches = 0
    total_completed = 0

    results_table = []

    for s in samples:
        text = s["text"]
        expected = s["expected"]
        exp_has_movement = expected["has_movement"]

        # Run extraction
        item = SourceItem(
            id="",
            household_id="hh-eval",
            import_batch_id="batch-eval",
            source_type=SourceType.WHATSAPP_TEXT,
            original_text=text,
        )
        extracted = run_sync(hybrid_extractor.extract_candidate(item))
        pred_has_movement = extracted is not None

        if exp_has_movement and pred_has_movement:
            tp += 1
            # Check attribute accuracy
            exp_amount = expected.get("amount")
            exp_cat = expected.get("category")
            pred_amount = f"{extracted.amount.amount:.2f}"
            pred_cat = extracted.category.name

            amount_ok = pred_amount == exp_amount
            cat_ok = pred_cat == exp_cat
            if amount_ok and cat_ok:
                attribute_matches += 1
            total_completed += 1

            results_table.append({
                "id": s["id"],
                "text": text,
                "truth": "movement",
                "pred": "movement",
                "amount_match": amount_ok,
                "category_match": cat_ok,
            })
        elif not exp_has_movement and not pred_has_movement:
            tn += 1
            results_table.append({
                "id": s["id"],
                "text": text,
                "truth": "non_movement",
                "pred": "non_movement",
                "status": "correctly_rejected",
            })
        elif not exp_has_movement and pred_has_movement:
            fp += 1
            results_table.append({
                "id": s["id"],
                "text": text,
                "truth": "non_movement",
                "pred": "movement",
                "error": "false_positive",
            })
        else:
            fn += 1
            results_table.append({
                "id": s["id"],
                "text": text,
                "truth": "movement",
                "pred": "non_movement",
                "error": "false_negative",
            })

    # Calculations
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    attribute_accuracy = attribute_matches / total_completed if total_completed > 0 else 0.0

    # Invariants for academic rigor
    assert fp == 0, f"False positives detected: questions/futures/hypotheticals converted to movements! fp={fp}"
    assert precision == 1.0, f"Expected precision 1.0, got {precision}"
    assert recall >= 0.85, f"Expected recall >= 0.85, got {recall}"
    assert f1 >= 0.90, f"Expected F1 >= 0.90, got {f1}"
    assert attribute_accuracy >= 0.85, f"Expected attribute accuracy >= 0.85, got {attribute_accuracy}"

    print(json.dumps({
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "attribute_accuracy": attribute_accuracy,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
    }))
