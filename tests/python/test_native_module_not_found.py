"""A module the native program cannot import raises ModuleNotFoundError.

CPython's import system raises ModuleNotFoundError, an ImportError subclass,
for a module it cannot find, from ``import`` and from ``from ... import``.
pcc's strict no-libpython import raised a plain ImportError, so ``except
ModuleNotFoundError`` missed it and ``type(exc).__name__`` differed.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest


PROGRAM = r'''
try:
    import _pcc_absent_provider
except ModuleNotFoundError as caught:
    print(type(caught).__name__, caught, isinstance(caught, ImportError))


def load():
    from _pcc_absent_provider import thing
    return thing


try:
    load()
except ImportError as caught:
    print(type(caught).__name__, caught, caught.name, caught.path)

import copy
import importlib

for name in ("_pcc_absent", "_pcc_absent.child.leaf", "importlib.absent", "importlib.absent.leaf",
             "copy.absent", "copy.absent.leaf"):
    try:
        __import__(name)
    except ImportError as caught:
        print(type(caught).__name__, caught, caught.name)
print(copy.__name__, importlib.__name__)
'''


@pytest.mark.integration
def test_missing_module_raises_module_not_found_error_on_five_collectors(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    source = tmp_path / "missing_module.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    assert expected.stdout.splitlines()[0] == (
        "ModuleNotFoundError No module named '_pcc_absent_provider' True"
    )
    binary = tmp_path / "missing_module"
    python_program_compiler(
        str(source), str(binary), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    for backend in (0,):
        environment = dict(os.environ, PCC_GC_BACKEND=str(backend))
        environment.pop("LC_ALL", None)
        ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, env=environment)
        assert ran.returncode == 0, f"GC{backend}: {ran.stdout}{ran.stderr}"
        assert ran.stdout == expected.stdout, f"GC{backend}: {ran.stdout}"


# The pkg_resources namespace idiom (protobuf's google/__init__.py): a method
# call on ``__import__`` of a module the program does not have.  The raise is
# unconditional, so codegen lowered the call on an unreachable NULL and
# refused it ("slot-call operand has no authoritative source").
DUNDER_IMPORT_PROGRAM = r'''
try:
    __import__('_pcc_absent_provider').declare_namespace(__name__)
except ImportError:
    print("no provider")
try:
    print(__import__('_pcc_absent_other').value)
except ModuleNotFoundError as error:
    print(type(error).__name__, error)
'''


def test_dunder_import_of_a_missing_module_as_a_receiver(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "dunder_import.py"
    source.write_text(DUNDER_IMPORT_PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.stdout == "no provider\nModuleNotFoundError No module named '_pcc_absent_other'\n"
    binary = tmp_path / "dunder_import"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, env=environment)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert ran.stdout == expected.stdout
