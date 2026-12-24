"""What discovery learns from a source and from the file system, and how long it is kept."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import pcc
from pcc.frontends.python import (
    module_lookup, module_object_cache, pipeline, pipeline_dependency_closure as closure,
    pipeline_import_policy as policy, pipeline_import_scan as scan, source_answers,
)


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("PCC_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    monkeypatch.setenv(module_object_cache.DIRECTORY_ENV, str(tmp_path / "kept"))
    monkeypatch.setattr(module_object_cache, "_compiler_identity", lambda _path, _directory: "one compiler")
    yield monkeypatch
    source_answers._open = None
    module_lookup.release()


def _ask(text, value="made"):
    """The answer for ``text``, and whether it had to be made."""
    made = []
    source_answers.open_answers("on", "pcc")
    got = source_answers.answer("kind", text, lambda: made.append(1) or value)
    source_answers.close_answers()
    return got, bool(made)


def test_an_answer_is_kept_for_its_text_kind_compiler_and_settings(settings):
    assert _ask("import a\n", ["a"]) == (["a"], True)
    assert _ask("import a\n") == (["a"], False)
    assert _ask("import b\n", None) == (None, True)
    assert _ask("import b\n") == (None, False)
    source_answers.open_answers("on", "pcc")
    assert source_answers.answer("other kind", "import a\n", lambda: 1) == 1
    assert source_answers.answer("other kind", "import a\n", lambda: 2) == 1
    source_answers.close_answers()
    settings.setenv("PCC_SOMETHING", "1")
    assert _ask("import a\n", 2) == (2, True)
    settings.delenv("PCC_SOMETHING")
    assert _ask("import a\n") == (["a"], False)
    settings.setattr(module_object_cache, "_compiler_identity", lambda _path, _directory: "another")
    assert _ask("import a\n", 3) == (3, True)


def test_a_damaged_file_only_costs_the_answers(settings, tmp_path):
    for damage in (lambda data: data[:-1], lambda data: b"", lambda data: data + b" ", lambda data: b"x" + data):
        assert _ask("import a\n")[1]
        path, = (tmp_path / "kept").rglob("answers.pca")
        path.write_bytes(damage(path.read_bytes()))
    assert _ask("import a\n")[1]
    assert not _ask("import a\n")[1]
    assert not list((tmp_path / "kept").rglob("*.tmp"))


def test_the_answers_unused_for_longest_leave_first(settings, tmp_path):
    settings.setattr(source_answers, "_KEPT", 3)
    for number in range(4):
        assert _ask(str(number))[1]
    assert not _ask("1")[1]
    assert _ask("0")[1]
    path, = (tmp_path / "kept").rglob("answers.pca")
    assert len(json.loads(path.read_bytes().split(b"\n", 1)[1])) == 3


def test_nothing_is_kept_when_the_cache_is_off_or_cannot_be_written(settings, tmp_path):
    settings.setenv(module_object_cache.DIRECTORY_ENV, "off")
    assert _ask("import a\n")[1] and _ask("import a\n")[1]
    (tmp_path / "file").write_text("")
    settings.setenv(module_object_cache.DIRECTORY_ENV, str(tmp_path / "file"))
    assert _ask("import a\n")[1] and _ask("import a\n")[1]


def _learned(text):
    for memory in (scan._IMPORT_SPECS, scan._IMPORT_FROM_SPECS, scan._WITHOUT_TYPE_CHECKING_CACHE,
                   scan._WITHOUT_IMPLEMENTATION_CACHE, scan._DISCOVERY_TEXT_CACHE, scan._ENUM_EXPANSION_CACHE,
                   policy._SOURCE_ANSWERS, closure._FIELD_RUNTIME_USE):
        memory.clear()
    return [
        closure._source_absolute_import_discovery_pair(text), scan._without_inactive_runtime_imports(text),
        [scan._iter_source_import_specs(text, top_level_only=top) for top in (True, False)],
        [scan._iter_source_import_from_specs(text, top_level_only=top) for top in (True, False)],
        [policy.native_projections_only(text, name, library)
         for name in ("builtins", "weakref") for library in (True, False)],
        [policy.uses_only_native_dispatch(text, name) for name in ("threading", "gc")],
        scan._source_import_discovery_text(text),
    ]


def test_kept_answers_equal_those_made_from_the_source(settings):
    library = Path(pcc.__file__).parent / "stdlib"
    texts = [(library / name).read_text() for name in (
        "argparse.py", "dataclasses.py", "enum.py", "functools.py", "inspect.py", "json/__init__.py",
        "os.py", "threading.py", "typing.py", "weakref.py")]
    texts += [
        "import enum\nclass A(enum.Enum):\n    x = 1\n", "from dataclasses import field\nprint(field)\n",
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import json\n", "import threading\nthreading.Lock()\n",
        "import gc, threading\ngc.collect()\nprint(threading)\n",
        "import builtins\nprint(builtins.len('a'))\n", "x = '\udcff'\n", "",
    ]
    expected = [_learned(text) for text in texts]
    for _compile in range(2):
        source_answers.open_answers("on", "pcc")
        assert [_learned(text) for text in texts] == expected
        source_answers.close_answers()
    settings.setattr(scan, "_scan_import_specs", None)
    source_answers.open_answers("on", "pcc")
    assert _learned(texts[0]) == expected[0]


def test_a_module_is_looked_for_once_while_a_compile_holds_the_answers(settings, tmp_path):
    source = tmp_path / "late.py"
    look = lambda: closure._resolve_module_src_for_import(str(tmp_path), "late")
    assert look() is None
    assert module_lookup.hold() and not module_lookup.hold()
    assert look() is None
    source.write_text("")
    assert look() is None
    module_lookup.forget()
    assert look() == str(source)
    source.unlink()
    assert look() == str(source)
    module_lookup.release()
    assert look() is None


@pytest.mark.parametrize("compile_program", (
    lambda path: pipeline.compile_python(str(path), str(path) + ".out"),
    lambda path: pipeline.compile_python_multi([str(path)], str(path) + ".out"),
))
def test_a_failed_compile_keeps_nothing_open(settings, tmp_path, compile_program):
    path = tmp_path / "wrong.py"
    path.write_text("import json\ndef f(:\n")
    with pytest.raises(Exception):
        compile_program(path)
    assert module_lookup._found is None and source_answers._open is None
