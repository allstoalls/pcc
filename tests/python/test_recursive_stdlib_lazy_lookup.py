"""Lazy provider discovery must not import unrelated host packages."""

import sys

import pytest


def test_lazy_lookup_does_not_execute_host_package(tmp_path, monkeypatch):
    from pcc.frontends.python import pipeline_dependency_closure as closure

    package = tmp_path / "unrelated_lazy_dependency"
    package.mkdir()
    marker = tmp_path / "imported"
    (package / "__init__.py").write_text(
        f"open({str(marker)!r}, 'w').write('imported')\n", encoding="utf-8"
    )
    (package / "child.py").write_text("VALUE = 42\n", encoding="utf-8")
    source = tmp_path / "application.py"
    source.write_text(
        "def optional_feature():\n"
        "    import unrelated_lazy_dependency.child\n"
        "    return unrelated_lazy_dependency.child.VALUE\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PCC_HOST_PYTHON", sys.executable)
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    sources = [str(source)]
    modules = ["application"]
    closure._expand_recursive_stdlib(sources, modules, {"application": str(source)})

    assert not marker.exists(), "native-only discovery executed a host package"
    assert sources == [str(source)]
    assert modules == ["application"]


def test_folded_guard_alone_needs_no_live_sys_provider(tmp_path):
    from pcc.frontends.python import pipeline_dependency_closure as closure

    source = tmp_path / "consumer.py"
    for alias in ("sys", "system", "_sys"):
        binding = "import sys" if alias == "sys" else "import sys as " + alias
        prefix = ("def check():\n    " + binding + "\n"
                  "    if " + alias + ".implementation.name != 'pcc':\n"
                  "        return None\n")
        for extra, needs_provider in (
            ("return True", False),
            ("return hasattr(" + alias + ", 'last_exc')", True),
            ("return f'{" + alias + "}'", True),
            ("import sys as other\n    return other", True),
        ):
            source.write_text(prefix + "    " + extra + "\n")
            for expand in (closure._expand_recursive_stdlib,
                           closure._expand_required_native_builtin_providers):
                modules = ["consumer"]
                expand([str(source)], modules, {"consumer": str(source)})
                assert ("sys" in modules) == needs_provider, (alias, extra, modules)


@pytest.mark.parametrize("source,needed", [
    ("import re\n", {"re", "re._compiler", "re._parser", "re._constants", "re._casefix"}),
    ("from urllib.parse import quote\n", {"urllib", "urllib.parse"}),
    ("def late():\n    import importlib.util\n",
     {"importlib", "importlib.util", "importlib.machinery"}),
])
def test_shallow_closure_holds_every_module_a_provider_needs(tmp_path, source, needed):
    from pcc.frontends.python import pipeline_dependency_closure as closure

    path = tmp_path / "consumer.py"
    path.write_text(source)
    shallow = ["consumer"]
    closure._expand_required_native_builtin_providers(
        [str(path)], shallow, {"consumer": str(path)})
    assert needed <= set(shallow) and len(shallow) == len(set(shallow))
    recursive = ["consumer"]
    closure._expand_recursive_stdlib([str(path)], recursive, {"consumer": str(path)})
    assert set(shallow) == set(recursive)


@pytest.mark.parametrize("entry_first", [True, False])
def test_only_the_entry_directory_shadows_stdlib(tmp_path, entry_first):
    from pcc.frontends.python import pipeline_dependency_closure as closure

    package = tmp_path / "library"
    package.mkdir()
    (package / "types.py").write_text("LOCAL = True\n")
    member = package / "member.py"
    member.write_text("import types\n")
    entry = tmp_path / "application.py"
    entry.write_text("import library.member\n")
    listed = [(str(member), "library.member"), (str(entry), "application")]
    if entry_first:
        listed.reverse()

    def types_source(entry_module):
        sources, modules = closure._prepare_multi_source_compile_closure(
            [path for path, _name in listed], [name for _path, name in listed],
            recursive_stdlib=False, ir_scaffold_mode="on", entry_module=entry_module)
        return sources[modules.index("types")]

    assert closure._native_stdlib_root_for_path(types_source("application")) is not None
    # A member run as the program does search its own directory first.
    assert types_source("library.member") == str(package / "types.py")


@pytest.mark.parametrize("library_first", [False, True])
def test_a_listed_package_finds_its_own_modules_beside_another_root(tmp_path, library_first):
    from pcc.frontends.python import pipeline_dependency_closure as closure

    package = tmp_path / "library" / "parts"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "shared.py").write_text("VALUE = 1\n")
    member = package / "member.py"
    member.write_text("from parts.shared import VALUE\n")
    (tmp_path / "program").mkdir()
    entry = tmp_path / "program" / "application.py"
    entry.write_text("from parts.member import VALUE\n")
    listed = [(str(entry), "application"), (str(member), "parts.member")]
    if library_first:
        listed.reverse()

    sources, modules = closure._prepare_multi_source_compile_closure(
        [path for path, _name in listed], [name for _path, name in listed],
        recursive_stdlib=False, ir_scaffold_mode="on", entry_module="application")
    assert sources[modules.index("parts.shared")] == str(package / "shared.py")
