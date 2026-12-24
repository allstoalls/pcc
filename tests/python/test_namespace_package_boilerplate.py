"""Namespace-package boilerplate and literal ``__import__`` of compiled modules.

protobuf's google/__init__.py is the pkg_resources/pkgutil idiom:

    try:
      __import__('pkg_resources').declare_namespace(__name__)
    except ImportError:
      __path__ = __import__('pkgutil').extend_path(__path__, __name__)

Four gaps stopped it under pcc:

* dependency discovery read only import statements, so the literal
  ``__import__('pkgutil')`` left pkgutil out of the program;
* CPython's pkgutil does not compile (``simplegeneric`` decorators), so pcc
  owns a subset with ``extend_path``;
* a package had no ``__path__``;
* a literal one-argument ``__import__`` of a compiled module was a
  compile-time shortcut: as a value it was the module's name (a str), and
  ``__import__('m').f()`` skipped the module's initializer.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.pipeline_dependency_closure import (
    _source_absolute_import_discovery_pair,
)
from pcc.frontends.python.py_lift import parse_and_lift


BOILERPLATE = """try:
  __import__('_pcc_absent_pkg_resources').declare_namespace(__name__)
except ImportError:
  __path__ = __import__('pkgutil').extend_path(__path__, __name__)

VALUE = 7
"""

MAIN = """import json

import nsdemo

print(nsdemo.VALUE, type(nsdemo.__path__).__name__, len(nsdemo.__path__))
print(nsdemo.__path__[0].endswith("nsdemo"))
print(__import__("json").dumps([1]))
module = __import__("json")
print(module.dumps([2]), module is json)
"""


def test_literal_dunder_import_is_a_discovered_dependency():
    source = (
        "x = __import__('json')\n"
        "y = __import__(\"a.b\", fromlist=['c'])\n"
        "z = __import__(name)\n"
        "s = \"__import__('in_a_string')\"  # __import__('in_a_comment')\n"
        "def f():\n"
        "    return __import__('lazy_mod')\n"
        "w = __import__( 'os.path' ).sep\n"
    )
    eager, lazy = _source_absolute_import_discovery_pair(source)
    assert eager == ["json", "a.b", "os.path"]
    # A computed name can be that of builtins, which every program has.
    assert lazy == ["builtins", "json", "a.b", "lazy_mod", "os.path"]


def test_package_that_names_path_binds_it_first(tmp_path: Path):
    init = tmp_path / "pkg" / "__init__.py"
    init.parent.mkdir()
    module = parse_and_lift(
        '"""Doc."""\nfrom __future__ import annotations\n' + BOILERPLATE, str(init), "pkg",
    )
    binding = module.body[2]
    assert isinstance(module.body[1], pa.ImportFrom)
    assert isinstance(binding, pa.Assign)
    assert binding.targets[0].ident == "__path__"
    assert [item.value for item in binding.value.elems] == [str(init.parent)]
    # A package that never names __path__, and a plain module, are unchanged.
    assert len(parse_and_lift("VALUE = 7\n", str(init), "pkg").body) == 1
    assert len(parse_and_lift(BOILERPLATE, str(tmp_path / "mod.py"), "mod").body) == 2


def test_namespace_boilerplate_package_matches_cpython(tmp_path: Path):
    from pcc.frontends.python.pipeline import compile_python

    (tmp_path / "nsdemo").mkdir()
    (tmp_path / "nsdemo" / "__init__.py").write_text(BOILERPLATE, encoding="utf-8")
    source = tmp_path / "main.py"
    source.write_text(MAIN, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, str(source)], capture_output=True, text=True, timeout=60, cwd=tmp_path,
    )
    assert expected.stdout == "7 list 1\nTrue\n[1]\n[2] True\n", expected.stderr
    binary = tmp_path / "main"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, env=environment)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert ran.stdout == expected.stdout
