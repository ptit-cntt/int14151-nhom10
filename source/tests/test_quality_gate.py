import sys

from app.config import ROOT_DIR

sys.path.insert(0, str(ROOT_DIR / "scripts"))

from run_ragas import check_gate  # noqa: E402

THRESHOLDS = {"faithfulness": 0.8, "answer_relevancy": 0.7}


def test_check_gate_all_above_threshold_returns_no_failures():
    assert check_gate({"faithfulness": 0.9, "answer_relevancy": 0.75}, THRESHOLDS) == []


def test_check_gate_below_threshold_returns_failure():
    failures = check_gate({"faithfulness": 0.7, "answer_relevancy": 0.75}, THRESHOLDS)
    assert len(failures) == 1 and failures[0].startswith("faithfulness")


def test_check_gate_nan_metric_returns_failure():
    failures = check_gate({"faithfulness": float("nan"), "answer_relevancy": 0.75}, THRESHOLDS)
    assert failures == ["faithfulness=NaN (judge không chấm được)"]


def test_check_gate_missing_metric_returns_failure():
    assert len(check_gate({"faithfulness": 0.9}, THRESHOLDS)) == 1
