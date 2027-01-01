"""Compiler version decisions and runtime introspection share one target."""

import importlib
import os
from pathlib import Path
import re
import subprocess
import sys as host_sys

import pytest

from pcc.driver import python_target
from pcc.frontends.python.codegen.control_flow_lowering import ControlFlowLoweringMixin
from pcc.frontends.python.codegen.native_system import NativeSystemLoweringMixin
from pcc.frontends.python.parser import parse
import tests.python.pcc_sys_port  # noqa: F401  before pcc's sys
from tests.python.python_target_canary import PYTHON_TARGET_SOURCE, PYTHON_TARGET_STDOUT

platform, sys, sysconfig = (importlib.import_module("pcc.stdlib." + name) for name in ("platform", "sys", "sysconfig"))


def test_extension_version_matches_python_target():
    root = Path(__file__).resolve().parents[2] / "pcc"
    header = (root / "include/python/Python.h").read_text()
    macros = dict(re.findall(r"^#define (PY_\w+) (\S+)$", header, re.M))
    target = python_target.PYTHON_TARGET_VERSION_INFO
    assert tuple(int(macros[f"PY_{part}_VERSION"]) for part in ("MAJOR", "MINOR", "MICRO")) == target
    assert macros["PY_VERSION"] == f'"{python_target.PYTHON_TARGET_FULL_VERSION}"'
    runtime = (root / "runtime/py/py_capi_import_runtime.py").read_text()
    version = int(re.search(r"^_CAPI_VERSION = (\w+)", runtime, re.M)[1], 0)
    assert version == sys.hexversion
    stable = (root / "runtime/py/py_capi_stable_runtime.py").read_text()
    assert f'return cstr("{python_target.PYTHON_RUNTIME_VERSION}")' in stable


class VersionEmitter(NativeSystemLoweringMixin):
    def __init__(self):
        self.builder = self
        self.owned_values = []
        self.runtime = {
            name: name
            for name in ("py_tuple_new", "py_tuple_set_item", "py_int_from_i64")
        }

    def _note_owned_object_value(self, value):
        self.owned_values.append(value)

    def _emit_str_literal(self, value):
        return value

    def _fresh(self, name):
        return name

    def call(self, function, args, **kwargs):
        def integer(value):
            return value.value if hasattr(value, "value") else value.constant

        if function == "py_tuple_new":
            return [None] * integer(args[0])
        if function == "py_int_from_i64":
            return integer(args[0])
        assert function == "py_tuple_set_item"
        args[0][integer(args[1])] = args[2]


class VersionFolder(ControlFlowLoweringMixin):
    def _native_builtin_module_for_name(self, name):
        return "sys" if name == "sys" else ""


@pytest.mark.parametrize("args, verbose", [
    (["-V"], False), (["--version"], False), (["-V", "missing.py", "-V"], False),
    (["-VV"], True), (["-V", "--version"], True), (["--version", "--version"], True),
])
def test_compiler_version_matches_the_distribution(args, verbose, capfd):
    from pathlib import Path
    import tomllib
    from pcc.driver import cli_bootstrap, cli_core

    project = Path(__file__).resolve().parents[2] / "pyproject.toml"
    version = tomllib.loads(project.read_text())["project"]["version"]
    expected = "pcc " + version
    if verbose:
        expected += " (Python target " + python_target.PYTHON_TARGET_FULL_VERSION + ")"
    expected += "\n"
    for driver in (cli_bootstrap.bootstrap_cli_main, cli_core.cli_main):
        assert driver(args) == 0
        assert capfd.readouterr() == (expected, "")


@pytest.mark.parametrize("args", [
    ["app.py", "--version"], ["-c", "pass", "-V"], ["-m", "pkg", "--version"],
    ["--", "-V"], ["-Vx"], ["-V", "--unknown"],
])
def test_version_request_does_not_swallow_other_options(args):
    from pcc.driver.cli_contract import version_request

    assert version_request(args) == 0


def test_version_literals_emission_and_provider_agree():
    target = (3, 15, 3)
    assert python_target.PYTHON_TARGET_VERSION_INFO == target
    assert (
        python_target.PYTHON_TARGET_MAJOR,
        python_target.PYTHON_TARGET_MINOR,
        python_target.PYTHON_TARGET_MICRO,
    ) == target
    assert python_target.PYTHON_TARGET_VERSION == "3.15"
    assert python_target.PYTHON_TARGET_FULL_VERSION == "3.15.3"
    assert python_target.PYTHON_TARGET_VERSION_PARTS == ("3", "15", "3")
    emitter = VersionEmitter()
    assert tuple(emitter._emit_sys_version_info_tuple()) == target + ("final", 0)
    assert (
        tuple(
            emitter._emit_sys_version_info_attr(name)
            for name in ("major", "minor", "micro")
        )
        == target
    )
    assert tuple(emitter.owned_values) == target
    assert tuple(sys.version_info) == target + ("final", 0)
    assert (
        sys.version_info.major,
        sys.version_info.minor,
        sys.version_info.micro,
    ) == target
    assert sys.version == "3.15.3 (pcc self-host) [pcc]"
    assert platform.python_version() == "3.15.3"
    assert platform.python_version_tuple() == ("3", "15", "3")


@pytest.mark.parametrize(
    "condition, expected",
    [
        ("sys.version_info >= (3, 15)", True),
        ("sys.version_info < (3, 15)", False),
        ("sys.version_info >= (3, 16)", False),
        ("sys.version_info == (3, 15, 3)", False),
        ("sys.version_info != (3, 15, 3)", True),
        ("sys.version_info > (3, 15, 3)", True),
        ("sys.version_info <= (3, 15, 3)", False),
        ("sys.version_info < (3, 15, 4)", True),
        ("sys.version_info < (3, 15, 3, 0)", None),
    ],
)
def test_version_branch_folding_agrees_with_runtime_tuple(condition, expected):
    module = parse(
        "import sys\nif " + condition + ":\n    pass\n", "version_contract.py"
    )
    assert VersionFolder()._static_bool_condition(module.body[1].cond) is expected


@pytest.mark.parametrize("package_target", [None, "3.11"])
def test_runtime_sysconfig_version_is_independent_of_package_selection(
    monkeypatch, package_target
):
    monkeypatch.setattr(sysconfig, "sys", sys)
    monkeypatch.setattr(sysconfig, "_CONFIG_VARS", None)
    monkeypatch.delenv("PCC_PACKAGE_TARGET_PYTHON", raising=False)
    if package_target is not None:
        monkeypatch.setenv("PCC_PACKAGE_TARGET_PYTHON", package_target)
    assert sysconfig.get_python_version() == "3.15"
    assert sysconfig.get_config_var("VERSION") == "3.15"
    assert sysconfig.get_config_var("py_version") == "3.15.3"
    assert tuple(sys.version_info) == (3, 15, 3, "final", 0)


@pytest.mark.parametrize("expansion", ["required", "recursive"])
def test_provider_closure_admits_target_constants_only(
    tmp_path, monkeypatch, expansion
):
    from pcc.frontends.python import pipeline_dependency_closure as closure

    source = tmp_path / "consumer.py"
    source.write_text(
        "from pcc.driver.python_target import PYTHON_TARGET_VERSION_PARTS\n"
        "from pcc.driver.cli_core import cli_main\n"
    )
    sources = [str(source)]
    modules = ["consumer"]
    seen = {"consumer": str(source)}
    monkeypatch.setattr(closure, "_locate_native_stdlib_module_source", lambda name: None)
    if expansion == "required":
        closure._expand_required_native_builtin_providers(sources, modules, seen)
    else:
        closure._expand_recursive_stdlib(sources, modules, seen)
    assert "pcc.driver.python_target" in modules
    assert "pcc.driver.cli_core" not in modules
    assert seen["pcc.driver.python_target"] == python_target.__file__


def test_host_pcc_emits_native_python_target_contract_with_c_runtime(
    tmp_path, pcc_runtime_archive
):
    from pcc.frontends.python.pipeline import compile_python

    # This is the cheap host->native semantic gate; fresh pcc1/runtime ownership
    # and bootstrap are separate release gates using the identical program.
    source = tmp_path / "semantic_target.py"
    output = tmp_path / "semantic_target"
    source.write_text(PYTHON_TARGET_SOURCE)
    compile_python(
        str(source),
        str(output),
        backend="self",
        ir_scaffold_mode="on",
        recursive_stdlib=True,
        runtime_archive=str(pcc_runtime_archive),
    )
    environment = os.environ.copy()
    environment["PCC_HOST_PYTHON"] = "/usr/bin/false"
    environment["PCC_PACKAGE_TARGET_PYTHON"] = "3.11"
    result = subprocess.run(
        [str(output)], capture_output=True, text=True, timeout=20, env=environment
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == PYTHON_TARGET_STDOUT
