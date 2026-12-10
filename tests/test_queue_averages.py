import pytest
from generate_queue_compositions import average_queue
from src.queue_telemetry import STATES


def histories():
    return [{"seed": seed, "queue_buildup": [
        {"hour": slot / 6, **{state: (30 if seed == 0 else 0) for state in STATES}}
        for slot in range(6, 55)]} for seed in range(30)]


def test_queue_mean_includes_zero_seeds_and_all_timestamps():
    rows = average_queue(histories())
    assert len(rows) == 49
    assert rows[0]["time"] == "01:00" and rows[-1]["time"] == "09:00"
    for row in rows:
        assert all(row[state] == 1 for state in STATES)
        assert row["total_positions"] == 6
        assert row["physical_people"] == 5
        assert row["n_seeds"] == 30


def test_queue_mean_rejects_duplicate_seeds():
    runs = histories()
    runs[-1]["seed"] = 0
    with pytest.raises(ValueError, match="exactly once"):
        average_queue(runs)


def test_queue_mean_rejects_missing_timestamp():
    runs = histories()
    runs[0]["queue_buildup"].pop()
    with pytest.raises(ValueError, match="49 ten-minute"):
        average_queue(runs)
