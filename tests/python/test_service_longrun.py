"""The tool that loads the frozen proxy service and reports the metrics of the workload catalogue."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.qualification.cpython_replacement import service_longrun
from scripts.qualification.cpython_replacement.workloads import load_workload_catalog

ROOT = Path(__file__).resolve().parents[2]
(WORKLOAD,) = [item for item in load_workload_catalog()["workloads"] if item["id"] == service_longrun.WORKLOAD]
ENVELOPE = WORKLOAD["performance_envelope"]
GOOD = {
    "throughput": 100.0, "latency_p50": 0.01, "latency_p95": 0.02, "latency_p99": 0.03, "rss_peak_bytes": 100_000_000,
    "rss_growth_bytes_per_hour": 4_000_000, "gc_pause_p95_seconds": 0.2, "error_count": 0,
}


def run(tmp_path, *service):
    report = tmp_path / "report.json"
    done = subprocess.run(
        [
            sys.executable, "-m", "scripts.qualification.cpython_replacement.service_longrun", "--report", str(report),
            "--seconds", "4", "--warmup", "1", "--interval", "0.5", "--", *service,
        ],
        cwd=ROOT, env={**os.environ, "PYTHONPATH": f"{ROOT}{os.pathsep}{ROOT / 'projects' / 'python-proxy'}"},
        capture_output=True, text=True, timeout=120,
    )
    return done, json.loads(report.read_text()) if report.exists() else None


@pytest.mark.skipif(not Path("/proc/self/status").exists(), reason="reads the service's resources from /proc")
def test_it_measures_the_service_under_cpython(tmp_path):
    done, report = run(tmp_path, sys.executable, "-m", "pproxy")
    assert report is not None, done.stderr
    assert set(report["metrics"]) == set(ENVELOPE["metrics"])
    assert report["metrics"]["error_count"] == 0, report["errors"]
    assert report["requests"] > 50 and report["payload_bytes"] > 0
    assert report["exit_status"] == 0 and report["frozen_envelope"] is False
    assert report["metrics"]["gc_pause_p95_seconds"] >= report["metrics"]["latency_p99"]


def test_a_service_that_ends_has_no_report(tmp_path):
    done, report = run(tmp_path, sys.executable, "-c", "raise SystemExit(3)")
    assert done.returncode != 0 and report is None
    assert "the service ended with 3" in done.stderr


def broken(alive=True, status=0, **changes):
    return service_longrun.verdict({**GOOD, **changes}, ENVELOPE["acceptance"], alive, status)


def test_the_limits_are_those_of_the_catalogue():
    assert broken() == []
    assert broken(error_count=1) == ["max_error_count"]
    assert broken(rss_growth_bytes_per_hour=5_100_000) == ["max_rss_growth_fraction_of_peak_per_hour"]
    assert broken(gc_pause_p95_seconds=1.01) == ["max_gc_pause_p95_seconds"]
    assert broken(gc_pause_p95_seconds=None) == ["max_gc_pause_p95_seconds"]
    assert broken(alive=False, status=1) == ["service-stayed-up", "clean-shutdown"]


def test_the_slope_ignores_single_steps():
    line = [(second, 1000 + 3 * second) for second in range(100)]
    assert service_longrun.theil_sen(line) == 3
    assert service_longrun.theil_sen([*line[:50], (50, 10**9), *line[51:]]) == 3
    assert service_longrun.theil_sen([(1, 5)]) == 0
