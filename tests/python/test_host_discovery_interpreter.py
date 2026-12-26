"""pcc0 and pcc1 discover the same sources without an interpreter probe."""

from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from pcc.frontends.python import pipeline_dependency_closure as closure


@pytest.mark.parametrize("interpreter", ["cpython", "pcc"])
@pytest.mark.parametrize("legacy", [None, "0", "1"])
def test_discovery_never_borrows_an_interpreter(tmp_path, monkeypatch, interpreter, legacy):
    """No host process or package initializer may run, even with stale settings."""
    project = tmp_path / "project"
    project.mkdir()
    outside = tmp_path / "host"
    package = outside / "host_only"
    package.mkdir(parents=True)
    marker = tmp_path / "imported"
    (package / "__init__.py").write_text(f"open({str(marker)!r}, 'w').close()\n")
    (package / "child.py").write_text("VALUE = 7\n")
    monkeypatch.syspath_prepend(str(outside))
    monkeypatch.setenv("PYTHONPATH", str(outside))
    monkeypatch.setenv("PCC_HOST_PYTHON", str(outside / "python"))
    if legacy is None:
        monkeypatch.delenv("PCC_OWNED_STDLIB_ONLY", raising=False)
    else:
        monkeypatch.setenv("PCC_OWNED_STDLIB_ONLY", legacy)
    if interpreter == "pcc":
        monkeypatch.setattr(closure, "sys", SimpleNamespace(
            implementation=SimpleNamespace(name="pcc"), argv=[str(project / "pcc1")],
        ))

    def reject_probe(*args, **kwargs):
        pytest.fail(f"source discovery started a subprocess {args!r}")

    monkeypatch.setattr(subprocess, "Popen", reject_probe)
    entry = project / "app.py"
    entry.write_text("import string\nimport host_only.child\nimport turtledemo\n")
    sources, modules = closure._collect_multi_source_relative_closure(
        [str(entry)], ["app"], recursive_stdlib=True,
    )
    assert "host_only" not in modules and "host_only.child" not in modules
    assert "turtledemo" not in modules
    assert not marker.exists()
    assert all(outside not in Path(path).parents for path in sources)
    library = Path(__file__).resolve().parents[2] / "pcc" / "stdlib"
    assert Path(sources[modules.index("string")]) == library / "string" / "__init__.py"
    for name, suffix in (("json", "json/__init__.py"), ("urllib.parse", "urllib/parse.py")):
        assert closure._locate_native_stdlib_module_source(name) == str(library / suffix)


@pytest.mark.parametrize("local", [False, True])
def test_explicit_package_sites_and_project_sources_are_still_importable(tmp_path, monkeypatch, local):
    project = tmp_path / "project"
    site = tmp_path / "installed"
    project.mkdir()
    site.mkdir()
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(site))
    (site / "userlib.py").write_text("VALUE = 1\n")
    if local:
        (project / "userlib.py").write_text("VALUE = 2\n")
    entry = project / "app.py"
    entry.write_text("import userlib\nprint(userlib.VALUE)\n")
    sources, modules = closure._collect_multi_source_relative_closure(
        [str(entry)], ["app"], recursive_stdlib=True,
    )
    assert modules.count("userlib") == 1
    assert Path(sources[modules.index("userlib")]) == (project if local else site) / "userlib.py"
    assert closure._locate_native_stdlib_module_source("userlib") is None


def test_bootstrap_does_not_need_a_discovery_switch(monkeypatch):
    from scripts import bootstrap, bootstrap_platform

    monkeypatch.delenv("PCC_OWNED_STDLIB_ONLY", raising=False)
    options = bootstrap.Options({})
    for stage in (1, 2, 3):
        assert "PCC_OWNED_STDLIB_ONLY" not in bootstrap.stage_environment(stage, options)
    assert "PCC_OWNED_STDLIB_ONLY" not in bootstrap_platform._stage_environment("0")


def test_missing_import_raises_only_where_executed(
    tmp_path, monkeypatch, python_program_compiler, pcc_runtime_archive,
):
    """An optional import can handle a missing dependency. A required one fails."""
    import os

    project = tmp_path / "project"
    project.mkdir()
    host = tmp_path / "host"
    host.mkdir()
    (host / "only_on_pythonpath.py").write_text("VALUE = 3\n")
    monkeypatch.setenv("PYTHONPATH", str(host) + os.pathsep + os.environ.get("PYTHONPATH", ""))
    (project / "local_module.py").write_text("VALUE = 42\n")
    entry = project / "app.py"
    entry.write_text(
        "import local_module\n"
        "def optional():\n"
        "    try:\n"
        "        import only_on_pythonpath\n"
        "    except ModuleNotFoundError as exc:\n"
        "        print(exc)\n"
        "optional()\n"
        "print(local_module.VALUE)\n"
        "import only_on_pythonpath\n"
        "print('unreachable')\n"
    )
    binary = project / ("app.exe" if os.name == "nt" else "app")
    python_program_compiler(
        str(entry), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive),
    )
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=20)
    assert ran.returncode != 0
    assert ran.stdout == "No module named 'only_on_pythonpath'\n42\n", ran
    assert "ModuleNotFoundError: No module named 'only_on_pythonpath'" in ran.stderr
