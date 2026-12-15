"""Fixed-input native emit calibration with synthetic receipts."""

import json

import pytest

from scripts import pcc_optimization_calibration as model


def write(path, value):
    path.write_text(json.dumps(value))


@pytest.fixture
def series(tmp_path):
    baseline = tmp_path / "baseline.json"
    directory = tmp_path / "runs"
    rows = [{"module": f"m{i}", "index": i, "pidx_bytes": 7, "pidx_sha256": str(i) * 64,
             "pco_sha256": str(i + 2) * 64, "backend_task_ms": 1000} for i in range(2)]
    write(baseline, {"schema": "pcc.optimization_opportunities.v1", "stages": [{
        "stage": 2, "identity": {
            "image_sha256": "a" * 64, "backend": "self", "python_ir_passes": "default",
            "target": "arm64-apple-darwin", "multi_frontend_action_cache_hits": 0, "multi_files": 2,
        },
        "evidence_sha256": {"worker_compiler": "a" * 64}, "fallback_records": 0,
        "chained_emission": {"modules": rows},
        "worker_window": {"span_ms": 2000, "worker_elapsed_sum_ms": 4000, "anchored_after_profile": True},
    }]})
    for i in range(5):
        order = ["base", "trial"] if i % 2 == 0 else ["trial", "base"]
        order.insert(i % 3, "control")
        for j, arm in enumerate(order):
            output = directory / f"{i * 3 + j:03d}-{arm}"
            output.mkdir(parents=True)
            wall = {"base": 10, "control": 10.1, "trial": 8}[arm]
            write(output / "manifest.json", {
                "schema": "pcc.self-backend-emit-rank.v1", "status": "COMPLETE",
                "compiler_sha256": ("b" if arm == "trial" else "a") * 64,
                "input_format": "indexed-pco", "gc_backend": 0, "jobs": 2, "run": output.name,
                "input_manifest_sha256": "c" * 64, "selected_count": 2, "completed_count": 2,
                "elapsed_s": wall + 1,
                "items": [{"module_name": row["module"], "index": row["index"], "size_bytes": 7,
                           "sha256": row["pidx_sha256"], "artifact_kind": "PCO",
                           "artifact_sha256": row["pco_sha256"], "target": "arm64-apple-darwin",
                           "metrics": {"cpu_s": wall, "wall_s": wall, "instructions": 100,
                                       "max_rss_bytes": 4096}}
                          for row in rows],
            })
    return baseline, directory


def test_calibrates_only_the_measured_share_and_checks_holdout(series):
    result = model.calibrate(*series, [1])
    assert result["pairs"] == 5 and result["holdout_indices"] == [1]
    assert result["combined"]["wall_s"]["pair_wins"] == 5
    assert result["combined"]["wall_s"]["control_noise_pct"] == pytest.approx(1)
    assert result["combined"]["max_rss_bytes"]["base"] == 4096
    assert result["prediction_check"]["wall_s"] == {
        "predicted": 8, "observed": 8, "error_pct": 0, "paired_error_range_pct": [0, 0]}
    assert result["matched_only_saving_ms_at_fixed_occupancy"] == pytest.approx(200)


def test_disagreeing_holdout_suppresses_estimate(series):
    for file in series[1].glob("*-trial/manifest.json"):
        row = json.loads(file.read_text())
        row["items"][1]["metrics"]["wall_s"] = 11
        write(file, row)
    result = model.calibrate(*series, [1])
    assert result["prediction_check"]["wall_s"]["predicted"] == 8
    assert result["holdout"]["wall_s"]["verdict"] == "higher"
    assert result["matched_only_saving_ms_at_fixed_occupancy"] is None


def test_control_jitter_is_not_a_speedup():
    result = model.summarize([10] * 5, [9.5] * 5, [8, 12, 10, 8, 12])
    assert result["control_noise_pct"] == pytest.approx(20)
    assert result["verdict"] == "inconclusive"


def test_query_history_keeps_inconclusive_results_and_deduplicates_copies(series, tmp_path):
    file = tmp_path / "record.json"
    for item in series[1].glob("*-trial/manifest.json"):
        row = json.loads(item.read_text())
        row["elapsed_s"] = 11
        write(item, row)
    write(file, model.calibrate(*series, [1], "Fewer argument records reduce emit time"))
    record, = model.query_history([file, file], module="m0")["experiments"]
    assert record["hypothesis"].startswith("Fewer")
    assert record["inconclusive_or_higher"] == ["batch_elapsed"]
    assert record["matched_only_saving_ms_at_fixed_occupancy"] is None
    assert not model.query_history([file], module="other")["experiments"]
    assert not model.query_history([file], target="other")["experiments"]


@pytest.mark.parametrize("field,value", [
    ("sha256", "e" * 64), ("artifact_sha256", "e" * 64), ("target", "x86_64-unknown-linux"),
    ("index", 1), ("compiler_sha256", "f" * 64), ("jobs", 4), ("status", "ERROR"),
    ("input_format", "llvm-ir"), ("input_manifest_sha256", "d" * 64), ("completed_count", 1),
    ("wall_s", -0.1), ("cpu_s", float("nan")), ("instructions", True),
])
def test_mixed_or_failed_replays_rejected(series, field, value):
    file = next(series[1].glob("*-control/manifest.json"))
    row = json.loads(file.read_text())
    item = row["items"][0]
    owner = row if field in row else item if field in item else item["metrics"]
    owner[field] = value
    write(file, row)
    with pytest.raises(ValueError):
        model.calibrate(*series, [0])


@pytest.mark.parametrize("indices", [[], [0, 1], [2]])
def test_need_disjoint_held_out_inputs(series, indices):
    with pytest.raises(ValueError, match="holdout"):
        model.calibrate(*series, indices)


def test_incomplete_and_non_alternating_pairs_are_rejected(series):
    base = series[1] / "003-trial"
    trial = series[1] / "005-base"
    base.rename(series[1] / "005-trial")
    trial.rename(series[1] / "003-base")
    with pytest.raises(ValueError, match="alternate"):
        model.calibrate(*series, [1])
    (series[1] / "015-base").mkdir()
    with pytest.raises(ValueError, match="five"):
        model.calibrate(*series, [1])
