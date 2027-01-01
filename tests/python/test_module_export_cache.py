"""Export and summary results kept between compiles: what reuses them."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from pcc.frontends.python import module_export_cache as cache, module_object_cache

NAMES = ("app", "pkg", "pkg.leaf", "other")
PARTS = (b'{"exports": 1}', b'{"edges": []}', b'["Module", "pkg.leaf", ["Import", "json"]]')


@pytest.fixture
def program(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("PCC_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    monkeypatch.setenv(module_object_cache.DIRECTORY_ENV, str(tmp_path / "kept"))
    monkeypatch.setattr(Program, "compiler", "one compiler")
    monkeypatch.setattr(module_object_cache, "_compiler_identity", lambda _path, _directory: Program.compiler)
    return Program(tmp_path)


class Program:
    compiler = "one compiler"

    def __init__(self, root):
        self.root = root
        self.sources = {name: str(root / (name + ".py")) for name in NAMES}
        for name in NAMES:
            (root / (name + ".py")).write_text("# " + name + "\n")
        (root / "ast").mkdir()

    def open(self, names):
        for name in names:
            self.sources.setdefault(name, str(self.root / (name + ".py")))
        return cache.open_program(
            [self.sources[name] for name in names], list(names), str(self.root / "ast"),
            ir_scaffold_mode="on", executable="pcc")

    def paths(self, index):
        return [self.root / "exports.json", self.root / "edges.json", self.root / "ast" / f"module_{index}.json"]

    def store(self, names=NAMES, module="pkg.leaf", parts=PARTS):
        index = names.index(module)
        for path, part in zip(self.paths(index), parts):
            path.write_bytes(part)
        self.open(names).store(index, *map(str, self.paths(index)[:2]))

    def restored(self, names=NAMES, module="pkg.leaf"):
        """The files that restoring the module writes, or None."""
        index = names.index(module)
        for path in self.paths(index):
            path.unlink(missing_ok=True)
        if not self.open(names).restore(index, *map(str, self.paths(index)[:2])):
            assert not any(path.exists() for path in self.paths(index))
            return None
        return tuple(path.read_bytes() for path in self.paths(index))


def test_an_unchanged_module_gets_its_files_back(program):
    assert program.restored() is None
    program.store()
    assert program.restored() == PARTS
    assert program.restored(module="other") is None


@pytest.mark.parametrize("change", ["source", "path", "name", "compiler", "setting", "annotations", "enum"])
def test_whatever_its_worker_reads_makes_it_parse_again(program, monkeypatch, change):
    program.store()
    names = NAMES
    module = "pkg.leaf"
    if change == "source":
        Path(program.sources[module]).write_text("# edited\n")
    elif change == "path":
        moved = program.root / "moved.py"
        moved.write_text(Path(program.sources[module]).read_text())
        program.sources[module] = str(moved)
    elif change == "name":
        names = ("app", "pkg", "pkg.twig", "other")
        program.sources["pkg.twig"] = program.sources[module]
        module = "pkg.twig"
    elif change == "compiler":
        monkeypatch.setattr(Program, "compiler", "another compiler")
    elif change == "annotations":
        # Another module reads them, so the functions of this one keep theirs.
        monkeypatch.setenv("PCC_PROGRAM_READS_ANNOTATIONS", "1")
    elif change == "enum":
        # The module ``enum`` is there for another one, so the enums of this one are its classes.
        monkeypatch.setenv("PCC_PROGRAM_HAS_ENUM", "1")
    else:
        monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "none")
    assert program.restored(names, module) is None


def test_the_rest_of_the_program_may_change(program):
    program.store()
    Path(program.sources["app"]).write_text("# edited\n")
    assert program.restored() == PARTS
    # Its position in the program is not part of what it means.
    assert program.restored(("other", "pkg.leaf", "app", "pkg")) == PARTS
    # Its tree names neither module, so it cannot have asked for them.
    assert program.restored(("app", "pkg", "pkg.leaf", "textwrap")) == PARTS


@pytest.mark.parametrize("names", [
    ("app", "pkg", "pkg.leaf", "other", "json"),
    ("app", "pkg", "pkg.leaf", "other", "vendored.json"),
    ("app", "pkg.leaf", "other"),
    ("app", "pkg", "pkg.leaf", "other", "caf\u00e9"),
])
def test_a_name_in_its_tree_that_becomes_or_stops_being_a_module_parses_again(program, names):
    program.store()
    assert program.restored(names) is None
    other = (PARTS[0], b'{"edges": [1]}', PARTS[2])
    program.store(names, parts=other)
    assert program.restored(names) == other and program.restored() == PARTS


def star_parts(*names):
    return (PARTS[0], json.dumps({"global_writes": {"star_sources": names}}).encode(), PARTS[2])


def test_a_star_import_reads_the_sources_it_names(program):
    parts = star_parts("other", "absent")
    program.store(parts=parts)
    Path(program.sources["app"]).write_text("# edited\n")
    assert program.restored() == parts
    # A module that takes the name was not read before.
    assert program.restored((*NAMES, "absent")) is None
    Path(program.sources["other"]).write_text("# edited\n")
    assert program.restored() is None


def test_edges_that_cannot_be_read_are_not_kept(program):
    program.store(parts=(PARTS[0], b"not JSON", PARTS[2]))
    assert program.restored() is None


def test_a_module_whose_definitions_others_assign_has_its_own_results(program):
    program.store()
    index = NAMES.index("pkg.leaf")
    exports, edges, tree = program.paths(index)
    summary = program.root / "summary.wire"
    summary.write_bytes(b"a summary")
    program.open(NAMES).store_summary(index, "one" * 20, str(summary))

    kept = program.open(NAMES)
    kept.replace_definitions(index, ["f", "Base"])
    assert not kept.restore(index, str(exports), str(edges))
    assert not kept.restore_summary(index, "one" * 20, str(summary))
    for path, part in zip((exports, edges, tree), (b"{}", b"{}", b"[]")):
        path.write_bytes(part)
    kept.store(index, str(exports), str(edges))

    again = program.open(NAMES)
    assert again.restore(index, str(exports), str(edges)) and tree.read_bytes() == PARTS[2]
    again.replace_definitions(index, ["Base", "f"])
    assert again.restore(index, str(exports), str(edges)) and tree.read_bytes() == b"[]"
    again.replace_definitions(index, ["f"])
    assert not again.restore(index, str(exports), str(edges))


def test_a_summary_follows_the_star_imports_of_its_tree(program):
    summary = program.root / "summary.wire"
    index = NAMES.index("pkg.leaf")
    exports, edges, _tree = map(str, program.paths(index))
    program.store(parts=star_parts("other"))
    summary.write_bytes(b"a summary")
    kept = program.open(NAMES)
    assert kept.restore(index, exports, edges)
    kept.store_summary(index, "one" * 20, str(summary))
    kept = program.open(NAMES)
    assert kept.restore(index, exports, edges) and kept.restore_summary(index, "one" * 20, str(summary))
    Path(program.sources["other"]).write_text("# edited\n")
    program.store(parts=star_parts("other"))
    kept = program.open(NAMES)
    assert kept.restore(index, exports, edges) and not kept.restore_summary(index, "one" * 20, str(summary))


def test_a_program_of_one_module_has_its_own_results(program):
    program.store(("pkg.leaf",))
    assert program.restored() is None and program.restored(("pkg.leaf",)) == PARTS


def test_large_programs_do_not_compare_their_names(program, monkeypatch):
    monkeypatch.setattr(cache, "_COMPARED_NAMES", 3)
    program.store()
    assert program.restored() == PARTS
    assert program.restored(("app", "pkg", "pkg.leaf", "textwrap")) is None
    # Nor does a small one take what a large one kept without its names.
    assert program.restored(("app", "pkg", "pkg.leaf")) is None


def test_a_summary_belongs_to_the_exports_it_was_made_from(program):
    summary = program.root / "summary.wire"
    summary.write_bytes(b"a summary")
    program.open(NAMES).store_summary(2, "one" * 20, str(summary))
    summary.unlink()
    for digest, index in (("two" * 20, 2), ("one" * 20, 1)):
        assert not program.open(NAMES).restore_summary(index, digest, str(summary)) and not summary.exists()
    assert program.open(NAMES).restore_summary(2, "one" * 20, str(summary))
    assert summary.read_bytes() == b"a summary"
    Path(program.sources["pkg.leaf"]).write_text("# edited\n")
    assert not program.open(NAMES).restore_summary(2, "one" * 20, str(summary))


@pytest.mark.parametrize("damage", [
    lambda data: data[:-1], lambda data: data[:-1] + b"!", lambda data: b"", lambda data: b"\n",
    lambda data: b"[]\n" + data, lambda data: b"\xff\n", lambda data: data.replace(b".v2", b".v0", 1),
])
def test_a_damaged_file_is_removed(program, damage):
    program.store()
    [path] = (program.root / "kept").rglob("*.pcx")
    path.write_bytes(damage(path.read_bytes()))
    assert program.restored() is None and not path.exists()
    program.store()
    assert program.restored() == PARTS


def test_a_cache_that_cannot_be_used_only_costs_a_compile(program, monkeypatch):
    blocked = program.root / "blocked"
    blocked.write_text("a file")
    monkeypatch.setenv(module_object_cache.DIRECTORY_ENV, str(blocked / "kept"))
    program.store()
    program.open(NAMES).limit_size()
    assert program.restored() is None and blocked.read_text() == "a file"
    monkeypatch.setenv(module_object_cache.DIRECTORY_ENV, "off")
    assert program.open(NAMES) is None


def test_at_most_eight_programs_keep_their_results(program):
    for number in range(12):
        program.store((*NAMES, "json", "m" + str(number)))
    assert len(list((program.root / "kept").rglob("*.pcx"))) == 8
    assert program.restored((*NAMES, "json", "m11")) == PARTS
