"""The measurement must itself be correct, or every number it prints is a guess."""

from propops.evaluate import run


def test_emergency_recall_is_perfect_on_the_labelled_set():
    """This is the metric the business feels. Anything below 1.0 is a failing build."""
    result = run(provider="rules")
    assert result["emergency_recall"] == 1.0, result["emergencies_missed"]


def test_no_false_alarms_on_the_labelled_set():
    """Crying wolf trains people to ignore the queue."""
    result = run(provider="rules")
    assert result["false_alarms"] == []


def test_the_set_is_big_enough_to_mean_something():
    result = run(provider="rules")
    assert result["cases"] >= 40
    assert result["emergencies_in_set"] >= 8


def test_confusion_matrix_totals_match_the_case_count():
    result = run(provider="rules")
    total = sum(v for row in result["urgency_confusion"].values() for v in row.values())
    assert total == result["cases"]
