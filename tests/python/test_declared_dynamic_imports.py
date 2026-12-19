"""Source dependencies named by templates and other non-Python inputs."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.frontends.python import pipeline


def _application(root: Path) -> Path:
    package = root / "widgets"
    leaf = package / "formatters"
    leaf.mkdir(parents=True)
    (package / "__init__.py").write_text('print("parent")\n', encoding="utf-8")
    (leaf / "__init__.py").write_text(
        'from .rules import suffix\nprint("formatter")\n'
        'def render(x):\n    return x + suffix\n', encoding="utf-8",
    )
    (leaf / "rules.py").write_text('suffix = "!"\n', encoding="utf-8")
    (package / "unused.py").write_text('raise AssertionError("unused")\n', encoding="utf-8")
    entry = root / "start.py"
    entry.write_text(
        'import importlib\nimport sys\nprint("ready")\n'
        'module = importlib.import_module(sys.argv[1])\n'
        'print(module.render("ok"), module is importlib.import_module(sys.argv[1]))\n',
        encoding="utf-8",
    )
    return entry


def _discover(entry):
    return pipeline._prepare_single_source_compile_closure(
        str(entry), pipeline._entry_module_name_from_src(str(entry)),
        emit_llvm_only=False, ir_scaffold_mode="on", recursive_stdlib=False,
        python_library=False,
    )[1]


@pytest.mark.parametrize("package_entry", (False, True))
def test_declared_leaf_pulls_only_its_parents_and_dependencies(tmp_path, monkeypatch, package_entry):
    entry = _application(tmp_path)
    if package_entry:
        app = tmp_path / "app"
        app.mkdir()
        (app / "__init__.py").write_text("", encoding="utf-8")
        (app / "__main__.py").write_bytes(entry.read_bytes())
        entry = app / "__main__.py"
    monkeypatch.delenv("PCC_PYTHON_INCLUDE_MODULES", raising=False)
    assert "widgets" not in _discover(entry)
    monkeypatch.setenv("PCC_PYTHON_INCLUDE_MODULES", "widgets.formatters, widgets.formatters")
    names = _discover(entry)
    assert [name for name in names if name.startswith("widgets")] == [
        "widgets", "widgets.formatters", "widgets.formatters.rules",
    ]


@pytest.mark.parametrize("spec", (
    "widgets.missing", "../widgets", "widgets.", ".widgets", "widgets,,widgets",
    "widgets/formatters", "widgets\nimport os", "widgets.123", "widgets;pass",
))
def test_missing_or_invalid_dependency_fails_at_discovery(tmp_path, monkeypatch, spec):
    entry = _application(tmp_path)
    monkeypatch.setenv("PCC_PYTHON_INCLUDE_MODULES", spec)
    with pytest.raises(pipeline.PyPipelineError, match="PCC_PYTHON_INCLUDE_MODULES"):
        _discover(entry)


def test_external_declaration_cannot_reuse_script_cache(tmp_path, monkeypatch):
    from pcc.driver import cli_bootstrap, cli_core

    entry = _application(tmp_path)
    monkeypatch.setenv("PCC_PY_RUN_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("PCC_DISABLE_PY_RUN_CACHE", raising=False)
    monkeypatch.setenv("PCC_PYTHON_INCLUDE_MODULES", "widgets.formatters")
    options = dict(python_library=False, backend="self", ir_scaffold="on")
    assert cli_core._python_run_cache_path(str(entry), gpu_backend=None, **options) is None
    assert cli_bootstrap._python_run_cache_path(str(entry), **options) is None


def test_dynamic_leaf_initializes_once_at_import(
    tmp_path, monkeypatch, pcc_runtime_archive, python_program_compiler,
):
    entry = _application(tmp_path)
    name = "widgets.formatters"
    reference = subprocess.run(
        [sys.executable, "-E", "-s", str(entry), name], cwd=tmp_path,
        capture_output=True, timeout=20, check=True,
    )
    assert reference.stdout.splitlines() == [b"ready", b"parent", b"formatter", b"ok! True"]
    monkeypatch.setenv("PCC_PYTHON_INCLUDE_MODULES", name)
    output = tmp_path / "app.out"
    python_program_compiler(
        str(entry), str(output), backend="self", runtime_archive=str(pcc_runtime_archive),
    )
    monkeypatch.delenv("PCC_PYTHON_INCLUDE_MODULES")
    ran = subprocess.run(
        [str(output), name], cwd=tmp_path, capture_output=True, timeout=20,
        env=dict(os.environ, PATH="/nonexistent", PCC_HOST_PYTHON="/nonexistent"),
    )
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, reference.stdout, reference.stderr)
