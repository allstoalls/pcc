"""Which modules a program that uses importlib links.

The library files are CPython's own (test_native_library_ports.py compares
them with their digests, and compiled programs that use them with CPython).
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    "module_name",
    ["importlib", "importlib.metadata", "importlib.resources", "importlib.machinery", "importlib.util"],
)
def test_importlib_family_is_selected_by_recursive_stdlib_registry(module_name):
    from pcc.frontends.python import pipeline

    source = pipeline._locate_native_stdlib_module_source(module_name)
    assert source is not None
    expected = module_name.replace(".", "/")
    if module_name in ("importlib", "importlib.metadata", "importlib.resources"):
        expected += "/__init__"
    assert Path(source).as_posix().endswith("/pcc/stdlib/" + expected + ".py")
    assert pipeline._classify_python_import(module_name) == "native_stdlib"
    assert "importlib" not in pipeline._NATIVE_BUILTIN_IMPORTS


def test_recursive_provider_adds_package_parents_and_relative_siblings(tmp_path):
    from pcc.frontends.python import pipeline

    resource_package = tmp_path / "resource_pkg"
    resource_package.mkdir()
    (resource_package / "__init__.py").write_text("", encoding="utf-8")
    entry = tmp_path / "entry.py"
    entry.write_text(
        "import importlib.util\n"
        "import importlib.resources\n"
        "payload = importlib.resources.files('resource_pkg') / 'payload.txt'\n",
        encoding="utf-8",
    )
    seed_sources, seed_modules = pipeline._collect_relative_module_closure(
        str(entry)
    )
    _sources, modules = pipeline._collect_multi_source_relative_closure(
        seed_sources,
        seed_modules,
        recursive_stdlib=True,
    )
    assert "importlib" in modules
    assert "importlib.util" in modules
    assert "importlib.machinery" in modules
    assert "importlib.resources" in modules
    assert "resource_pkg" in modules


def test_shallow_multi_closure_admits_direct_owned_providers_only(tmp_path):
    """A shallow build links directly named providers, not an unrequested tree.

    Every unconditional import below names a runtime dependency. Optional,
    unrequested standard-library providers stay outside the shallow closure.
    """
    from pcc.frontends.python import pipeline

    entry = tmp_path / "entry.py"
    entry.write_text(
        "import importlib\nimport hashlib\nimport keyword\n",
        encoding="utf-8",
    )
    _sources, modules = pipeline._prepare_multi_source_compile_closure(
        [str(entry)],
        ["entry"],
        recursive_stdlib=False,
        ir_scaffold_mode="on",
    )
    assert "importlib" in modules
    assert "hashlib" in modules
    assert "keyword" in modules
    assert "calendar" not in modules


def test_resource_literal_in_dependency_function_is_a_finite_closure_edge(tmp_path):
    from pcc.frontends.python import pipeline

    resource_package = tmp_path / "resource_pkg"
    resource_package.mkdir()
    (resource_package / "__init__.py").write_text("", encoding="utf-8")
    helper = tmp_path / "helper.py"
    helper.write_text(
        "import importlib.resources\n"
        "def payload():\n"
        "    return importlib.resources.files(\n"
        "        # A build tool commonly keeps the anchor on the next line.\n"
        "        'resource_pkg'\n"
        "    ) / 'payload.txt'\n",
        encoding="utf-8",
    )
    entry = tmp_path / "entry.py"
    entry.write_text("import helper\n", encoding="utf-8")

    seed_sources, seed_modules = pipeline._collect_relative_module_closure(
        str(entry)
    )
    _sources, modules = pipeline._collect_multi_source_relative_closure(
        seed_sources,
        seed_modules,
        recursive_stdlib=True,
    )
    assert "resource_pkg" in modules


def test_unaliased_dotted_native_import_keeps_top_level_package_binding():
    lowering_source = (
        Path(__file__).absolute().parents[2]
        / "pcc" / "frontends" / "python"
        / "codegen"
        / "import_lowering.py"
    ).read_text(encoding="utf-8")
    # 6e1b86034 moved the membership test behind the program-wide export
    # predicate; the top-level package binding is unchanged.
    assert "if self._native_export_module_in_program(top_module):" in lowering_source
    assert "alias_module = top_module" in lowering_source


def test_compiled_registry_rejects_unknown_names_instead_of_empty_modules():
    repo_root = Path(__file__).absolute().parents[2]
    runtime_mirror = (
        repo_root
        / "pcc" / "runtime"
        / "py"
        / "py_compiled_module_runtime.py"
    ).read_text(encoding="utf-8")
    assert "if not _compiled_module_has_init(name):" in runtime_mirror
    capi_mirror = (
        repo_root
        / "pcc" / "runtime"
        / "py"
        / "py_capi_import_runtime.py"
    ).read_text(encoding="utf-8")
    assert "strlen(cname) != py_str_byte_len(name)" in capi_mirror


@pytest.mark.integration
def test_importlib_resources_and_linked_dynamic_import_match_no_libpython(
    tmp_path,
):
    package = tmp_path / "compiled_resource_pkg"
    package.mkdir()
    (package / "__init__.py").write_text("ROOT_VALUE = 11\n", encoding="utf-8")
    (package / "child.py").write_text(
        "VALUE = 29\nPACKAGE = __package__\nFILE = __file__\n",
        encoding="utf-8",
    )
    (package / "payload.txt").write_text("compiled resource\n", encoding="utf-8")

    source = '''\
import importlib
import importlib.resources
from importlib.machinery import EXTENSION_SUFFIXES, SOURCE_SUFFIXES
from importlib.util import resolve_name
import compiled_resource_pkg
import compiled_resource_pkg.child

module_name = "compiled_resource_pkg." + "child"
child = importlib.import_module(module_name)
resource = importlib.resources.files("compiled_resource_pkg").joinpath("payload.txt")
print("dynamic", child.VALUE, child.__name__)
print("identity", child.PACKAGE, child.__package__, child.FILE == child.__file__)
print("resource", resource.read_text(encoding="utf-8").strip())
print("binary", resource.read_bytes() == b"compiled resource\\n")
with importlib.resources.as_file(resource) as materialized:
    print("materialized", str(materialized).endswith("/compiled_resource_pkg/payload.txt"))
with importlib.resources.path("compiled_resource_pkg", "payload.txt") as legacy:
    print("legacy", str(legacy).endswith("/compiled_resource_pkg/payload.txt"))
print("relative", resolve_name(".child", "compiled_resource_pkg"))
print("suffixes", ".py" in SOURCE_SUFFIXES, len(EXTENSION_SUFFIXES) > 0)
try:
    importlib.import_module("pcc_importlib_deliberately_unlinked")
except ModuleNotFoundError:
    print("missing", True)
'''
    src = tmp_path / "importlib_probe.py"
    src.write_text(source, encoding="utf-8")
    executable = tmp_path / "importlib_probe"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env.pop("PCC_RUNTIME_CC", None)

    build = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(src),
            "-o",
            str(executable),
        ],
        text=True,
        capture_output=True,
        timeout=900,
        env=env,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    assert "PCC-PY-COMPILE-001" not in build.stdout + build.stderr

    run_env = env.copy()
    run_env["PCC_HOST_PYTHON"] = "/usr/bin/false"
    run_env["PATH"] = str(tmp_path / "no-host-python")
    actual = subprocess.run(
        [str(executable)],
        text=True,
        capture_output=True,
        timeout=120,
        env=run_env,
    )
    expected = subprocess.run(
        [sys.executable, str(src)],
        text=True,
        capture_output=True,
        timeout=120,
        env=env,
    )
    assert actual.returncode == 0, actual.stdout + actual.stderr
    assert expected.returncode == 0, expected.stdout + expected.stderr
    assert actual.stdout == expected.stdout
