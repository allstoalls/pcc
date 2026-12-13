"""Lazy provider discovery must not import unrelated host packages."""

import sys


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
