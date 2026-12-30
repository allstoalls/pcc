"""Large private worker graphs can share a table. Replay inputs stay self-contained."""

import hashlib
import os
import shlex
import subprocess
import sys

import pytest

from pcc.frontends.python import pipeline_frontend_workers as workers
from pcc.frontends.python.symbol_names import module_symbol_suffix, set_program_modules


def _write(path, write, paths, names, index, **options):
    write(str(path), str(path) + ".result", "ir", "", "", paths, names, [index],
          entry_module=names[0], sibling_inits=names[1:], ir_scaffold_mode="on",
          verbose=False, **options)


def test_general_parser_owns_graph_changes_and_noncanonical_records(tmp_path, monkeypatch):
    parsed = []
    original = workers._parse_worker_manifest

    def parse(lines):
        parsed.append(lines[1])
        return original(lines)

    monkeypatch.setattr(workers, "_parse_worker_manifest", parse)
    reader = workers._AdmissionManifests()
    batch = workers.WorkerManifestBatch()
    sources = ["one.py", "two.py"]
    names = ["a.b", "a_b"]
    path = tmp_path / "one"
    try:
        for index in (1, 0):
            _write(path, batch.write, sources, names, index)
            assert reader.read(path)["assigned_indices"] == [index]
        assert len(parsed) == 1
        assert module_symbol_suffix("a.b") != module_symbol_suffix("a_b")
        names[1] = "other"
        sources[0] = "new.py"
        _write(path, batch.write, sources, names, 0)
        assert reader.read(path)["src_paths"][0] == "new.py"
        assert module_symbol_suffix("a.b") == module_symbol_suffix("a_b")
        assert len(parsed) == 2
        original_text = path.read_text()
        for changed in (original_text + "1\n", original_text[:-2], original_text.replace("0\ta.b", "0.a.b"),
                        original_text.replace("one.result", "one.result\vbad")):
            path.write_text(changed)
            with pytest.raises(workers.FrontendWorkerContractError):
                reader.read(path)
            path.write_text(original_text)
            assert reader.read(path)["src_paths"] == sources
    finally:
        set_program_modules([])


def test_batch_preserves_serialization_after_in_place_changes(tmp_path, monkeypatch):
    emitted = []
    original = workers._module_table

    def serialize(*args):
        emitted.append(True)
        return original(*args)

    monkeypatch.setattr(workers, "_module_table", serialize)
    paths = ["one.py", "数据.py"]
    names = ["first", "second"]
    batch = workers.WorkerManifestBatch()
    for index in (1, 0, 1):
        path = tmp_path / str(index)
        _write(path, batch.write, paths, names, index)
        expected = ("pcc.frontends.python.codegen_worker.v4\n" + str(path)
                    + ".result\nir\n\ncodegen\n\nfirst\non\n0\n1\nsecond\n2\n"
                    + "0\tfirst\tone.py\n1\tsecond\t数据.py\n1\n" + str(index) + "\n")
        assert path.read_bytes() == expected.replace("\n", os.linesep).encode()
    assert len(emitted) == 1
    paths[0] = "new.py"
    _write(path, batch.write, paths, names, 1, checkpoint_root=str(tmp_path),
           checkpoint_build_digest="a" * 64, checkpoint_graph_digest="b" * 64,
           checkpoint_skip_indices=[1])
    assert len(emitted) == 2
    reader = workers._AdmissionManifests()
    assert reader.read(path)["checkpoint_skip_indices"] == [1]
    assert reader.read(path)["src_paths"] == paths
    assert reader.manifest is None
    path.write_text(path.read_text() + "0\n")
    with pytest.raises(workers.FrontendWorkerContractError, match="trailing records"):
        reader.read(path)


def test_admission_still_hashes_each_real_input(tmp_path, monkeypatch):
    sources = [tmp_path / "one.py", tmp_path / "two.py"]
    paths = list(map(str, sources))
    commands = []
    manifests = []
    for index, source in enumerate(sources):
        source.write_text("x = " + str(index))
        path = tmp_path / ("task" + str(index))
        _write(path, workers.write_worker_manifest, paths, ["one", "two"], index)
        manifests.append(path)
        commands.append(shlex.join([sys.executable, "--pcc-python-multi-codegen-worker", str(path)]))
    with monkeypatch.context() as runtime:
        runtime.setattr(sys.implementation, "name", "pcc")
        tasks = workers.resource_tasks_for_commands(commands)
    for index, item in enumerate(tasks):
        assert item["diagnostic_indices"] == [index]
        assert item["source_identity"] == "|".join(
            hashlib.sha256(path.read_bytes()).hexdigest() for path in (manifests[index], sources[index]))


def test_large_private_workers_share_a_checked_graph_across_phases(tmp_path):
    """Singleton work must not write one complete source graph per assignment."""
    names = ["pkg.module_" + str(i) for i in range(1024)]
    paths = ["packages/" + "深" * 64 + "/" + name + ".py" for name in names]
    reader = workers._AdmissionManifests()
    entries = []
    try:
        for job in ("export", "summary", "codegen"):
            batch = workers.WorkerManifestBatch()
            for index in (0, 1, 1023):
                path = tmp_path / (job + str(index))
                _write(path, batch.write, paths, names, index, job_kind=job)
                entries.append(path)
                manifest = workers.read_worker_manifest(path)
                assert reader.read(path) == manifest
                assert manifest["src_paths"] == paths
                assert manifest["module_names"] == names
                assert manifest["sibling_inits"] == tuple(names[1:])
                assert manifest["assigned_indices"] == [index]
                assert manifest["job_kind"] == job
        table_bytes = workers._module_table(paths, names, names[1:]).encode()
        assert sum(item.stat().st_size for item in tmp_path.iterdir()) < 2 * len(table_bytes)
        table, = set(tmp_path.iterdir()).difference(entries)
        assert table.read_bytes() == table_bytes
        original = entries[-1]
        paths[-1] = "replacement.py"
        changed = tmp_path / "changed"
        _write(changed, batch.write, paths, names, 1023)
        assert reader.read(changed)["src_paths"][-1] == "replacement.py"
        assert reader.read(original)["src_paths"][-1] != "replacement.py"
        table.write_bytes(table_bytes.replace(b"pkg.module_0", b"pkg.module_X"))
        for read in (workers.read_worker_manifest, reader.read):
            with pytest.raises(workers.FrontendWorkerContractError, match="module table"):
                read(original)
        table.unlink()
        with pytest.raises(workers.FrontendWorkerContractError, match="module table"):
            reader.read(original)
        assert reader.read(changed)["src_paths"] == paths
    finally:
        set_program_modules([])


def test_standalone_and_checkpoint_manifests_are_independent(tmp_path, monkeypatch):
    monkeypatch.setattr(workers, "_SHARED_TABLE_MIN_CHARS", 1)
    batch = workers.WorkerManifestBatch()
    for name, version, options in (
        ("retained", workers.WORKER_MANIFEST_V4, {"standalone": True}),
        ("checkpoint", workers.WORKER_MANIFEST_V5,
         {"checkpoint_root": str(tmp_path), "checkpoint_build_digest": "a" * 64, "checkpoint_graph_digest": "b" * 64}),
    ):
        path = tmp_path / name
        _write(path, batch.write, ["main.py"], ["main"], 0, **options)
        expected = path.read_bytes()
        assert path.read_text().splitlines()[0] == version
        _write(path, workers.write_worker_manifest, ["main.py"], ["main"], 0, **options)
        assert path.read_bytes() == expected
    assert sorted(p.name for p in tmp_path.iterdir()) == ["checkpoint", "retained"]


def test_shared_manifest_keeps_its_graph_local_and_validates_references(tmp_path, monkeypatch):
    monkeypatch.setattr(workers, "_SHARED_TABLE_MIN_CHARS", 1)
    batch = workers.WorkerManifestBatch()
    first = tmp_path / "worker"
    _write(first, batch.write, ["original.py"], ["m"], 0)
    lines = first.read_text().splitlines()
    assert lines[0] == workers.WORKER_MANIFEST_V6
    second = tmp_path / "next" / "worker"
    second.parent.mkdir()
    second.write_bytes(first.read_bytes())
    with pytest.raises(workers.FrontendWorkerContractError, match="missing.*module table"):
        workers.read_worker_manifest(second)
    _write(second, batch.write, ["original.py"], ["m"], 0)
    try:
        assert workers.read_worker_manifest(second)["src_paths"] == ["original.py"]
        for fields in (lines[:9], lines[:9] + ["../" + "a" * 61] + lines[10:], lines + ["extra"]):
            second.write_text("\n".join(fields) + "\n")
            with pytest.raises(workers.FrontendWorkerContractError):
                workers.read_worker_manifest(second)
    finally:
        set_program_modules([])


PROGRAM = """
import sys
from pcc.frontends.python import pipeline_frontend_workers as workers

def main():
    assert sys.implementation.name == "pcc"
    batch = workers.WorkerManifestBatch()
    read = workers._AdmissionManifests().read
    names = ["a", "b", "c"]
    paths = ["a.py", "b.py", "c.py"]
    for i in (0, 1, 2):
        path = sys.argv[1] + str(i)
        if i == 2:
            paths[2] = "other.py"
        batch.write(path, path + ".tsv", "ir", "exports", "ast", paths, names, [i],
                    entry_module="a", sibling_inits=("b", "c"), ir_scaffold_mode="on", verbose=False)
        row = read(path)
        assert row["assigned_indices"] == [i]
        assert row["src_paths"] == paths
        assert row["result_path"] == path + ".tsv"
    paths[0] = "a" * 65536 + ".py"
    for i in (0, 1):
        batch = workers.WorkerManifestBatch()
        path = sys.argv[1] + "large" + str(i)
        batch.write(path, path + ".tsv", "ir", "exports", "ast", paths, names, [i],
                    entry_module="a", sibling_inits=("b", "c"), ir_scaffold_mode="on", verbose=False)
        with open(path, "r", encoding="utf-8") as stream:
            assert stream.readline().strip() == workers.WORKER_MANIFEST_V6
        row = read(path)
        assert row["assigned_indices"] == [i]
        assert row["src_paths"] == paths
    print("manifest-ok")


main()
"""


def test_batch_and_reader_in_native_program(tmp_path, compiler_program_compiler, pcc_runtime_archive):
    source = tmp_path / "batch_manifest.py"
    source.write_text(PROGRAM)
    binary = tmp_path / ("batch_manifest.exe" if os.name == "nt" else "batch_manifest")
    compiler_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary), str(tmp_path / "manifest-")], capture_output=True,
                         text=True, timeout=15, env=dict(os.environ, PATH="", PCC_HOST_PYTHON="/nonexistent"))
    assert (run.returncode, run.stdout, run.stderr) == (0, "manifest-ok\n", "")
