"""pcc1 runs the frontend stages of a small program without child processes."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.frontends.python import pipeline_frontend_parallel as parallel, pipeline_frontend_workers as workers
from tests.runtime_build_cache import cached_pcc_python_runtime

REPO = Path(__file__).resolve().parents[2]
SWITCH = "PCC_PY_FRONTEND_IN_PROCESS_CODEGEN"


@pytest.fixture
def native(monkeypatch):
    """Answer the interpreter question as pcc1 would."""
    monkeypatch.setattr(sys.implementation, "name", "pcc")
    monkeypatch.delenv(SWITCH, raising=False)
    monkeypatch.delenv(parallel._WORKER_TREE_BUDGET_ENV, raising=False)


def _source(tmp_path, name, size):
    path = tmp_path / name
    path.write_text("#" * size, encoding="utf-8")
    return str(path)


def test_the_total_source_size_decides(tmp_path, native):
    half = workers.SMALL_PROGRAM_SOURCE_BYTES // 2
    first = _source(tmp_path, "first.py", half)
    second = _source(tmp_path, "second.py", half)
    assert parallel._small_native_program([first, second])
    assert not parallel._small_native_program([first, second, _source(tmp_path, "more.py", 1)])
    # The worker reports a missing source; keep that route.
    assert not parallel._small_native_program([str(tmp_path / "missing.py")])


def test_the_host_a_budget_and_the_switch_keep_workers(tmp_path, monkeypatch, native):
    source = [_source(tmp_path, "one.py", 1)]
    for value in ("0", "off", "false"):
        monkeypatch.setenv(SWITCH, value)
        assert not parallel._small_native_program(source)
    monkeypatch.delenv(SWITCH)
    monkeypatch.setenv(parallel._WORKER_TREE_BUDGET_ENV, str(8 << 30))
    assert not parallel._small_native_program(source)
    monkeypatch.delenv(parallel._WORKER_TREE_BUDGET_ENV)
    monkeypatch.setattr(sys.implementation, "name", "cpython")
    assert not parallel._small_native_program(source)


@pytest.mark.parametrize("before", [None, "auto"])
@pytest.mark.parametrize("fails", [False, True])
def test_a_stage_sees_the_worker_environment_and_reports_its_error(
    tmp_path, monkeypatch, before, fails,
):
    monkeypatch.setenv("PCC_DIRECT_INDEXED_NATIVE_OBJECT", "1")
    if before is None:
        monkeypatch.delenv("PCC_PY_FRONTEND_JOBS", raising=False)
    else:
        monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", before)
    result = tmp_path / "result.tsv"
    seen = []

    def run(manifest):
        seen.append((manifest, os.environ["PCC_PY_FRONTEND_JOBS"],
                     os.environ["PCC_DIRECT_INDEXED_NATIVE_OBJECT"]))
        result.write_text("ERR\tLiftError: bad source\n", encoding="utf-8")
        return 1 if fails else 0

    if fails:
        with pytest.raises(RuntimeError, match="export worker failed: LiftError: bad source"):
            parallel._run_manifests_in_process(["m"], [str(result)], run, RuntimeError, "export")
    else:
        parallel._run_manifests_in_process(["m"], [str(result)], run, RuntimeError, "export")
    assert seen == [("m", "1", "1")]
    assert os.environ.get("PCC_PY_FRONTEND_JOBS") == before


DRIVER = """
import json, sys
from pcc.frontends.python import pipeline, pipeline_frontend_parallel as parallel
# A coordinator whose workers would be this missing executable, as pcc1's are
# itself: any child process fails the build.
pipeline._python_frontend_worker_command_prefix = lambda: [sys.argv[3]]
pipeline._can_spawn_python_frontend_worker = lambda: True
parallel._small_native_program = lambda _paths: True
stages = []
run = parallel._run_manifests_in_process
def observe(manifests, results, worker, error, stage, **options):
    stages.append([stage, len(manifests)])
    return run(manifests, results, worker, error, stage, **options)
parallel._run_manifests_in_process = observe
pipeline.compile_python(sys.argv[1], sys.argv[2])
print(json.dumps(stages))
"""


def test_one_module_needs_no_child_and_keeps_its_image(tmp_path):
    source = tmp_path / "square.py"
    source.write_text(
        "def square(x: int) -> int:\n    return x * x\nprint(square(12))\n", encoding="utf-8",
    )
    env = dict(os.environ)
    env["PCC_RUNTIME_ARCHIVE"] = str(cached_pcc_python_runtime() / "libpy_runtime_pcc_py.a")
    env["PYTHONPATH"] = str(REPO)
    env.pop(SWITCH, None)
    program = tmp_path / "program"
    built = subprocess.run(
        [sys.executable, "-m", "pcc", str(source), "-o", str(program)],
        capture_output=True, text=True, timeout=420, env=env,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    # The image's code-signing identifier follows the output name.
    ordinary_image = program.read_bytes()
    program.unlink()
    # What the first build kept would answer for the stages of the second.
    env["PCC_MODULE_OBJECT_CACHE_DIR"] = "0"
    built = subprocess.run(
        [sys.executable, "-c", DRIVER, str(source), str(program), str(tmp_path / "absent")],
        capture_output=True, text=True, timeout=420, env=env,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    assert json.loads(built.stdout.splitlines()[-1]) == [
        ["export", 1], ["summary", 1], ["codegen", 1],
    ]
    assert program.read_bytes() == ordinary_image
    result = subprocess.run([str(program)], capture_output=True, text=True, timeout=30)
    assert result.stdout == "144\n"
