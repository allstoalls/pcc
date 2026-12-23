"""Contracts for the filesystem-layout seam extracted from pipeline.py."""

from __future__ import annotations

import inspect
import sys
from pathlib import Path
from types import SimpleNamespace

from pcc.frontends.python import pipeline
from pcc.driver import paths as pipeline_paths


def _make_pcc_package(root: Path) -> Path:
    package = root / "pcc"
    (package / "backend").mkdir(parents=True)
    (package / "stdlib").mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "backend" / "self_backend_dispatch.py").write_text(
        "", encoding="utf-8"
    )
    (package / "stdlib" / "__init__.py").write_text("", encoding="utf-8")
    return package


def test_explicit_source_root_resolves_package_without_pipeline_import_state(
    tmp_path, monkeypatch
):
    package = _make_pcc_package(tmp_path / "checkout")
    synthetic_pipeline = tmp_path / "installed" / "pcc" / "frontends" / "python" / "pipeline.py"
    synthetic_pipeline.parent.mkdir(parents=True)
    synthetic_pipeline.write_text("", encoding="utf-8")
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(package.parent))
    monkeypatch.delenv("PCC_REPO_ROOT", raising=False)
    monkeypatch.delenv("PCC_PY_STDLIB_ROOT", raising=False)

    assert (
        pipeline_paths.resolve_pcc_dir_from_environment(str(synthetic_pipeline))
        == str(package)
    )


def test_runtime_path_selection_is_ordered_and_falls_back_to_package_runtime(
    tmp_path, monkeypatch
):
    package = _make_pcc_package(tmp_path / "checkout")
    runtime = package / "runtime"
    (runtime / "include").mkdir(parents=True)
    (runtime / "include" / "py_runtime.h").write_text("", encoding="utf-8")
    synthetic_pipeline = package / "frontends" / "python" / "pipeline.py"
    synthetic_pipeline.parent.mkdir(parents=True)
    synthetic_pipeline.write_text("", encoding="utf-8")
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(package))

    pcc_dir, pipeline_dir, runtime_dir, candidates = (
        pipeline_paths.resolve_runtime_paths(str(synthetic_pipeline))
    )

    assert pcc_dir == str(package)
    assert pipeline_dir == str(synthetic_pipeline.parent)
    assert runtime_dir == str(runtime)
    assert candidates[1] == str(runtime)


def test_installed_prefix_candidates_are_stable_and_duplicate_free(tmp_path):
    prefix = tmp_path / "venv"
    versioned = prefix / "lib" / "python3.13" / "site-packages" / "pcc"
    versioned.mkdir(parents=True)
    candidates: list[str] = []

    pipeline_paths.bootstrap_append_install_prefix_candidates(
        candidates, str(prefix)
    )
    pipeline_paths.bootstrap_append_install_prefix_candidates(
        candidates, str(prefix)
    )

    assert len(candidates) == len(set(candidates))
    assert str(versioned) in candidates


def test_an_installed_native_compiler_finds_its_own_package(tmp_path, monkeypatch):
    """However a shell starts it, and whatever environment is active."""
    prefix, active = tmp_path / "tool", tmp_path / "active"
    package = _make_pcc_package(prefix / "lib" / "python3.15" / "site-packages")
    _make_pcc_package(active / "lib" / "python3.15" / "site-packages")
    executable = prefix / "bin" / "pcc1"
    executable.parent.mkdir()
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    links = tmp_path / "links"
    links.mkdir()
    (links / "pcc1").symlink_to(executable)
    for name in ("PCC_SOURCE_ROOT", "PCC_REPO_ROOT", "PCC_PY_STDLIB_ROOT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VIRTUAL_ENV", str(active))
    monkeypatch.chdir(tmp_path)
    built_elsewhere = "/builder/pcc/frontends/python/pipeline.py"

    monkeypatch.setattr(sys, "argv", ["pcc1"])
    assert pipeline_paths.native_executable_paths() == []
    monkeypatch.setattr(sys, "implementation", SimpleNamespace(name="pcc"))
    for path, launched in (
        (executable.parent, "pcc1"), (links, "pcc1"), ("/nowhere", str(links / "pcc1")),
        ("/nowhere", "links/pcc1"), ("/nowhere", str(executable)),
    ):
        monkeypatch.setenv("PATH", str(path))
        monkeypatch.setattr(sys, "argv", [launched])
        assert pipeline_paths.resolve_pcc_dir_from_environment(built_elsewhere) == str(package)


def test_pipeline_facade_reexports_path_helpers_without_copying_logic():
    assert (
        pipeline._runtime_dir_has_runtime_files
        is pipeline_paths.runtime_dir_has_runtime_files
    )
    assert (
        pipeline._bootstrap_append_install_prefix_candidates
        is pipeline_paths.bootstrap_append_install_prefix_candidates
    )
    source = inspect.getsource(pipeline._resolve_pcc_dir_from_environment)
    assert "_resolve_pcc_dir_from_environment_impl(__file__)" in source
    pipeline_source = Path(pipeline.__file__).read_text(encoding="utf-8")
    assert "def _bootstrap_append_install_prefix_candidates(" not in pipeline_source
    assert "def _runtime_dir_has_runtime_files(" not in pipeline_source


def test_module_name_and_root_are_derived_from_package_files(tmp_path):
    package = tmp_path / "project" / "pkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    main = package / "__main__.py"
    main.write_text("", encoding="utf-8")

    module_name = pipeline_paths.module_name_from_src(str(main))

    assert module_name == "pkg.__main__"
    assert pipeline_paths.module_root_from_src(str(main), module_name) == str(
        package.parent
    )
    assert pipeline_paths.package_parts_for_module(str(main), module_name) == [
        "pkg"
    ]


def test_module_source_resolution_finds_modules_and_packages(tmp_path):
    module = tmp_path / "plain.py"
    module.write_text("", encoding="utf-8")
    package = tmp_path / "nested"
    package.mkdir()
    init = package / "__init__.py"
    init.write_text("", encoding="utf-8")

    assert pipeline_paths.resolve_module_src(str(tmp_path), "plain") == str(module)
    assert pipeline_paths.resolve_module_src(str(tmp_path), "nested") == str(init)
    assert pipeline_paths.resolve_module_src(str(tmp_path), "missing") is None


def test_package_directory_wins_over_a_module_of_the_same_name(tmp_path):
    """CPython's path finder looks for the package before ``name.py``."""
    (tmp_path / "both.py").write_text("", encoding="utf-8")
    package = tmp_path / "both"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")

    assert pipeline_paths.resolve_module_src(str(tmp_path), "both") == str(
        package / "__init__.py"
    )


def test_entry_script_beside_a_package_of_its_name_is_main(tmp_path):
    """``import t`` inside ``t.py`` finds the package ``t``, so the script is
    ``__main__``; a script that imports to itself keeps its own name."""
    script = tmp_path / "t.py"
    script.write_text("", encoding="utf-8")
    alone = tmp_path / "alone.py"
    alone.write_text("", encoding="utf-8")
    (tmp_path / "t").mkdir()
    (tmp_path / "t" / "__init__.py").write_text("", encoding="utf-8")

    assert pipeline_paths.entry_module_name_from_src(str(script)) == "__main__"
    assert pipeline_paths.entry_module_name_from_src(str(alone)) == "alone"


def test_pipeline_facade_reexports_module_path_helpers():
    assert pipeline._join_strings is pipeline_paths.join_strings
    assert pipeline._module_name_from_src is pipeline_paths.module_name_from_src
    assert pipeline._module_root_from_src is pipeline_paths.module_root_from_src
    assert pipeline._resolve_module_src is pipeline_paths.resolve_module_src


def test_directory_listing_is_reused_only_while_the_directory_is_unchanged(
    tmp_path, monkeypatch
):
    import os
    import time

    import pytest

    directory = tmp_path / "pkg"
    directory.mkdir()
    (directory / "a.py").write_text("", encoding="utf-8")
    settled = time.time() - 60
    os.utime(directory, (settled, settled))
    listed: list[str] = []
    real_listdir = os.listdir

    def counting_listdir(path):
        listed.append(path)
        return real_listdir(path)

    monkeypatch.setattr(pipeline_paths.os, "listdir", counting_listdir)
    pipeline_paths._DIRECTORY_NAMES_CACHE.clear()

    assert pipeline_paths.directory_entry_names(str(directory)) == ("a.py",)
    assert pipeline_paths.directory_entry_names(str(directory)) == ("a.py",)
    assert len(listed) == 1

    # A new entry moves the directory mtime, so the next call lists again.
    (directory / "b.py").write_text("", encoding="utf-8")
    assert sorted(pipeline_paths.directory_entry_names(str(directory))) == [
        "a.py",
        "b.py",
    ]
    assert len(listed) == 2
    # Changed moments ago: a same-tick change could hide behind an equal
    # mtime, so the listing is not reused yet.
    pipeline_paths.directory_entry_names(str(directory))
    assert len(listed) == 3

    with pytest.raises(OSError):
        pipeline_paths.directory_entry_names(str(tmp_path / "missing"))
    assert str(tmp_path / "missing") not in pipeline_paths._DIRECTORY_NAMES_CACHE


def test_interpreter_builtin_module_wins_over_a_file_of_its_name(tmp_path):
    """CPython finds gc or time in the interpreter before it looks at sys.path."""
    for name in ("gc", "time", "helper"):
        (tmp_path / (name + ".py")).write_text("", encoding="utf-8")
    assert pipeline_paths.resolve_module_src(str(tmp_path), "gc") is None
    assert pipeline_paths.resolve_module_src(str(tmp_path), "time") is None
    assert pipeline_paths.resolve_module_src(str(tmp_path), "helper") == str(tmp_path / "helper.py")
    assert pipeline_paths.entry_module_name_from_src(str(tmp_path / "gc.py")) == "__main__"
    assert pipeline_paths.entry_module_name_from_src(str(tmp_path / "helper.py")) == "helper"

    stdlib = Path(pipeline.__file__).resolve().parents[2] / "stdlib"
    assert pipeline_paths.resolve_module_src(str(stdlib), "gc") == str(stdlib / "gc.py")
    assert pipeline_paths.entry_module_name_from_src(str(stdlib / "gc.py")) == "pcc.stdlib.gc"
