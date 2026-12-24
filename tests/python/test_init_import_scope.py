"""One import scan per source, and the module init order made from it."""
from __future__ import annotations

import builtins
import os
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.frontends.python import pipeline_dependency_closure as closure
from pcc.frontends.python import pipeline_import_scan as scan


SOURCES = (
    "",
    "import alpha, beta as chosen\nfrom pkg import first, second as renamed\n",
    "if enabled:\n    import eager\nelse:\n    from pkg import item\ndef lazy():\n    import deferred\n",
    "class Box:\n    import class_only\n    from pkg import deferred\nimport final\n",
    "def lazy(\n    value,\n):\n    import deferred\nfrom pkg import eager\n",
    "from pkg import (\n    first, # comment\n    second as renamed,\n)\nimport final\n",
    "from pkg import first, \\\n    second\nfrom unfinished import (\n    tail\n",
    "# import ignored\ntext = 'from fictional import name'\ntry:\n    import eager\nexcept Exception:\n    from pkg import fallback\n",
)


EAGER = (
    ([], []),
    (["alpha", "beta"], [("pkg", ["first", "second"])]),
    (["eager"], [("pkg", ["item"])]),
    (["final"], []),
    ([], [("pkg", ["eager"])]),
    (["final"], [("pkg", ["first", "second"])]),
    ([], [("pkg", ["first", "second"]), ("unfinished", ["( tail"])]),
    (["eager"], [("pkg", ["fallback"])]),
)


@pytest.fixture(autouse=True)
def fresh_answers(monkeypatch):
    monkeypatch.setattr(scan, "_IMPORT_SPECS", {})
    monkeypatch.setattr(scan, "_IMPORT_FROM_SPECS", {})


def _scan(source, top_level_only=True):
    return (
        scan._iter_source_import_specs(source, top_level_only=top_level_only),
        scan._iter_source_import_from_specs(source, top_level_only=top_level_only),
    )


@pytest.mark.parametrize("source, expected", zip(SOURCES, EAGER), ids=["empty", "aliases", "control_flow", "class_body", "multiline_def", "multiline_from", "continuation_and_incomplete", "comments_and_handler"])
def test_a_source_is_scanned_once(monkeypatch, source, expected):
    scanned = []
    original = scan._source_import_lines

    def observe(text, top_level_only):
        scanned.append((text, top_level_only))
        return original(text, top_level_only)

    monkeypatch.setattr(scan, "_source_import_lines", observe)
    imports, froms = _scan(source)
    assert (imports, froms) == expected
    # What a caller does with its answer stays with that caller.
    imports.append("not a source row")
    for _module, names in froms:
        names.append("not a source name")
    froms.clear()
    assert _scan("".join(list(source))) == expected
    assert scanned == [(source, True), (source, True)]


@pytest.mark.parametrize("source, imports, froms", [
    ("import alpha; import beta as b\n", ["alpha", "beta"], []),
    ("x = 1; from pkg import a, b; import last\n", ["last"], [("pkg", ["a", "b"])]),
    ("import alpha, \\\n    beta\n", ["alpha", "beta"], []),
    ("import \\\n    alpha\nfrom pkg \\\n    import a\n", ["alpha"], [("pkg", ["a"])]),
    ("from pkg import a, \\\n  b, \\\n  c\nimport last\n", ["last"], [("pkg", ["a", "b", "c"])]),
    ("if names[1:2]: import alpha\nelse: from . import beta\n", ["alpha"], [(".", ["beta"])]),
    ("try: import alpha; import beta\nexcept ImportError: alpha = None\n", ["alpha", "beta"], []),
    ("x = 1; from pkg import (\n    a,\n    b,\n)\nimport last\n", ["last"], [("pkg", ["a", "b"])]),
    ("def f(): import lazy\nclass C: import lazy\nimport alpha\n", ["alpha"], []),
    ("def f(\n    a: int = 1,\n): return a\nimport alpha\n", ["alpha"], []),
    ("def f(a: int, b=lambda: 1) -> table[1:2]: return {a: b}\nimport alpha\n", ["alpha"], []),
    ("class C(Base): pass\nclass D(\n    Base,\n): import lazy\nfrom pkg import a\n", [], [("pkg", ["a"])]),
    ("text = 'x; import no'; import alpha\nprint('if a: import no')\n", ["alpha"], []),
    ("# a; import no \\\nimport alpha; import beta\n", ["alpha", "beta"], []),
    ("import alpha # one; import no\nimport beta; x = 2 # import no\n", ["alpha", "beta"], []),
    ("table = {'a': important, 'b': 1}; reimport = 2\nimport alpha\n", ["alpha"], []),
])
def test_an_import_that_shares_its_line_is_found(source, imports, froms):
    assert _scan(source) == (imports, froms)


def test_scopes_have_their_own_answers():
    source = "import eager\ndef f():\n    import lazy\n    from pkg import late\n"
    assert _scan(source) == (["eager"], [])
    assert _scan(source, False) == (["eager", "lazy"], [("pkg", ["late"])])
    assert _scan(source) == (["eager"], [])


def test_the_kept_answers_are_bounded(monkeypatch):
    monkeypatch.setattr(scan, "_SCANS_KEPT", 3)
    for number in range(8):
        assert _scan(f"import m{number}\n") == ([f"m{number}"], [])
        assert len(scan._IMPORT_SPECS) <= 3 and len(scan._IMPORT_FROM_SPECS) <= 3


def test_a_source_of_another_type_is_not_kept():
    class Source(str):
        def splitlines(self, *args, **kwargs):
            calls.append("splitlines")
            return super().splitlines(*args, **kwargs)

    calls = []
    source = Source(SOURCES[1])
    assert _scan(source) == _scan(source) == EAGER[1]
    assert calls == ["splitlines"] * 4 and not scan._IMPORT_SPECS and not scan._IMPORT_FROM_SPECS


@pytest.mark.parametrize("raises", [False, True], ids=["returns", "raises"])
def test_first_hook_replaces_second_hook(monkeypatch, tmp_path, raises):
    source = tmp_path / "entry.py"
    source.write_text(SOURCES[1], encoding="utf-8")
    events = []

    def second(text, *, top_level_only):
        events.append(("second", text, top_level_only))
        if raises:
            raise ValueError("second hook")
        return [("pkg", ["leaf"])]

    def first(text, *, top_level_only):
        events.append(("first", text, top_level_only))
        monkeypatch.setattr(closure, "_iter_source_import_from_specs", second)
        return ["pkg"]

    monkeypatch.setattr(closure, "_iter_source_import_specs", first)
    monkeypatch.setattr(closure, "_relative_import_targets", lambda *a, **k: [])
    args = ("entry", {"entry": str(source)}, {"entry", "pkg", "pkg.leaf"}, {})
    if raises:
        with pytest.raises(ValueError, match="^second hook$"):
            closure._order_module_init_deps_for(*args)
    else:
        assert closure._order_module_init_deps_for(*args) == ["pkg", "pkg.leaf"]
    assert events == [("first", SOURCES[1], True), ("second", SOURCES[1], True)]


def test_reader_swap_during_first_dependency_processing(monkeypatch, tmp_path):
    source = tmp_path / "entry.py"
    source.write_text("import pkg\nfrom pkg import old\n", encoding="utf-8")
    events = []
    admitted = {"entry", "pkg", "pkg.changed"}

    def changed_scope(text, **kwargs):
        events.append("changed scope")
        return [("from pkg import changed", True)]

    class Members:
        def __contains__(self, key):
            monkeypatch.setattr(scan, "_source_module_scope_lines", changed_scope)
            return key in admitted

    monkeypatch.setattr(closure, "_relative_import_targets", lambda *a, **k: [])
    assert closure._order_module_init_deps_for("entry", {"entry": str(source)}, Members(), {}) == ["pkg", "pkg.changed"]
    assert events == ["changed scope"]


GRAPHS = (
    {"pkg.entry": "import pkg.a\n", "pkg.a": "from pkg.b import value\n", "pkg.b": "value = 1\n"},
    {"pkg.entry": "from pkg.a import value\n", "pkg.a": "import pkg.b\n", "pkg.b": "import pkg.a\n", "pkg.other": "value = 1\n"},
    {"pkg.entry": "import pkg.a, pkg.a\nfrom pkg.b import value\n", "pkg.a": "from .leaf import value\n", "pkg.b": "from .leaf import value\n", "pkg.leaf": "value = 1\n"},
    {"pcc.client": "from pcc.ir.compat import ir_c as ir\n", "pcc.ir.ir": "value = 1\n"},
)


@pytest.mark.parametrize("graph", GRAPHS, ids=["chain", "cycle_and_unreachable", "duplicate_diamond", "compat_provider"])
def test_actual_init_order_matches_unkept_scans(monkeypatch, tmp_path, graph):
    paths = []
    for module, text in graph.items():
        path = tmp_path.joinpath(*module.split(".")).with_suffix(".py")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        paths.append(str(path))
    if "pcc.client" in graph:
        (tmp_path / "pcc" / "ir" / "compat.py").write_text("ir_c = None\n", encoding="utf-8")
    modules = list(graph)
    actual = closure._order_module_inits(paths, modules, modules[0])
    with monkeypatch.context() as unkept:
        unkept.setattr(closure, "_iter_source_import_specs", lambda text, *, top_level_only: scan._scan_import_specs(text, top_level_only))
        unkept.setattr(closure, "_iter_source_import_from_specs", lambda text, *, top_level_only: scan._scan_import_from_specs(text, top_level_only))
        expected = closure._order_module_inits(paths, modules, modules[0])
    assert actual == expected
    assert modules[0] not in actual and len(actual) == len(set(actual)) == len(modules) - 1
    if "pcc.client" in graph:
        assert actual == ["pcc.ir.ir"]
    elif "pkg.leaf" in graph:
        assert actual.index("pkg.leaf") < actual.index("pkg.a") < actual.index("pkg.b")
    elif "pkg.other" not in graph:
        assert actual == ["pkg.b", "pkg.a"]


def test_actual_reread_cache_and_read_failure_order(monkeypatch, tmp_path):
    package = tmp_path / "pkg"
    package.mkdir()
    path = package / "entry.py"
    path.write_text("import pkg.first\n", encoding="utf-8")
    (package / "changed.py").write_text("value = 1\n", encoding="utf-8")
    reads = []
    real_open = builtins.open

    def observed_open(name, *args, **kwargs):
        reads.append(str(name))
        if len(reads) == 2 and path.exists():
            path.write_text("from .changed import value\n", encoding="utf-8")
        return real_open(name, *args, **kwargs)

    monkeypatch.setattr(closure, "open", observed_open, raising=False)
    cache = {}
    members = {"pkg.entry", "pkg.first", "pkg.changed"}
    deps = closure._order_module_init_deps_for("pkg.entry", {"pkg.entry": str(path)}, members, cache)
    assert deps == ["pkg.first", "pkg.changed"] and reads == [str(path), str(path)]
    assert closure._order_module_init_deps_for("pkg.entry", {}, members, cache) is deps
    assert len(reads) == 2
    reads.clear()
    path.unlink()
    with pytest.raises(FileNotFoundError):
        closure._order_module_init_deps_for("pkg.entry", {"pkg.entry": str(path)}, members, {})
    assert reads == [str(path), str(path)]


@pytest.mark.integration
def test_a_program_links_the_modules_of_shared_lines(tmp_path, threaded_pcc_runtime_archive):
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    for name in ("alpha", "beta", "gamma", "delta", "epsilon", "zeta"):
        (tmp_path / (name + ".py")).write_text(f"value = {name!r}\n")
        (package / (name + "_part.py")).write_text(f"value = 'part {name}'\n")
    program = tmp_path / "program.py"
    program.write_text(
        "def early(): return 'early'\n"
        "import alpha; import beta as b\n"
        "import gamma, \\\n    delta\n"
        "if early(): from pkg import alpha_part, \\\n    beta_part\n"
        "try: import epsilon\n"
        "except ImportError: epsilon = None\n"
        "def late(): import zeta; from pkg import gamma_part; return zeta.value, gamma_part.value\n"
        "print(early(), alpha.value, b.value, gamma.value, delta.value, epsilon.value, late())\n"
        "print(alpha_part.value, beta_part.value)\n", encoding="utf-8")
    env = dict(os.environ, PCC_NO_AUTO_PCC1="1", PYTHONPATH=str(Path(__file__).resolve().parents[2]),
               PCC_RUNTIME_ARCHIVE=str(threaded_pcc_runtime_archive))
    built = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend", "self", str(program), "-o", str(tmp_path / "program")],
        env=env, capture_output=True, text=True, timeout=300)
    assert built.returncode == 0, built.stderr
    found = subprocess.run([tmp_path / "program"], capture_output=True, text=True, timeout=30, check=True)
    expected = subprocess.run([sys.executable, str(program)], capture_output=True, text=True, check=True)
    assert found.stdout == expected.stdout and "part beta" in found.stdout
