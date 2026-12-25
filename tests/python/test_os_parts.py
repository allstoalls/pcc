"""Which parts of os a program holds (pcc.frontends.python.pipeline_os_links).

A part that is missing must be one that the program cannot ask for: a name of
os that the text shows links its part, and os in any other place links all.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from pcc.frontends.python import pipeline_dependency_closure as closure
from pcc.frontends.python import pipeline_os_links, provider_platform

_STDLIB = Path(closure.__file__).resolve().parents[2] / "stdlib"
_EVERY = {"_posix_system", "_posix_programs", "_os_programs", "_os_fwalk", "_os_generic", "pwd", "resource"}


def _held(source, tmp_path, target="arm64-apple-darwin"):
    path = tmp_path / "program.py"
    path.write_text(source)
    previous = provider_platform.select_provider_platform(target)
    try:
        found = []
        for recursive in (False, True):
            _paths, modules = closure._prepare_multi_source_compile_closure(
                [str(path)], ["program"], recursive_stdlib=recursive, ir_scaffold_mode="on")
            if recursive or "os" in modules:
                found.append(_EVERY & set(modules))
        assert found[0] == found[-1]
        return found[0]
    finally:
        provider_platform.restore_provider_platform(previous)


@pytest.mark.parametrize("source,parts", (
    ("import os\nprint(os.getcwd(), os.path.join('a', 'b'), os.O_RDONLY, os.name)\n", set()),
    ("import os\nprint(os.uname())\n", {"_posix_system"}),
    ("import os\nprint(os.RTLD_NOW)\n", {"_posix_system"}),
    ("import os\nprint(os.process_cpu_count())\n", {"_posix_system"}),
    ("import os\nprint(os.waitpid)\n", {"_posix_programs"}),
    ("import os\nprint(os.wait4(1, 0))\n", {"_posix_programs", "resource"}),
    ("import os\nprint(os.popen('true').read())\n", {"_posix_programs", "_os_programs"}),
    ("import os as system\nprint(system.fork())\n", {"_posix_programs"}),
    ("from os import (path,\n    fwalk as walk,  # by descriptor\n)\n", {"_os_fwalk"}),
    ("from os import getcwd, P_NOWAITO\n", {"_posix_programs", "_os_programs"}),
    ("import posix\nprint(posix.sysconf('SC_ARG_MAX'))\n", {"_posix_system"}),
    ("import shutil\nprint(shutil.os.EX_OK)\n", {"_posix_programs", "_posix_system", "pwd"}),
    ("import os\nif hasattr(os, 'getpgid'):\n    print(getattr(os, \"spawnlp\", None))\n",
     {"_posix_system", "_posix_programs", "_os_programs"}),
    ("import os\nPaths = list[os.PathLike[str]]\n", {"_os_generic"}),
    ("import os\nprint(os.path.expanduser('~'))\n", {"pwd"}),
    # os itself is a value, or a name is made at run time.
    ("import os\nprint(dir(os))\n", _EVERY),
    ("import os\nprint(getattr(os, 'spa' + 'wnlp'))\n", _EVERY),
    ("import os\ntools = os\n", _EVERY),
    ("from os import *\n", _EVERY),
    ("import os; tools = os\n", _EVERY),
    ("import sys, os; print(os.getcwd())\n", set()),
    ("import sys, os; print(os.getcwd(), os.nice)\n", {"_posix_system"}),
    ("import pathlib\nfrom sys import modules\nprint(modules)\n", _EVERY),
    ("import os, pkgutil\nprint(pkgutil.resolve_name(input()))\n", _EVERY),
    ("import os, pickle\nprint(pickle.loads(input()))\n", _EVERY),
    ("import os\nfrom pickle import loads as restored\nprint(restored(input()))\n", _EVERY),
    ("import os, pickle\nprint(pickle.dumps(os.getcwd()))\n", set()),
    ("import os\nprint(os.__dict__)\n", _EVERY),
    ("import os\nprint(os.supports_fd)\n", _EVERY),
    ("import os, sys\nprint(os.getcwd())\ndel os, sys\n", set()),
    ("import os\nprint(os.nice)\ndel os.environ['A']\n", {"_posix_system"}),
    ("import os\nnames = {}\ndel names[os]\n", _EVERY),
    ("import pathlib, sys\nprint(sys.modules)\n", _EVERY),
    ("import importlib\nimport pathlib\nprint(importlib.import_module(input()))\n", _EVERY),
    ("import os\nexec(input())\n", _EVERY),
    ("import os\nrun = eval\nprint(run(input()))\n", _EVERY),
    ("import os\nexecuted = os.getcwd()\nprint(executed)\n", set()),
))
def test_a_program_holds_the_parts_that_it_may_name(source, parts, tmp_path):
    assert _held(source, tmp_path) == parts


@pytest.mark.parametrize("source", (
    "import tempfile_or_not\n", "import sys\nprint(sys.modules)\n", "print('os')\n"))
def test_a_program_without_os_holds_no_part(source, tmp_path):
    assert _held(source, tmp_path) == set()


def test_windows_has_no_posix_part(tmp_path):
    assert _held("import os\nprint(dir(os))\n", tmp_path, "x86_64-pc-windows-msvc") == {"_os_programs", "_os_generic"}


def test_the_library_does_not_ask_for_every_part():
    """A library module that uses os as a value would link every part into
    each program that imports it. pydoc may: only help() links it, and it asks
    for type(os); the text of its topics has import statements."""
    unclear = []
    for path in sorted(_STDLIB.rglob("*.py")):
        name = ".".join(path.relative_to(_STDLIB).with_suffix("").parts)
        source = path.read_text(encoding="utf-8")
        if name in pipeline_os_links._FAMILY or not pipeline_os_links._imports_os(source):
            continue
        if pipeline_os_links._names_of(source, True) is None:
            unclear.append(name)
    assert unclear == ["pydoc", "pydoc_data.topics"]


@pytest.mark.parametrize("source,names", (
    ("import os as _os\nclass A:\n    _os = _os       # for close()\n    def f(self): self._os.nice(1)\n", ["nice"]),
    ("import os\nx = 0.1  # if os/fs clocks differ, os is late\nos.nice(1)\n", ["nice"]),
    ('import os\n"""Read the os-release file."""\nprint(os.__file__)\n', []),
    ("import os\nx = '#', os\n", None),
    ("import os\nclass A:\n    tools = os\n", None),
    ("import os\nprint(os.__dict__)\n", None),
))
def test_library_text_that_uses_no_name_of_os(source, names):
    assert pipeline_os_links._names_of(source, True) == names


def test_every_name_of_a_part_is_read_from_its_file():
    """The analysis reads the names by line; the parser is the reference."""
    for _part, files, _more in pipeline_os_links._PARTS:
        for name in files:
            source = (_STDLIB / (name + ".py")).read_text(encoding="utf-8")
            expected = set()
            for node in ast.parse(source).body:
                if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                    expected.add(node.name)
                elif isinstance(node, ast.Assign):
                    expected.update(target.id for target in node.targets if isinstance(target, ast.Name))
            assert set(pipeline_os_links._defined_names(source)) == {
                name for name in expected if not name.startswith("_")}
