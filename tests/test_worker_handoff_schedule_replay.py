"""The research model preserves bounds; it does not assert a CI speedup."""

import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "worker_handoff_schedule_replay",
    ROOT / "scripts/research/replay_worker_handoff_schedule.py",
)
model = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(model)


def fixture():
    return json.loads((ROOT / "scripts/research/fixtures/worker_handoff_head_of_line.json").read_text())


@pytest.mark.parametrize("policy", ["largest", "drain"])
def test_complete_graph_keeps_dependencies_slots_and_reservations(policy):
    source = fixture()
    result = model.replay(source, policy)
    rows = {row["task"]: row for row in result["trace"]}
    assert result["completed_tasks"] == len(source["tasks"])
    assert result["max_reserved_bytes"] <= source["available_bytes"]
    assert result["max_outstanding_slots"] <= source["slot_limit"]
    for task in source["tasks"]:
        dependency = task["depends_on"]
        if dependency >= 0:
            assert rows[task["id"]]["start_s"] >= rows[dependency]["end_s"]
    edges = sorted({value for row in rows.values() for value in (row["start_s"], row["end_s"])})
    tasks = {row["id"]: row for row in source["tasks"]}
    for time in edges:
        active = [identity for identity, row in rows.items() if row["start_s"] <= time < row["end_s"]]
        assert len(active) <= source["width"]
        assert sum(tasks[identity]["reservation_bytes"] for identity in active) <= source["available_bytes"]


def test_slot_retires_only_after_consumer_not_producer():
    source = fixture()
    source["slot_limit"] = 1
    result = model.replay(source, "drain")
    rows = {row["task"]: row for row in result["trace"]}
    assert rows[2]["start_s"] == rows[1]["end_s"]
    assert result["max_outstanding_slots"] == 1


def test_no_universal_speedup_and_large_producers_still_complete():
    source = fixture()
    assert model.compare(source)["model_delta_s"] == 0
    # A different bounded graph makes consumer preference WORSE. This guards
    # against turning the illustrative policy into an unconditional claim.
    producer_rows = [(4, 500), (3, 400), (3, 600), (7, 600), (5, 300)]
    consumer_rows = [(43, 700), (34, 200), (27, 700), (48, 300), (49, 300)]
    for index, (producer, consumer) in enumerate(zip(producer_rows, consumer_rows)):
        for offset, (duration, reservation) in enumerate((producer, consumer)):
            row = source["tasks"][2 * index + offset]
            row["duration_s"], row["reservation_bytes"] = duration, reservation
    result = model.compare(source)
    assert result["model_delta_s"] == -24
    assert [row["model_wall_s"] for row in result["policies"]] == [114, 138]
    assert all(row["completed_tasks"] == 10 for row in result["policies"])


@pytest.mark.parametrize("field,value", [
    ("duration_s", 0), ("duration_s", float("nan")),
    ("duration_s", float("inf")), ("reservation_bytes", True),
    ("reservation_bytes", 1001), ("depends_on", 1), ("slot", 20),
])
def test_invalid_or_over_budget_graph_is_rejected(field, value):
    source = fixture()
    source["tasks"][0][field] = value
    with pytest.raises(ValueError):
        model.replay(source, "largest")


def line(event, task, pid, phase, timestamp, *, peak=8, reservation=400000000):
    return (f"pcc frontend admission event={event} task={task} pid={pid} "
            f"phase='{phase}' indices=[7] mapping_offset=0 "
            f"reservation_bytes={reservation} available_bytes=1000000000 "
            f"peak_bytes={peak} monotonic_s={timestamp}")


def log_with_retry():
    return "\n".join([
        line("start", 0, 10, "indexed-frontend", 1),
        line("cancel", 0, 10, "indexed-frontend", 2),
        line("start", 0, 11, "indexed-frontend", 3),
        line("retire", 0, 11, "indexed-frontend", 5, peak=300000000),
        line("start", 1, 12, "indexed-backend", 5),
        line("retire", 1, 12, "indexed-backend", 9),
    ])


def test_retry_is_disclosed_not_silently_modeled_as_new_completed_work():
    source, evidence = model.model_from_log(
        log_with_retry(), width=3, slot_limit=3, reservation="admission",
    )
    assert len(source["tasks"]) == 2
    assert [row["duration_s"] for row in source["tasks"]] == [2, 4]
    assert evidence["cancelled_attempts_omitted"] == 1
    assert evidence["cancelled_worker_seconds_omitted"] == 1
    assert evidence["observed_successful_attempt_span_s"] == 6


def test_completed_peak_sensitivity_never_reduces_a_reservation():
    before, _ = model.model_from_log(log_with_retry(), width=3, slot_limit=3, reservation="admission")
    after, _ = model.model_from_log(log_with_retry(), width=3, slot_limit=3, reservation="completed-peak")
    assert after["tasks"][0]["reservation_bytes"] == 509217728
    for old, new in zip(before["tasks"], after["tasks"]):
        assert new["reservation_bytes"] >= old["reservation_bytes"]


@pytest.mark.parametrize("text", ["", log_with_retry().splitlines()[0],
    log_with_retry().replace("task=1", "task=3"),
    log_with_retry() + "\n" + line("retire", 1, 12, "indexed-backend", 10),
])
def test_incomplete_unpaired_and_duplicate_terminal_logs_fail_closed(text):
    with pytest.raises(ValueError):
        model.model_from_log(text, width=3, slot_limit=3, reservation="admission")


def test_cli_fixture_is_standalone_text_not_a_production_benchmark(capsys):
    model.main(["--fixture", str(ROOT / "scripts/research/fixtures/worker_handoff_head_of_line.json")])
    result = json.loads(capsys.readouterr().out)
    assert "not observed" in result["warning"]
    assert result["fixture"]["policies"][0]["completed_tasks"] == 10


def dedicated_fixture():
    import hashlib
    rows = [
        ("start", "export", 0, 10, 1, 500, 0),
        ("retire", "export", 0, 10, 2, 550, 200),
        ("start", "indexed-frontend", 0, 11, 3, 500, 0),
        ("retire", "indexed-frontend", 0, 11, 4, 550, 250),
        ("start", "indexed-backend", 1, 12, 5, 600, 0),
        ("cancel", "indexed-backend", 1, 12, 6, 800, 400),
        ("calibrate", "indexed-backend", 1, 13, 7, 800, 0),
        ("retire", "indexed-backend", 1, 13, 10, 900, 500),
    ]
    lines = []
    for seq, (event, phase, task, pid, stamp, res, peak) in enumerate(rows):
        inputs = [10, 10, 1, 1, 1, 1]
        lines.append(f"pcc frontend admission event={event} task={task} pid={pid} phase={phase!r} "
                     f"indices=[0] modules=['m'] module_count=1 mapping_offset=0 reservation_bytes={res} "
                     f"available_bytes=1000 peak_bytes={peak} monotonic_s={stamp} input_count=6 "
                     f"inputs={inputs!r} class_sha256={'a'*64} cohort=-1 owner_pid=44 record_seq={seq}\n")
    raw = "".join(lines).encode()
    from scripts.ci_worker_size_prior_gate import admission_metrics
    receipt = {"status":"PASS", "phase":"stage1", "returncode":0,
               "source":{"commit":"b"*40, "source_sha256":"c"*64, "clean_commit":True},
               "admission_evidence":{"owner_pid":44,"size_bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()},
               "metrics":admission_metrics(raw.decode(), 10, dedicated=True)}
    return raw, receipt


def test_observed_timeline_reconciles_attempts_but_does_not_fabricate_replay():
    raw, receipt = dedicated_fixture()
    result = model.observed_timeline(raw, receipt)
    assert result["indexed_span_s"] == 7
    assert result["occupancy_s"] == {0:2, 1:5}
    assert result["cancelled_attempts"] == 1 and result["exclusive_s"] == 3
    assert result["attempts"][-1]["launch_reservation_bytes"] == 800
    assert result["attempts"][-1]["terminal_reservation_bytes"] == 900
    assert result["causal_replay_ready"] is False
    assert "synchronized_worker_rss" in result["missing_telemetry"]


def test_observed_timeline_rejects_unbound_or_truncated_log():
    raw, receipt = dedicated_fixture()
    with pytest.raises(ValueError):
        model.observed_timeline(raw[:-1], receipt)
    receipt["metrics"]["worker_seconds"] += 1
    with pytest.raises(ValueError):
        model.observed_timeline(raw, receipt)
