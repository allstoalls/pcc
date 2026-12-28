"""The compiled library that a release carries: who may use it, and for what."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from pcc.frontends.python import library_objects, module_export_cache
from pcc.frontends.python import module_object_cache as cache
from pcc.frontends.python import pipeline_dependency_closure as closure
from pcc.frontends.python.codegen import library_files
from pcc.frontends.python.pipeline_exports import _write_native_exports_wire
from pcc.frontends.python.pipeline_targets import host_target_triple

TARGET = host_target_triple()
SOURCES = "a" * 64


@pytest.fixture
def installation(tmp_path, monkeypatch):
    # This fixture writes synthetic library objects; it does not run a compiler.
    # The CI worker guard intentionally disables caches for real compilations.
    for name in ("PCC_LIBRARY_OBJECTS", "PCC_MODULE_OBJECT_CACHE_BYTES",
                 "PCC_WORKER_TREE_STATE_PATH"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    monkeypatch.setattr(cache, "_compiler_checksum", lambda _directory: SOURCES)
    return Installation(tmp_path, monkeypatch, "first")


class Installation:
    """A copy of pcc with one library module, and a program that imports it."""

    names = ("app", "leaf")

    def __init__(self, root, monkeypatch, name):
        self.root, self.monkeypatch, self.name = root, monkeypatch, name
        self.library = root / name / "pcc" / "stdlib"
        self.work = root / name / "work"
        self.library.mkdir(parents=True)
        self.work.mkdir()
        (self.library / "leaf.py").write_text("# leaf\n")
        (self.work / "app.py").write_text("# app\n")
        self.sources = [str(self.work / "app.py"), str(self.library / "leaf.py")]
        for index, source in enumerate(self.sources):
            (self.work / f"module_{index}.json").write_text(json.dumps({"files": [source]}))
        self.use()

    def use(self):
        root = str(self.library)
        self.monkeypatch.setattr(
            library_files, "_native_stdlib_root_for_path",
            lambda path: root if str(path).startswith(root) else None)
        self.monkeypatch.setattr(
            library_files, "_pcc_package_dir_candidates", lambda: [str(self.library.parent)])
        self.monkeypatch.setattr(closure, "_pcc_package_dir_candidates", lambda: [str(self.library.parent)])
        self.monkeypatch.setenv(cache.DIRECTORY_ENV, str(self.root / self.name / "kept"))

    def objects(self):
        path = self.work / "exports.json"
        exports = {name: {name + "_f": {"kind": "func", "symbol": name}} for name in self.names}
        _write_native_exports_wire(str(path), exports, {}, (), {"app": ("leaf",), "leaf": ()}, (), {})
        return cache.open_program(
            self.sources, list(self.names), str(path), str(self.work),
            entry_module="app", sibling_inits=("leaf",), ir_scaffold_mode="on", executable="pcc")

    def exports(self):
        return module_export_cache.open_program(
            self.sources, list(self.names), str(self.work), ir_scaffold_mode="on", executable="pcc")

    def compile(self, index=1, contents=b"object", questions=()):
        (self.work / "object.pco").write_bytes(contents)
        lines = [cache._SCHEMA, "module\t\tleaf", *questions]
        Path(cache.inputs_path(str(self.work), index)).write_text("\n".join(lines))
        self.objects().store(index, str(self.work), str(self.work / "object.pco"), False, True, 7)

    def release(self, path=None, compiler=SOURCES, target=TARGET, natives=()):
        """The library file made of what this installation kept."""
        rows = []
        for kept in sorted((self.root / self.name / "kept").glob("??/*/*")):
            data = kept.read_bytes()
            first = data.split(b"\n", 1)[0]
            place = first.split(b"\t")[-1] if kept.suffix == ".pcm" else json.loads(first)[-1]
            if place:
                rows.append((kept.parent.name, kept.name, library_objects.pack(data)))
        path = path or self.library.parent / "runtime" / "library" / (target + ".pcl")
        library_objects.write_library(str(path), target, compiler, natives, rows)
        return path


def second(installation):
    """Another machine's installation, elsewhere, with an empty cache."""
    return Installation(installation.root, installation.monkeypatch, "second")


def test_another_installation_reads_a_library_object(installation):
    installation.compile()
    path = installation.release()
    other = second(installation)
    assert other.objects().read(1) is None
    installation.monkeypatch.setenv("PCC_LIBRARY_OBJECTS", str(path))
    assert other.objects().read(1) == (False, True, 7, b"object")
    installation.monkeypatch.setenv("PCC_LIBRARY_OBJECTS", "off")
    assert other.objects().read(1) is None


def test_the_file_beside_the_runtime_is_found(installation):
    installation.compile()
    data = installation.release().read_bytes()
    other = second(installation)
    place = other.library.parent / "runtime" / "library" / (TARGET + ".pcl")
    place.parent.mkdir(parents=True)
    place.write_bytes(data)
    assert other.objects().read(1) == (False, True, 7, b"object")


def test_host_command_isolation_preserves_the_library_key(installation, monkeypatch):
    paths = {
        "PCC_HOST_PYTHON": "python3", "PCC_COMPAT_PYTHON": "python3",
        "PCC_HOST_PCC": "pcc", "PCC_FORBIDDEN_HOST_LOG": "commands.log",
    }
    for name in paths:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("PCC_SELF_CALLEE_SAVED_REGISTERS", raising=False)
    installation.compile()
    path = installation.release()
    other = second(installation)
    monkeypatch.setenv("PCC_LIBRARY_OBJECTS", str(path))
    for name, filename in paths.items():
        monkeypatch.setenv(name, str(other.work / filename))
    assert other.objects().read(1) == (False, True, 7, b"object")

    monkeypatch.setenv("PCC_SELF_CALLEE_SAVED_REGISTERS", "0")
    assert other.objects().read(1) is None


def test_a_programs_own_modules_stay_out(installation):
    installation.compile()
    installation.compile(index=0, contents=b"entry")
    assert installation.objects().read(0)[3] == b"entry"
    path = installation.release()
    installation.monkeypatch.setenv("PCC_LIBRARY_OBJECTS", str(path))
    assert second(installation).objects().read(0) is None
    assert b"app.py" not in path.read_bytes()


@pytest.mark.parametrize("changed", [{"compiler": "b" * 64}, {"target": "x86_64-unknown-none"}])
def test_another_compiler_or_target_is_refused(installation, changed):
    installation.compile()
    path = installation.release(installation.root / "library.pcl", **changed)
    installation.monkeypatch.setenv("PCC_LIBRARY_OBJECTS", str(path))
    assert second(installation).objects().read(1) is None


def test_the_compiled_compiler_of_the_release_may_use_it(installation):
    installation.compile()
    path = installation.release(natives=("c" * 64, "d" * 64))
    installation.monkeypatch.setenv("PCC_LIBRARY_OBJECTS", str(path))
    assert library_objects.open_library(TARGET, "", "d" * 64).compiler == SOURCES
    assert library_objects.open_library(TARGET, "", "e" * 64) is None
    assert library_objects.open_library(TARGET, "", "") is None


@pytest.mark.parametrize("damage", ["index", "object", "short", "empty"])
def test_a_damaged_file_only_costs_a_compile(installation, damage):
    installation.compile()
    path = installation.release()
    data = bytearray(path.read_bytes())
    end = data.index(b"\n")
    if damage == "index":
        data[end + 5] ^= 0xFF
    elif damage == "object":
        data[-3] ^= 0xFF
    else:
        data = data[:end + 9] if damage == "short" else data[:0]
    path.write_bytes(data)
    installation.monkeypatch.setenv("PCC_LIBRARY_OBJECTS", str(path))
    assert second(installation).objects().read(1) is None


def test_a_changed_library_source_compiles_again(installation):
    installation.compile()
    path = installation.release()
    other = second(installation)
    installation.monkeypatch.setenv("PCC_LIBRARY_OBJECTS", str(path))
    (other.library / "leaf.py").write_text("# edited\n")
    assert other.objects().read(1) is None


def test_a_quoted_library_source_is_looked_up_in_the_installation(installation):
    source = installation.sources[1]
    installation.compile(questions=("file\t\t" + source,))
    path = installation.release()
    other = second(installation)
    installation.monkeypatch.setenv("PCC_LIBRARY_OBJECTS", str(path))
    assert other.objects().read(1)[3] == b"object"


def test_exports_and_trees_name_the_installation_that_reads_them(installation):
    def write(place):
        tree = json.dumps({"files": [place.sources[1]]})
        for name, text in (("exports.json", tree), ("edges.json", "{}"), ("module_1.json", tree)):
            (place.work / name).write_text(text)

    write(installation)
    files = [str(installation.work / name) for name in ("exports.json", "edges.json")]
    installation.exports().store(1, *files)
    [kept] = (installation.root / "first" / "kept").rglob("*.pcx")
    assert b"first" not in kept.read_bytes() and kept.read_bytes().count(b"<pcc>/leaf.py") == 3
    path = installation.release()
    other = second(installation)
    installation.monkeypatch.setenv("PCC_LIBRARY_OBJECTS", str(path))
    files = [other.work / name for name in ("exports.json", "edges.json")]
    (other.work / "module_1.json").unlink()
    assert other.exports().restore(1, *map(str, files))
    for restored in (files[0], other.work / "module_1.json"):
        assert json.loads(restored.read_text()) == {"files": [other.sources[1]]}
