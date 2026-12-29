"""One process exports several modules, and each result stays its own.

A kept export needs one result for each module. Starting one process for each
result cost the native compiler more than the export of a small module, so a
process runs the workers of several modules, one after another.
"""

from __future__ import annotations

import inspect
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.frontends.python import pipeline_frontend_parallel as parallel
from pcc.frontends.python import pipeline_frontend_workers as workers

WORKER = "--pcc-python-multi-codegen-worker"
SOURCES = {
    "pkg.a": "from pkg.b import value\n\n\ndef caller():\n    return value()\n",
    "pkg.b": "class Base:\n    pass\n\n\ndef value():\n    return 9\n",
    "pkg.c": "from pkg.b import Base\n\n\nclass Child(Base):\n    size: int = 3\n",
}


def _manifests(root, sources):
    root.mkdir()
    paths = []
    for name, text in sources.items():
        path = root / (name.replace(".", "_") + ".py")
        path.write_text(text, encoding="utf-8")
        paths.append(str(path))
    for name in ("ast", "exports"):
        (root / name).mkdir()
    manifests = []
    for index, name in enumerate(sources):
        manifest = root / f"export_{index}.manifest"
        workers.write_worker_manifest(
            str(manifest), str(root / f"export_{index}.tsv"), str(root / "exports"), "", str(root / "ast"),
            paths, list(sources), [index], entry_module="pkg.a", sibling_inits=(),
            ir_scaffold_mode="on", verbose=False, job_kind="export",
        )
        manifests.append(str(manifest))
    return manifests


def _run(manifests):
    return subprocess.run(
        [sys.executable, "-m", "pcc", WORKER, *manifests], capture_output=True, text=True, timeout=120,
        cwd=Path(__file__).resolve().parents[2], env=dict(os.environ, PCC_PY_FRONTEND_JOBS="1"),
    )


def _written(root):
    quoted = json.dumps(str(root))[1:-1].encode()  # JSON doubles a backslash
    return {
        str(path.relative_to(root)): path.read_bytes().replace(quoted, b"ROOT").replace(str(root).encode(), b"ROOT")
        for path in sorted(root.rglob("*")) if path.is_file()
    }


def test_a_batch_writes_what_single_workers_write(tmp_path):
    single, batch = tmp_path / "single", tmp_path / "batch"
    for manifest in _manifests(single, SOURCES):
        run = _run([manifest])
        assert run.returncode == 0, run.stderr
    run = _run(_manifests(batch, SOURCES))
    assert run.returncode == 0, run.stderr
    assert _written(batch) == _written(single)


def test_a_batch_ends_at_the_first_failure(tmp_path):
    root = tmp_path / "failure"
    run = _run(_manifests(root, dict(SOURCES, **{"pkg.b": "def value(:\n    return 9\n"})))
    assert run.returncode != 0
    assert (root / "export_0.tsv").read_text().startswith("EXPORT\t")
    assert (root / "export_1.tsv").read_text().startswith("ERR\t")
    assert not (root / "export_2.tsv").exists()


def test_batches_keep_the_bounds_of_one_worker(tmp_path):
    paths = []
    for index, size in enumerate([10] * 20 + [parallel._NATIVE_EXPORT_BATCH_BYTES + 1, 10, 40000, 40000]):
        path = tmp_path / f"m{index}.py"
        path.write_bytes(b"#" * size)
        paths.append(str(path))
    modules = list(range(len(paths)))
    batches = parallel._worker_batches(modules, modules, paths)
    assert sorted(worker for batch in batches for worker in batch) == modules
    assert max(len(batch) for batch in batches) == workers.SOURCE_WORKER_MODULES_PER_CHUNK
    assert [20] in batches  # as large as a whole batch
    for batch in batches:
        assert len(batch) == 1 or sum(
            os.path.getsize(paths[worker]) for worker in batch) <= parallel._NATIVE_EXPORT_BATCH_BYTES
    # Workers of a second round are not the first ones of the table.
    assert parallel._worker_batches([5, 7], {5: 1, 7: 2}, paths) == [[5, 7]]


class _NothingKept:
    def restore(self, *_arguments):
        return False


@pytest.mark.parametrize("budget,commands", [("", 1), (str(512 * 1024**2), 3)], ids=["free", "guarded"])
@pytest.mark.parametrize("failing", [0, 2])
def test_a_failed_batch_reports_the_module_that_failed(tmp_path, monkeypatch, budget, commands, failing):
    monkeypatch.setenv(workers.WORKER_TREE_BUDGET_ENV, budget)
    paths = []
    for name in ("first", "second", "third"):
        path = tmp_path / (name + ".py")
        path.write_text("value = 1\n", encoding="utf-8")
        paths.append(str(path))
    results = []
    started = []

    def write_manifest(path, result, *_args, **_kwargs):
        results.append(result)
        Path(path).write_text("fixture manifest", encoding="utf-8")

    def run_commands(selected, **_kwargs):
        started.extend(selected)
        for result in results[:failing]:
            Path(result).write_text("EXPORT\tfixture\tfixture\n", encoding="utf-8")
        Path(results[failing]).write_text("ERR\tValueError: module " + str(failing) + "\n", encoding="utf-8")
        failed = [command for command in selected if f"export_{failing}.manifest" in command]
        raise subprocess.CalledProcessError(7, failed[0])

    required = {
        name: None for name, parameter in inspect.signature(parallel.build_shared_exports).parameters.items()
        if parameter.kind is parameter.KEYWORD_ONLY and parameter.default is parameter.empty
    }
    required.update(
        entry_module="first", sibling_inits=(), ir_scaffold_mode="on", verbose=False,
        max_parallel=2, oversized_chunk_count=0, safe_parallel=2,
        write_manifest=write_manifest, shell_quote_arg=str, worker_arg=WORKER,
        worker_env_prefix=lambda: "PCC_PY_FRONTEND_JOBS=1",
        join_strings=lambda values, separator: separator.join(values),
        run_worker_commands=run_commands, pipeline_error=RuntimeError, profile_counter=lambda *_arguments: None,
        kept_exports=_NothingKept(),
    )
    with pytest.raises(RuntimeError) as caught:
        parallel.build_shared_exports(
            str(tmp_path), paths, ["first", "second", "third"], [[0, 1, 2]], ["pcc1"], **required)
    assert str(caught.value) == "parallel frontend export worker failed: ValueError: module " + str(failing)
    assert len(started) == commands
