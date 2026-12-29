"""Objects found again by what the backend made them from
(pcc/frontends/python/kernel_objects.py): what finds one, and what must not."""
from __future__ import annotations

import dataclasses
import hashlib
import os
from pathlib import Path
import textwrap

import pytest

from pcc.backend import self_backend_ir as ir
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.driver import bootstrap_cache_identity
from pcc.frontends.python import direct_object_cache, kernel_objects, module_object_cache, pipeline_targets

TARGET = "arm64-apple-darwin"
TEXT = """
    target triple = "arm64-apple-darwin"
    @"count" = global i64 4
    declare i64 @"outside"(i64)
    define i64 @"entry"(i64 %"x") {
    entry:
      %"y" = call i64 @"outside"(i64 %"x")
      %"z" = add i64 %"y", 1
      ret i64 %"z"
    }
"""


def parsed(old="", new=""):
    assert old in TEXT
    return parse_self_backend_module(textwrap.dedent(TEXT.replace(old, new) if old else TEXT))


class Kept:
    """One module's worker and coordinator, compile after compile."""

    def __init__(self, root):
        self.directory = root / "kept"
        self.root = root
        self.compiles = 0

    def compile(self, module=None, contents=b"object", target=TARGET):
        """What the worker found; then the coordinator keeps the module's
        object under a name that the compiler is part of."""
        self.compiles += 1
        work = self.root / f"work{self.compiles}"
        work.mkdir()
        kernel_objects.offer(str(work), str(self.directory))
        found = kernel_objects.find(parsed() if module is None else module, target, str(work), 3)
        self.path = self.directory / "ab" / f"compiler{self.compiles}" / "one.pcm"
        self.path.parent.mkdir(parents=True)
        contents = contents if found is None else found
        self.path.write_bytes(b"header\nmodule\tx\ty\n\n" + contents)
        hit = kernel_objects.refer(
            str(self.directory), str(work), 3, str(self.path), hashlib.sha256(contents).hexdigest())
        assert hit is (found is not None)
        assert not list(work.glob("*.pidx")), "the encoded kernel stays behind"
        return found


@pytest.fixture
def kept(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("PCC_"):
            monkeypatch.delenv(name)
    monkeypatch.setattr(pipeline_targets, "host_target_triple", lambda: TARGET)
    monkeypatch.setattr(
        bootstrap_cache_identity, "current_darwin_arm64_emitter_sha256", lambda _root, _directory: "one emitter")
    (tmp_path / "kept").mkdir()
    return Kept(tmp_path)


def test_a_new_compiler_finds_the_object_of_the_same_kernel(kept):
    first = b"\n\nobject\0\xff\n\n"
    assert kept.compile(contents=first) is None
    assert kept.compile() == first
    # The object of the second compile is the one that counts from now on.
    (kept.directory / "ab" / "compiler1" / "one.pcm").unlink()
    assert kept.compile() == first
    assert len(list(kept.directory.rglob("*.pcr"))) == 1


@pytest.mark.parametrize("old,new", [
    ("%\"y\", 1", "%\"y\", 2"), ("i64 4", "i64 5"), ("global i64", "internal global i64"),
    ("declare i64", "declare dso_local i64"), ("define i64", "define internal i64"),
    ('@"outside"', '@"elsewhere"'),
])
def test_another_kernel_is_emitted(kept, old, new):
    kept.compile()
    if "dso_local" in new:
        # Data that is known to be local is addressed directly.
        old, new = "@\"count\" = global i64 4", "@\"count\" = external dso_local global i64"
        kept.compile(parsed(old, "@\"count\" = external global i64"))
    assert kept.compile(parsed(old, new)) is None
    assert kept.compile(parsed(old, new)) == b"object"


def test_another_emitter_target_or_setting_emits(kept, monkeypatch):
    kept.compile()
    assert kept.compile(target="arm64-apple-macosx") is None
    monkeypatch.setenv("PCC_SOME_NEW_SETTING", "1")
    assert kept.compile() is None
    monkeypatch.delenv("PCC_SOME_NEW_SETTING")
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "3")
    assert kept.compile() == b"object"
    monkeypatch.setattr(
        bootstrap_cache_identity, "current_darwin_arm64_emitter_sha256", lambda _root, _directory: "another")
    assert kept.compile() is None


@pytest.mark.parametrize("damage", [
    lambda path: path.unlink(),
    lambda path: path.write_bytes(path.read_bytes()[:-1]),
    lambda path: path.write_bytes(b""),
    lambda path: path.write_bytes(b"header\n\nanother object"),
])
def test_an_object_that_is_gone_or_changed_is_emitted_again(kept, damage):
    kept.compile()
    damage(kept.path)
    assert kept.compile() is None
    assert kept.compile() == b"object"


@pytest.mark.parametrize("text", ["", "x", "pcc.kernel-object.v0\tab/compiler1/one.pcm\tdigest"])
def test_a_damaged_reference_is_written_again(kept, text):
    kept.compile()
    next(kept.directory.rglob("*.pcr")).write_text(text)
    assert kept.compile() is None
    assert kept.compile() == b"object"


def test_without_an_offer_nothing_is_looked_for_or_left(kept, tmp_path, monkeypatch):
    kept.compile()
    monkeypatch.setattr(pipeline_targets, "host_target_triple", lambda: "x86_64-unknown-linux-gnu")
    assert kept.compile() is None
    assert [path.name for path in (tmp_path / "work2").iterdir()] == []


def test_a_module_that_the_codec_refuses_is_emitted(kept, monkeypatch):
    from pcc.backend import self_backend_indexed_codec as codec

    kept.compile()
    monkeypatch.setattr(codec, "_MAX_HEADER_BYTES", 10)
    assert kept.compile() is None


def test_references_leave_the_directory_like_objects(kept):
    aged = set()
    for value in range(3):
        kept.compile(parsed("i64 4", f"i64 {value}"), contents=bytes(1000))
        # Files of one clock tick have equal times: set the order here.
        for path in sorted(set(kept.directory.rglob("*.pc?")) - aged):
            os.utime(path, (1000 + len(aged), 1000 + len(aged)))
            aged.add(path)
    module_object_cache.sweep(str(kept.directory), 1500)
    assert len(list(kept.directory.rglob("*.pcm"))) == 1
    assert len(list(kept.directory.rglob("*.pcr"))) == 1
    assert kept.compile(parsed("i64 4", "i64 2")) == bytes(1000)


def test_the_key_has_every_field_that_describes_a_module():
    """A new field has to go into the codec or into kernel_digest."""
    fields = {kind: {field.name for field in dataclasses.fields(kind)} for kind in (
        ir.ParsedModule, ir.GlobalDef, ir.ArgInfo)}
    assert fields == {
        ir.ParsedModule: {"triple", "globals_", "functions", "type_context", "local_external_symbols"},
        ir.GlobalDef: {"name", "type", "initializer", "is_constant", "is_internal", "tls_model", "alignment",
                       "ir_prefix", "trailing_attributes", "type_context"},
        ir.ArgInfo: {"name", "type"},
    }


def test_the_bootstrap_cache_uses_the_same_digest(kept, tmp_path, monkeypatch):
    monkeypatch.setenv("PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY", "emitter")
    monkeypatch.setenv("PCC_SELF_BACKEND_OBJECT_CACHE_DIR", str(tmp_path))
    path = Path(direct_object_cache.cache_path(parsed(), TARGET, str(tmp_path), 0))
    assert path.stem == direct_object_cache.kernel_digest("emitter", parsed(), TARGET, str(tmp_path), 0)


FILES = {
    "helper.py": """
        class Box:
            def __init__(self, value):
                self.value = value

            def doubled(self):
                return self.value * 2
    """,
    "app.py": """
        import helper

        print(sum(helper.Box(value).doubled() for value in range(5)))
    """,
}


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))  # only arm64 macOS keeps kernels
def test_an_edit_of_the_compiler_reruns_only_the_frontend(tmp_path, monkeypatch, pcc_runtime_archive):
    """The program after an edit is the one a compile without the cache makes."""
    import subprocess

    from pcc.frontends.python.pipeline import compile_python

    for name in list(os.environ):
        if name.startswith("PCC_") and name != "PCC_NO_AUTO_PCC1":
            monkeypatch.delenv(name)
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "2")
    for name, source in FILES.items():
        (tmp_path / name).write_text(textwrap.dedent(source).lstrip())
    real = module_object_cache._compiler_identity

    def build(setting, edit=""):
        monkeypatch.setenv(module_object_cache.DIRECTORY_ENV, setting)
        monkeypatch.setattr(module_object_cache, "_compiler_identity", lambda *where: real(*where) + edit)
        profile = {}
        out = tmp_path / "app"
        compile_python(str(tmp_path / "app.py"), str(out), backend="self", recursive_stdlib=True,
                       runtime_archive=str(pcc_runtime_archive), profile=profile)
        ran = subprocess.run([out], capture_output=True, text=True, timeout=30)
        assert ran.stdout == "20\n", ran.stderr
        counters = profile["counters"]
        return hashlib.sha256(out.read_bytes()).hexdigest(), tuple(
            counters.get("multi_frontend_kept_" + name + "_hits") for name in ("object", "kernel"))

    objects = str(tmp_path / "objects")
    first = build(objects)
    modules = len(list(Path(objects).rglob("*.pcm")))
    assert modules >= 2 and first[1] == (0, 0)
    assert build(objects, " edited") == (first[0], (0, modules))
    assert build(objects, " edited") == (first[0], (modules, 0))
    assert build("off")[0] == first[0]
