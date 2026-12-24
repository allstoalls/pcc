"""Fail-closed :mod:`runpy` boundary for ahead-of-time pcc programs.

CPython's ``run_module`` and ``run_path`` discover code at runtime, allocate a
fresh globals dictionary, set the special execution attributes, and execute
that code again.  pcc's compiled-module registry deliberately has a narrower
contract: it initializes each linked module once and returns its live module
object.  Treating an import as ``runpy`` execution would therefore get
``__name__``, ``sys.argv[0]``, fresh-global, and repeat-execution semantics
wrong.

``run_path`` runs one file: the program's own, as long as its module has not
run. A child process of :mod:`multiprocessing` runs its parent's program that
way, under the name ``__mp_main__``. The other calls fail closed until the
compiler owns a registered re-execution entry point (and, for ``run_path``, a
dynamic-source compilation boundary).
"""
from __future__ import annotations

import os
import sys

from pcc.extern import c_obj, c_ptr, extern

__all__ = ["run_module", "run_path"]

_first_path = extern("py_sys_path_new", (), c_obj)
_program_file = extern("py_main_module_file", (), c_obj)
_run_program = extern("py_main_module_run", (c_ptr,), c_obj)


def _unsupported(operation):
    raise NotImplementedError(
        operation
        + " requires compiler-owned fresh-namespace code re-execution; "
        + "the compiled-module import registry only supports one-time initialization"
    )


def run_module(
    mod_name,
    init_globals=None,
    run_name=None,
    alter_sys=False,
):
    """Execute a module in a fresh namespace.

    No import-equivalent shortcut is provided: even with default arguments,
    CPython executes the module anew and returns a new globals dictionary.
    """
    _unsupported("runpy.run_module")


def run_path(path_name, init_globals=None, run_name=None):
    """Execute the program's own file under another name, once. Returns the
    resulting module globals dictionary."""
    path = os.fsdecode(path_name)
    if init_globals is not None or os.path.abspath(path) != _program_file():
        _unsupported("runpy.run_path")
    if run_name is None:
        run_name = "<run_path>"
    first, previous = sys.argv[0], sys.modules.get(run_name)
    sys.argv[0] = path
    try:
        return dict(_run_program(run_name))
    finally:
        sys.argv[0] = first
        if previous is not None:
            sys.modules[run_name] = previous
        else:
            sys.modules.pop(run_name, None)


def _run_module_as_main(mod_name, alter_argv=True):
    """Private CPython helper used by some launchers; keep the same boundary."""
    _unsupported("runpy._run_module_as_main")


def _remove_sys_path0():
    """Remove the folder of the program, which ``sys.path`` starts with. An
    entry that spells the same folder differently stays, as in CPython."""
    path0 = _first_path()[0]
    sys.path[:] = [path for path in sys.path if path != path0]
