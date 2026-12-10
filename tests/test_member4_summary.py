import pytest
from eval.member4.summarize_blind_eval import format_markdown, summarize_records


def test_summary_keeps_models_and_nonresults_separate():
    first = {"case": "sample", "step": 0, "arm": "runtime", "failures": []}
    rows, breakdown = summarize_records([
        {"model": "one"}, first, first,
        first | {"step": 1, "failures": ["missing observation"]},
        first | {"step": 2, "status": "BLOCKED"},
        first | {"step": 3, "failures": ["missing candidates"]},
        first | {"model": "two"},
    ])
    scored = {(row["model"], row["arm"]): row for row in rows}
    one = scored["one", "runtime"]
    assert (one["passed_steps"], one["failed_steps"], one["blocked_steps"], one["missing_steps"]) == (1, 1, 1, 1)
    assert one["pass_rate"] == "50.0%" and one["duplicate_rows"] == 1
    assert scored["two", "runtime"]["pass_rate"] == "100.0%"
    assert "one/runtime" in format_markdown(rows, breakdown)
    with pytest.raises(ValueError, match="Conflicting duplicate"):
        summarize_records([first, first | {"failures": ["missing candidates"]}])
