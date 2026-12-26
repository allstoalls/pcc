"""The standard library registry resolves only PCC providers."""
from __future__ import annotations

from pathlib import Path
import sys

import pytest


_REPO_ROOT = Path(__file__).absolute().parents[2]
_STDLIB_DIR = _REPO_ROOT / "pcc" / "stdlib"
_PY_STDLIB_DIR = _REPO_ROOT / "pcc" / "stdlib"


def test_pcc_port_registry_dir_exists():
    """The pcc/stdlib/ port registry exists and has __init__.py so
    Python recognises it as a package."""
    assert _STDLIB_DIR.is_dir(), f"{_STDLIB_DIR} should be a directory"
    init_py = _STDLIB_DIR / "__init__.py"
    assert init_py.is_file(), f"{init_py} should exist"


def test_pcc_stdlib_dir_exists():
    """The primary native stdlib tree is pcc/stdlib."""
    assert _PY_STDLIB_DIR.is_dir(), f"{_PY_STDLIB_DIR} should be a directory"
    init_py = _PY_STDLIB_DIR / "__init__.py"
    assert init_py.is_file(), f"{init_py} should exist"


def test_locator_prefers_pcc_stdlib_when_present():
    """Normal CPython spelling should resolve to pcc/stdlib ports
    without probing the host CPython installation."""
    from pcc.frontends.python.pipeline import _locate_stdlib_module_source

    located = _locate_stdlib_module_source("string")
    assert located is not None
    assert str(_PY_STDLIB_DIR) in located, (
        f"string should resolve via pcc/stdlib/, got: {located}"
    )


def test_locator_supports_dotted_pcc_stdlib_packages():
    """Dotted CPython stdlib names should map to package paths under
    pcc/stdlib, not only flat ``name.py`` files."""
    from pcc.frontends.python.pipeline import _locate_stdlib_module_source

    located = _locate_stdlib_module_source("urllib.parse")
    assert located is not None
    assert Path(located).as_posix().endswith("pcc/stdlib/urllib/parse.py"), located


def test_locator_finds_py_stdlib_from_stage_binary_ancestor(tmp_path, monkeypatch):
    """Compiled pcc1 has a synthetic ``__file__`` value, so native stdlib
    discovery must also work from the stage binary path."""
    from pcc.frontends.python import pipeline_dependency_closure as pipeline

    repo = tmp_path / "repo"
    py_stdlib = repo / "pcc" / "stdlib"
    py_stdlib.mkdir(parents=True)
    (py_stdlib / "__init__.py").write_text("", encoding="utf-8")
    (py_stdlib / "string.py").write_text("ascii_lowercase = 'abc'\n", encoding="utf-8")
    stage = repo / "build" / "bootstrap-pytest-self"
    stage.mkdir(parents=True)
    pcc1 = stage / "pcc1"
    pcc1.write_text("", encoding="utf-8")

    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.chdir(outside)
    monkeypatch.setattr(pipeline, "_PCC_DIR", str(tmp_path / "missing_pcc"))
    monkeypatch.setattr(pipeline, "_PIPELINE_DIR", str(tmp_path / "missing_frontend"))
    monkeypatch.setattr(pipeline, "_PY_RUNTIME_DIR", str(tmp_path / "missing_runtime"))
    monkeypatch.setattr(sys, "argv", [str(pcc1), "--backend", "self"])

    located = pipeline._locate_native_stdlib_module_source("string")
    assert located == str(py_stdlib / "string.py")
    assert pipeline._native_stdlib_root_for_path(located) == str(py_stdlib)


def test_provider_check_accepts_owned_source_without_trial_codegen():
    from pcc.frontends.python import pipeline_dependency_closure as closure

    provider = closure._locate_native_stdlib_module_source("string")
    assert provider
    closure._require_owned_provider(provider, "string")
    component = closure._locate_pcc_owned_component_source("pcc.driver.python_target")
    assert component
    closure._require_owned_provider(component, "pcc.driver.python_target")


@pytest.mark.parametrize("folder", ["stdlib", "stdlib/site-packages"])
def test_provider_check_rejects_foreign_sources(tmp_path, folder):
    from pcc.frontends.python import pipeline_dependency_closure as closure

    provider = tmp_path / folder / "hostmod.py"
    provider.parent.mkdir(parents=True)
    provider.write_text("VALUE = 42", encoding="utf-8")
    with pytest.raises(closure.PyPipelineError, match="hostmod"):
        closure._require_owned_provider(str(provider), "hostmod")


def test_host_subprocess_source_root_uses_repo_parent(monkeypatch, tmp_path):
    from pcc.frontends.python import pipeline

    repo = tmp_path / "repo"
    pcc_dir = repo / "pcc"
    pcc_dir.mkdir(parents=True)
    monkeypatch.setattr(pipeline, "_PCC_DIR", str(pcc_dir))

    assert pipeline._pcc_source_root_for_host_subprocess() == str(repo)



def test_import_classifier_keeps_cpython_spelling_with_native_provider():
    from pcc.frontends.python.pipeline import _classify_python_import

    assert _classify_python_import("typing") == "compile_time_only"
    assert _classify_python_import(
        "pkg.sibling", native_modules={"pkg.sibling"},
    ) == "native_user_module"
    assert _classify_python_import("os.path") == "builtin_native_dispatch"
    assert _classify_python_import("urllib.parse") == "native_stdlib"
    assert _classify_python_import("turtledemo") == "cpython_fallback"


@pytest.fixture
def probe_port(tmp_path, monkeypatch):
    from pcc.frontends.python import pipeline_dependency_closure as closure

    package = tmp_path / "tree" / "pcc"
    directory = package / "stdlib"
    directory.mkdir(parents=True)
    (directory / "__init__.py").write_text("")
    probe = directory / "_pcc_test_port.py"
    probe.write_text("def hello() -> int:\n    return 42\n", encoding="utf-8")
    monkeypatch.setattr(closure, "_pcc_package_dir_candidates", lambda: [str(package)])
    return probe


def test_locator_finds_registered_port(probe_port):
    from pcc.frontends.python.pipeline import _locate_stdlib_module_source

    assert _locate_stdlib_module_source(probe_port.stem) == str(probe_port)


def test_missing_port_cannot_use_cpython_source(probe_port):
    from pcc.frontends.python.pipeline import _locate_stdlib_module_source

    assert _locate_stdlib_module_source("turtledemo") is None


def test_pcc_port_with_recursive_compile(tmp_path, probe_port):
    """A normal import keeps its public spelling in the native closure."""
    from pcc.frontends.python.pipeline import _collect_multi_source_relative_closure

    name = probe_port.stem
    entry = tmp_path / "u.py"
    entry.write_text(
        f"import {name}\ndef f() -> int:\n    return {name}.hello()\n", encoding="utf-8"
    )
    sources, modules = _collect_multi_source_relative_closure(
        [str(entry)], ["u"], recursive_stdlib=True,
    )
    assert name in modules
    assert f"std.{name}" not in modules
    assert f"pcc.ir.support.{name}" not in modules
    assert sources[modules.index(name)] == str(probe_port)
