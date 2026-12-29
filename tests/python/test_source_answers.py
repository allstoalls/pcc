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
    source_question,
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
    source_question.keep_answers(None)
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


def test_only_an_open_compile_is_asked_for_kept_answers(settings):
    """Without one, as in a runtime build, each answer is made again."""
    made = []

    def ask():
        return source_question.answer("kind", "import a\n", lambda: made.append(1) or len(made))

    assert (ask(), ask()) == (1, 2) and not source_question.answers_are_kept()
    source_answers.open_answers("on", "pcc")
    assert source_question.answers_are_kept() and (ask(), ask()) == (3, 3)
    source_answers.close_answers()
    assert ask() == 4 and not source_question.answers_are_kept()


@pytest.mark.parametrize("library", [False, True])
def test_a_library_compile_keeps_no_answers(settings, library):
    assert pipeline._begin_discovery("on", python_library=library)
    assert source_question.answers_are_kept() is not library
    assert module_lookup._found is not None
    pipeline._end_discovery()
    assert not source_question.answers_are_kept() and module_lookup._found is None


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


@pytest.mark.parametrize("setting,value", (
    ("PCC_MODULE_OBJECT_CACHE_DIR", "off"),
    ("PCC_SELF_BACKEND_OBJECT_CACHE", "0"),
    ("PCC_PY_FRONTEND_WORKER_TIMING", "1"),
    ("PCC_WORKER_TREE_STATE_PATH", "guarded"),
))
def test_cold_discovery_reuses_answers_only_within_the_compile(settings, tmp_path, setting, value):
    if setting == "PCC_WORKER_TREE_STATE_PATH":
        settings.delenv(module_object_cache.DIRECTORY_ENV)
    settings.setenv(setting, value)
    assert module_object_cache.cache_directory() == ""

    def forbidden(*_args):
        pytest.fail("cold source discovery accessed the persistent answer file")

    settings.setattr(source_answers, "_read", forbidden)
    settings.setattr(source_answers, "_write", forbidden)
    for invocation in (1, 2):
        calls = []
        source_answers.open_answers("on", "pcc")
        try:
            assert source_answers.answer("imports", "import a\n", lambda: calls.append(1) or invocation) == invocation
            # The same question may be reached by another closure pass.
            assert source_answers.answer("imports", "import a\n", lambda: calls.append(2) or -1) == invocation
            assert source_answers.answer("other", "import a\n", lambda: None) is None
            assert source_answers.answer("other", "import a\n", lambda: -1) is None
            assert source_answers.answer("imports", "import b\n", lambda: 3) == 3
            assert calls == [1]
        finally:
            source_answers.close_answers()
        assert source_answers._open is None
    assert not (tmp_path / "kept").exists()


def test_cold_source_answers_survive_scan_table_turnover(settings, tmp_path):
    settings.setenv("PCC_SELF_BACKEND_OBJECT_CACHE", "0")
    calls = {"imports": 0, "names": 0}
    original_imports = scan._scan_import_specs
    original_names = scan._scan_import_from_specs

    def imports(text, top_level_only):
        calls["imports"] += 1
        return original_imports(text, top_level_only)

    def names(text, top_level_only):
        calls["names"] += 1
        return original_names(text, top_level_only)

    settings.setattr(scan, "_scan_import_specs", imports)
    settings.setattr(scan, "_scan_import_from_specs", names)
    scan._IMPORT_SPECS.clear()
    scan._IMPORT_FROM_SPECS.clear()
    count = max(1100, scan._SCANS_KEPT + 2)
    texts = [f"import witness_{i}\nfrom dependency_{i} import name\n" for i in range(count)]
    source_answers.open_answers("on", "pcc")
    try:
        for _pass in range(2):
            for i, text in enumerate(texts):
                found = scan._iter_source_import_specs(text, top_level_only=False)
                expected = [f"witness_{i}"]
                assert found == expected
                found.append("must_not_leak")
                from_found = scan._iter_source_import_from_specs(text, top_level_only=False)
                assert from_found == [(f"dependency_{i}", ["name"])]
                from_found[0][1].append("must_not_leak")
        assert calls == {"imports": count, "names": count}
    finally:
        source_answers.close_answers()
        scan._IMPORT_SPECS.clear()
        scan._IMPORT_FROM_SPECS.clear()
    assert not (tmp_path / "kept").exists()


def test_cold_hash_memo_eviction_does_not_evict_discovered_answers(settings):
    settings.setenv("PCC_SELF_BACKEND_OBJECT_CACHE", "0")
    settings.setattr(source_answers, "_COLD_DIGEST_LIMIT", 1)
    hashed = []
    original_digest = module_object_cache._digest
    def digest(text):
        hashed.append(text)
        return original_digest(text)
    settings.setattr(module_object_cache, "_digest", digest)
    source_answers.open_answers("on", "pcc")
    try:
        assert source_answers.answer("kind", "first", lambda: 1) == 1
        assert source_answers.answer("kind", "second", lambda: 2) == 2
        assert list(source_answers._open.digests) == ["second"]
        # The text was forgotten, not the already computed exact answer.
        assert source_answers.answer("kind", "first", lambda: 3) == 1
        assert len(source_answers._open.digests) == 1
        assert len(source_answers._open.known) == 2
        assert hashed == ["first", "second", "first"]
    finally:
        source_answers.close_answers()


def test_cold_retention_limits_only_cost_another_scan(settings, tmp_path):
    settings.setenv("PCC_SELF_BACKEND_OBJECT_CACHE", "0")
    settings.setattr(source_answers, "_COLD_ANSWER_LIMIT", 2)
    settings.setattr(source_answers, "_COLD_ANSWER_BYTES", 4096)
    settings.setattr(source_answers, "_COLD_DIGEST_BYTES", 1024)
    source_answers.open_answers("on", "pcc")
    try:
        assert source_answers.answer("small", "first", lambda: 1) == 1
        # A large return value and a recursive list remain valid return
        # values; neither is retained or traversed without a limit.
        big = ["x" * 4096]
        recursive = []
        recursive.append(recursive)
        assert source_answers.answer("large", "small text", lambda: big) is big
        assert source_answers.answer("cycle", "cycle", lambda: recursive) is recursive
        assert source_answers.answer("cycle", "cycle", lambda: recursive) is recursive
        assert source_answers.answer("large", "small text", lambda: 4) == 4
        # Entry ceiling reached. A repeated discarded question recomputes.
        assert source_answers.answer("new", "short", lambda: 5) == 5
        assert source_answers.answer("new", "short", lambda: 6) == 6
        assert source_answers.answer("small", "first", lambda: 7) == 1
        large_text = "字" * 4096
        assert source_answers.answer("oversized text", large_text, lambda: 8) == 8
        assert source_answers.answer("oversized text", large_text, lambda: 9) == 9
        answers = source_answers._open
        assert len(answers.known) == 2
        assert answers.cold_answer_bytes <= source_answers._COLD_ANSWER_BYTES
        assert answers.cold_digest_bytes <= source_answers._COLD_DIGEST_BYTES
        assert large_text not in answers.digests
        assert answers.cold_skips >= 5
    finally:
        source_answers.close_answers()
    assert source_answers._open is None
    assert not (tmp_path / "kept").exists()


def test_a_closure_from_kept_answers_equals_one_from_the_sources(settings, tmp_path):
    """The second compile asks about no library source again."""
    entry = tmp_path / "prog.py"
    entry.write_text("import asyncio, json\nprint(json.dumps(asyncio.run(asyncio.sleep(0, [1]))))\n", encoding="utf-8")

    def prepare():
        paths, names, recursive = pipeline._prepare_single_source_compile_closure(
            str(entry), "prog", emit_llvm_only=False, ir_scaffold_mode="on",
            recursive_stdlib=False, python_library=False,
        )
        paths, names = pipeline._prepare_multi_source_compile_closure(
            paths, names, recursive_stdlib=recursive, ir_scaffold_mode="on", entry_module="prog",
        )[:2]
        return paths, names, pipeline._order_module_inits(paths, names, "prog")

    expected = prepare()
    assert {"asyncio.base_events", "json.encoder"} <= set(expected[1])
    for compile_number in range(2):
        source_answers.open_answers("on", "pcc")
        module_lookup.hold()
        assert prepare() == expected
        assert source_answers._open.has_new is (compile_number == 0)
        module_lookup.release()
        source_answers.close_answers()
