"""Package-root lexical planning must never cache filesystem observations."""
from __future__ import annotations

import ast
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from pcc.frontends.python import module_lookup, pipeline_dependency_closure as closure


def _same():
    expected = closure._pcc_package_dir_candidates_uncached()
    actual = closure._pcc_package_dir_candidates()
    assert actual == expected
    return actual


def _make(root):
    (root / "stdlib").mkdir(parents=True, exist_ok=True)
    (root / "stdlib/__init__.py").write_text("", encoding="utf-8")


def test_lexical_plan_rechecks_every_positive_and_negative_file(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setenv("PCC_PY_STDLIB_ROOT", str(root))
    assert str(root) not in _same()
    plan = closure._PCC_PACKAGE_LEXICAL_PLAN
    assert plan is not None
    _make(root)
    assert str(root) in _same()
    assert closure._PCC_PACKAGE_LEXICAL_PLAN is plan
    init = root / "stdlib/__init__.py"
    init.unlink()
    assert str(root) not in _same()
    init.mkdir()
    assert str(root) not in _same()
    assert closure._PCC_PACKAGE_LEXICAL_PLAN is plan
    init.rmdir()
    if os.name != "nt":
        init.symlink_to(tmp_path / "missing")
        assert str(root) not in _same()
        (tmp_path / "missing").write_text("", encoding="utf-8")
        assert str(root) in _same()
        assert closure._PCC_PACKAGE_LEXICAL_PLAN is plan


def test_lexical_plan_dynamic_environment_and_return_list(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    _make(a)
    _make(b)
    monkeypatch.setenv("PCC_PY_STDLIB_ROOT", str(a))
    out = _same()
    old = closure._PCC_PACKAGE_LEXICAL_PLAN
    assert str(a) in out
    out.clear()
    assert str(a) in _same()
    assert closure._PCC_PACKAGE_LEXICAL_PLAN is old
    monkeypatch.setenv("PCC_PY_STDLIB_ROOT", str(b))
    assert str(b) in _same()
    assert closure._PCC_PACKAGE_LEXICAL_PLAN is not old


def test_relative_roots_rekey_on_cwd(tmp_path, monkeypatch):
    a, b = tmp_path / ("a " if os.name != "nt" else "a"), tmp_path / "b"
    _make(a / "pcc")
    _make(b / "pcc")
    monkeypatch.setenv("PCC_PY_STDLIB_ROOT", ".")
    monkeypatch.chdir(a)
    assert str(a / "pcc") in _same()
    old = closure._PCC_PACKAGE_LEXICAL_PLAN
    monkeypatch.chdir(b)
    assert str(b / "pcc") in _same()
    assert closure._PCC_PACKAGE_LEXICAL_PLAN is not old


def test_argv_file_to_directory_and_back(tmp_path, monkeypatch):
    parent = tmp_path / "outer"
    parent.mkdir()
    anchor = parent / "entry"
    anchor.write_text("", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [str(anchor)])
    _make(parent)
    assert str(parent) in _same()
    old = closure._PCC_PACKAGE_LEXICAL_PLAN
    anchor.unlink()
    _make(anchor)
    assert str(anchor) in _same()
    assert closure._PCC_PACKAGE_LEXICAL_PLAN is not old
    (anchor / "stdlib/__init__.py").unlink()
    (anchor / "stdlib").rmdir()
    anchor.rmdir()
    anchor.write_text("", encoding="utf-8")
    assert str(anchor) not in _same()


def test_lexical_plan_custom_hook_falls_back(tmp_path, monkeypatch):
    root = tmp_path / "a"
    _make(root)
    monkeypatch.setenv("PCC_PY_STDLIB_ROOT", str(root))
    _same()
    old = closure._PCC_PACKAGE_LEXICAL_PLAN
    prev = os.path.join
    count = 0

    def wrapped(*args):
        nonlocal count
        count += 1
        return prev(*args)

    monkeypatch.setattr(os.path, "join", wrapped)
    assert str(root) in _same()
    assert count > 0
    assert closure._PCC_PACKAGE_LEXICAL_PLAN is old


def test_lexical_plan_failed_build_never_publishes_partial_plan(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    _make(a)
    _make(b)
    monkeypatch.setenv("PCC_PY_STDLIB_ROOT", str(a))
    _same()
    old = closure._PCC_PACKAGE_LEXICAL_PLAN
    monkeypatch.setenv("PCC_PY_STDLIB_ROOT", str(b))

    def fail(key):
        raise ValueError("transient lexical plan failure")

    monkeypatch.setattr(closure, "_build_pcc_package_lexical_plan", fail)
    assert str(b) in _same()
    assert closure._PCC_PACKAGE_LEXICAL_PLAN is old


def test_lexical_plan_bounded_and_order_preserved(tmp_path, monkeypatch):
    for index in range(10):
        root = tmp_path / str(index)
        _make(root)
        monkeypatch.setenv("PCC_PY_STDLIB_ROOT", str(root))
        assert str(root) in _same()
        plan = closure._PCC_PACKAGE_LEXICAL_PLAN
        assert plan is not None and len(plan[0]) == 9
        assert len(plan[1]) == len(plan[2]) == len(set(plan[1]))
        assert plan[2] == [os.path.join(path, "stdlib", "__init__.py") for path in plan[1]]


def _native_plan_source():
    # Compile the actual production helper bodies, not a manually maintained
    # model. Only the fixture's static path anchors and main are supplied here.
    source = Path(closure.__file__).read_text(encoding="utf-8")
    lines = source.splitlines()
    names = {
        "_append_unique_path", "_append_pcc_package_dir_candidate",
        "_append_pcc_package_dir_candidate_absolute",
        "_append_pcc_package_dir_ancestors", "_pcc_package_dir_has_native_stdlib",
        "_pcc_package_dir_candidates_uncached", "_pcc_package_lexical_anchor",
        "_pcc_package_lexical_key", "_build_pcc_package_lexical_plan",
        "_pcc_package_dir_candidates", "_find_pcc_package_dir_candidates", "_pcc_package_dir_candidates_from_key",
    }
    body = []
    for node in ast.parse(source).body:
        take = isinstance(node, ast.FunctionDef) and node.name in names
        if isinstance(node, ast.Assign):
            take = any(isinstance(t, ast.Name) and t.id.startswith("_PCC_PACKAGE_")
                       for t in node.targets)
        if isinstance(node, ast.AnnAssign):
            take = isinstance(node.target, ast.Name) and node.target.id.startswith("_PCC_PACKAGE_")
        if take:
            body.append("\n".join(lines[node.lineno-1:node.end_lineno]))
    return '''from __future__ import annotations
import os
import sys
from typing import Optional
import module_lookup as _module_lookup
_PCC_DIR = os.environ.get("PCC_TEST_ROOT", "")
_PIPELINE_DIR = _PCC_DIR
_PY_RUNTIME_DIR = _PCC_DIR
''' + "\n\n".join(body) + '''


def main() -> int:
    a = _pcc_package_dir_candidates()
    plan = _PCC_PACKAGE_LEXICAL_PLAN
    if plan is None:
        print(11)
        return 11
    b = _pcc_package_dir_candidates()
    if a != b or plan is not _PCC_PACKAGE_LEXICAL_PLAN:
        print(12)
        return 12
    root = os.environ.get("PCC_TEST_ROOT", "")
    if root not in b:
        print(13)
        return 13
    b.clear()
    if root not in _pcc_package_dir_candidates():
        print(14)
        return 14
    init_path = os.path.join(root, "stdlib", "__init__.py")
    os.unlink(init_path)
    if root in _pcc_package_dir_candidates() or plan is not _PCC_PACKAGE_LEXICAL_PLAN:
        print(15)
        return 15
    with open(init_path, "w", encoding="utf-8") as f:
        f.write("")
    if root not in _pcc_package_dir_candidates() or plan is not _PCC_PACKAGE_LEXICAL_PLAN:
        print(16)
        return 16
    print(42)
    return 0

main()
'''


@pytest.mark.integration
def test_native_package_plan_cache_and_filesystem_recheck(tmp_path, threaded_pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python
    src = tmp_path / "lexical_plan.py"
    src.write_text(_native_plan_source(), encoding="utf-8")
    shutil.copy(module_lookup.__file__, tmp_path / "module_lookup.py")
    out = tmp_path / ("lexical_plan.exe" if os.name == "nt" else "lexical_plan")
    compile_python(str(src), str(out), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(threaded_pcc_runtime_archive))
    root = tmp_path / "provider"
    _make(root)
    env = dict(os.environ, PCC_TEST_ROOT=str(root))
    run = subprocess.run([str(out)], env=env, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout) == (0, "42\n"), run.stderr
