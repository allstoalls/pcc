"""Installed-package discovery contracts behind the pipeline facade."""

from __future__ import annotations

from pcc.frontends.python import pipeline
from pcc.frontends.python import pipeline_packages
from pcc.frontends.python.pipeline_dependency_closure import _collect_relative_module_closure


def test_editable_site_paths_enter_the_program_closure(tmp_path, monkeypatch):
    """site.addsitedir path lines, without running host initialization code."""
    site = tmp_path / "site-packages"
    site.mkdir()
    app = tmp_path / "app"
    app.mkdir()
    entry = app / "main.py"
    entry.write_text("from helper.core import answer\nprint(answer())\n")
    for name in ("first", "second"):
        package = tmp_path / name / "helper"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("")
        (package / "core.py").write_text("def answer(): return 42\n")
    (site / "b.pth").write_text(str(tmp_path / "second") + "\n")
    (site / "a.pth").write_text(
        "# paths only\n\nimport sys; sys.exit(9)\n../missing\n../first\n../first\n"
    )
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(site))
    paths, modules = _collect_relative_module_closure(
        str(entry), recurse_same_package_absolute=True
    )
    assert dict(zip(modules, paths))["helper.core"] == str(tmp_path / "first/helper/core.py")
    assert pipeline_packages.package_site_roots().count(str(tmp_path / "first")) == 1
    (site / "a.pth").write_text("")
    assert pipeline_packages.resolve_module_src_for_import(str(app), "helper.core") == str(
        tmp_path / "second/helper/core.py"
    )


def test_module_entry_and_imports_use_the_same_static_site_paths(tmp_path, monkeypatch):
    """Python site path configuration files and -m execution of a package."""
    from pcc.driver import cli_bootstrap

    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    site = tmp_path / "dist-packages"
    site.mkdir()
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(site))
    (site / ".hidden.pth").write_text("../wrong\n")
    (site / "source.pth").write_text(
        "\ufeff../first\nimport sys; sys.exit(7)\n../second\n", encoding="utf-8",
    )
    for name in ("wrong", "first", "second"):
        package = tmp_path / name / "editable_example"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("")
        (package / "__main__.py").write_text("print(42)\n")
    for name in ("first", "second"):
        expected = str(tmp_path / name / "editable_example/__main__.py")
        assert cli_bootstrap._find_module_entry_source("editable_example") == (expected, None)
        assert pipeline_packages.resolve_module_src_for_import(
            str(work), "editable_example.__main__"
        ) == expected
        (site / "source.pth").write_text("../second\n")


def test_static_site_paths_participate_in_program_reuse(tmp_path):
    """Changing an editable dependency or its precedence invalidates an executable."""
    from pcc.driver.cli_shared_paths import run_cache_identity

    site = tmp_path / "site-packages"
    site.mkdir()
    entry = tmp_path / "main.py"
    entry.write_text("import thing\nprint(thing.value)\n")
    for name in ("a", "b"):
        dep = tmp_path / name
        dep.mkdir()
        (dep / "thing.py").write_text("value = 1\n")
    link = site / "project.pth"
    link.write_text("../a\n../b\n")

    def key():
        return run_cache_identity(str(entry), [str(site), str(entry)], "", "", False, "auto", "self")

    first = key()
    (tmp_path / "a/thing.py").write_text("value = 23\n")
    second = key()
    assert second != first
    link.write_text("../b\n../a\n")
    assert key() != second


def test_native_extension_abi_names_are_classified_without_package_rules():
    assert pipeline_packages.native_extension_name_uses_cpython_abi(
        "module.cpython-313-darwin.so"
    )
    assert pipeline_packages.native_extension_name_uses_cpython_abi(
        "module.abi3.so"
    )
    assert not pipeline_packages.native_extension_name_uses_cpython_abi(
        "module.pcc-native.so"
    )


def test_package_root_diagnostic_finds_nested_cpython_extension(tmp_path):
    package = tmp_path / "pkg"
    nested = package / "nested"
    nested.mkdir(parents=True)
    extension = nested / "native.cpython-313-darwin.so"
    extension.write_bytes(b"artifact")

    assert pipeline_packages.package_root_no_libpython_diagnostic(str(package)) == (
        "PCC-PKG-004",
        str(extension),
    )


def test_pipeline_facade_reexports_package_discovery_helpers():
    assert pipeline._package_site_roots is pipeline_packages.package_site_roots
    assert (
        pipeline._resolve_pcc_native_extension_path
        is pipeline_packages.resolve_pcc_native_extension_path
    )
    assert (
        pipeline._package_root_no_libpython_diagnostic
        is pipeline_packages.package_root_no_libpython_diagnostic
    )


def test_native_extension_lookup_takes_first_sorted_candidate_file(
    tmp_path, monkeypatch
):
    site = tmp_path / "site"
    package = site / "pkg"
    package.mkdir(parents=True)
    # Sorted candidates: a directory named like an artifact, a CPython-ABI
    # build, then the pcc-native file that must win; unrelated names and a
    # later candidate are ignored.
    (package / "mod.a.so").mkdir()
    (package / "mod.b.cpython-313-darwin.so").write_bytes(b"cpython")
    (package / "mod.c.so").write_bytes(b"native")
    (package / "mod.d.so").write_bytes(b"later")
    (package / "module.so").write_bytes(b"other module")
    (package / "mod.txt").write_bytes(b"not an extension")
    monkeypatch.setattr(
        pipeline_packages, "package_site_roots", lambda: [str(site)]
    )

    assert pipeline_packages.resolve_pcc_native_extension_path("pkg.mod") == str(
        package / "mod.c.so"
    )
