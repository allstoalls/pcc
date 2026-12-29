"""Frozen scheduling checks for docs/design/pcc-self-optimization.md."""
import copy
import json

import pytest

from scripts import pcc_optimization_schedule as planner


def costs(run, times=(1, 1, 3, 9)):
    count = len(times)
    rows = [dict(index=i, module=f"m{i}", frontend_task=i, backend_task=i + count,
                 frontend_task_ms=1, backend_task_ms=t, pidx_bytes=10, fallback_records=0,
                 pidx_sha256=f"{i:064x}", pco_sha256=f"{i + count:064x}")
            for i, t in enumerate(times)]
    identity = dict(backend="self", target="arm64-apple-darwin", python_ir_passes="off",
                    runtime_sha256="a" * 64, image_sha256="b" * 64, source=run * 40,
                    multi_files=count, multi_frontend_jobs=2, multi_frontend_action_cache_hits=0)
    first = dict(stage=1, identity=identity, fallback_records=None,
                 host_handoffs=dict(modules=copy.deepcopy(rows)))
    second = dict(stage=2, identity=identity, fallback_records=0,
                  evidence_sha256=dict(worker_compiler="b" * 64, compiled_image="b" * 64,
                                       chained_admission=run * 64),
                  worker_window=dict(attempts=dict(retire=2 * count)),
                  chained_emission=dict(modules=list(reversed(rows))))
    return dict(schema="pcc.optimization_opportunities.v1", stages=[first, second],
                comparison=dict(images_match=True, missing_identity=[],
                                matching_artifacts={"pidx_sha256": count, "pco_sha256": count}))


def test_train_then_validate_once_without_tuning_to_holdout():
    training = costs("a")
    good = planner.optimize(training, costs("b", (1, 1, 3, 10)), rounds=4)
    bad = planner.optimize(training, costs("c", (9, 1, 3, 1)), rounds=4)
    search = good["search"]
    assert search["trials"] == bad["search"]["trials"]
    assert search["history"] == bad["search"]["history"]
    assert search["trials"][0]["cost"] == 12
    assert search["trials"][search["selected"]]["cost"] == good["training_lower_bound_ms"] == 10
    assert good["model_priority"] == ["m3"]
    assert good["holdout"]["reference_ms"] == 13
    assert good["holdout"]["candidate_ms"] == good["holdout"]["lower_bound_ms"] == 11
    assert bad["model_priority"] == []
    assert bad["holdout"]["candidate_ms"] >= bad["holdout"]["reference_ms"]
    assert training == costs("a")


def test_scheduler_checks_reference_work_and_every_dependency():
    _, rows = planner.workload(costs("a"))
    trace = planner.schedule(rows, 2, [])
    assert planner.verify(rows, 2, trace) == 40
    assert planner.lower_bound(rows, 1) == 18
    assert planner.evaluate(rows, 1, ["m0"]).cost == 18
    with pytest.raises(ValueError, match="repeated"):
        planner.verify(rows, 2, trace[:-1] + [trace[0]])
    with pytest.raises(ValueError, match="width"):
        planner.verify(rows, 1, trace)
    with pytest.raises(ValueError, match="dependency"):
        planner.verify(rows, 2, [(4, 0, 1) if row[0] == 4 else row for row in trace])
    with pytest.raises(ValueError, match="duration"):
        planner.verify(rows, 2, [*trace[:-1], (7, 3, 4)])


@pytest.mark.parametrize("width,priority", [(0, []), (True, []), (2, ["unknown"]), (2, ["m1", "m1"])])
def test_invalid_worker_limit_and_priority_are_rejected(width, priority):
    _, rows = planner.workload(costs("a"))
    with pytest.raises(ValueError, match="width|priority"):
        planner.schedule(rows, width, priority)


@pytest.mark.parametrize("case", ["missing", "repeat", "cancel", "zero", "hash", "fallback",
                                  "peer", "wrong_target", "same_run", "missing_trace"])
def test_fail_closed_on_incomplete_or_incompatible_receipts(case):
    holdout = costs("b")
    first, second = holdout["stages"]
    row = second["chained_emission"]["modules"][0]
    if case == "missing":
        first["host_handoffs"]["modules"].pop()
    elif case == "repeat":
        row["frontend_task"] = 0
    elif case == "cancel":
        second["worker_window"]["attempts"]["cancel"] = 1
    elif case == "zero":
        row["backend_task_ms"] = 0
    elif case == "hash":
        row["pidx_sha256"] = "d" * 64
    elif case == "fallback":
        row["fallback_records"] = 1
    elif case == "peer":
        row["backend_task"] = 4
    elif case == "wrong_target":
        second["identity"]["target"] = "different"
    elif case == "same_run":
        second["evidence_sha256"]["chained_admission"] = "a" * 64
    else:
        second["evidence_sha256"]["chained_admission"] = ""
    with pytest.raises(ValueError):
        planner.optimize(costs("a"), holdout, rounds=2)


def test_cli_replays_from_both_inputs_and_cannot_publish_tampered_evidence(tmp_path):
    train, holdout = tmp_path / "a", tmp_path / "b"
    train.write_text(json.dumps(costs("a")))
    holdout.write_text(json.dumps(costs("b")))
    original, checked, failed = tmp_path / "first", tmp_path / "second", tmp_path / "bad"
    args = [str(train), "--holdout", str(holdout), "--rounds", "3"]
    planner.main([*args, "--output", str(original)])
    replay = [*args, "--replay", str(original)]
    planner.main([*replay, "--output", str(checked)])
    assert original.read_bytes() == checked.read_bytes()
    edited = json.loads(checked.read_text())
    edited["holdout"]["candidate_ms"] = 0
    original.write_text(json.dumps(edited))
    with pytest.raises(SystemExit):
        planner.main([*replay, "--output", str(failed)])
    assert not failed.exists()
    holdout.write_text(json.dumps(costs("c")))
    with pytest.raises(SystemExit):
        planner.main([*args, "--replay", str(checked), "--output", str(failed)])
    assert not failed.exists()
