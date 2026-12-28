"""Worker graph reuse is local to a batch and preserves the v4/v5 wire."""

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
