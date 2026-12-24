"""Which modules a program that imports unittest or unittest.mock links, and
that such a program runs without a host Python."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("module_name", ["unittest", "unittest.mock"])
def test_unittest_family_is_selected_by_recursive_stdlib_registry(module_name):
    from pcc.frontends.python import pipeline

    source = pipeline._locate_native_stdlib_module_source(module_name)
    assert source is not None
    if module_name == "unittest":
        assert Path(source).as_posix().endswith("/pcc/stdlib/unittest/__init__.py")
    else:
        assert Path(source).as_posix().endswith("/pcc/stdlib/unittest/mock.py")
    assert pipeline._classify_python_import(module_name) == "native_stdlib"
    assert module_name not in pipeline._NATIVE_BUILTIN_IMPORTS


def test_recursive_unittest_provider_admits_only_explicit_mock_sibling(tmp_path):
    from pcc.frontends.python import pipeline

    package_only = tmp_path / "package_only.py"
    package_only.write_text("import unittest\n", encoding="utf-8")
    only_sources, only_seed_modules = pipeline._collect_relative_module_closure(
        str(package_only)
    )
    _only_sources, only_modules = pipeline._collect_multi_source_relative_closure(
        only_sources,
        only_seed_modules,
        recursive_stdlib=True,
    )
    assert "unittest" in only_modules
    assert "unittest.mock" not in only_modules

    entry = tmp_path / "entry.py"
    entry.write_text(
        "import unittest\nfrom unittest import mock\n",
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
    assert "unittest" in modules
    assert "unittest.mock" in modules


@pytest.mark.integration
def test_unittest_and_mock_match_cpython_without_a_host_python(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    source = '''\
import unittest
from unittest import mock

class Target:
    def __init__(self):
        self.value = "original"

    def work(self, value):
        return "work-" + value

case = unittest.TestCase()
case.assertEqual({"value": [1, 2]}, {"value": [1, 2]})
case.assertTrue("meson")
case.assertIn("son", "meson")
case.assertRegex("meson-42", r"meson-\\d+")
with case.assertRaises(ValueError) as raised:
    raise ValueError("owned-error")
print("assertions", str(raised.exception))

@unittest.skipIf(False, "not skipped")
def kept():
    return "kept"
print("skip-false", kept())

explicit = mock.Mock(return_value="result", label="configured")
print("mock-call", explicit(3, flag=True), explicit.label)
print(
    "mock-record",
    explicit.called,
    explicit.call_count,
    explicit.call_args[0][0],
    explicit.call_args[1]["flag"],
)
explicit.assert_called_once_with(3, flag=True)

target = Target()
with mock.patch.object(target, "value", "patched"):
    print("patch-object-inside", target.value)
print("patch-object-after", target.value)

with mock.patch.object(target, "work") as replacement:
    replacement.return_value = "mocked"
    print("patch-default", target.work("input"), replacement.call_count)
print("patch-method-after", target.work("input"))

values = {"kept": "old", "removed": "value"}
with mock.patch.dict(values, {"only": "new"}, clear=True):
    print("patch-dict-inside", sorted(values.items()))
print("patch-dict-after", sorted(values.items()))

child = mock.Mock()
print("mock-default", child() is child.return_value, child.one.two is child.one.two)
stack = mock.MagicMock()
stack.__len__.return_value = 3
print("magic", len(stack), mock.sentinel.dynamic)
'''
    src = tmp_path / "unittest_probe.py"
    src.write_text(source, encoding="utf-8")
    executable = tmp_path / "unittest_probe"
    python_program_compiler(str(src), str(executable), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    env = os.environ.copy()
    env.pop("LC_ALL", None)

    no_host_env = env.copy()
    no_host_env["PCC_HOST_PYTHON"] = "/usr/bin/false"
    no_host_env["PATH"] = str(tmp_path / "no-host-python")
    actual = subprocess.run(
        [str(executable)],
        text=True,
        capture_output=True,
        timeout=120,
        env=no_host_env,
    )
    assert actual.returncode == 0, actual.stdout + actual.stderr

    expected = subprocess.run(
        [sys.executable, str(src)],
        text=True,
        capture_output=True,
        timeout=120,
        env=env,
    )
    assert expected.returncode == 0, expected.stdout + expected.stderr
    assert actual.stdout == expected.stdout
