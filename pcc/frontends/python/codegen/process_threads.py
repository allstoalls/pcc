"""What a compiled program tells the runtime about its threads on macOS.

While a process has one thread the runtime leaves out locks and atomic
operations (``pcc_sole_thread``, pcc/runtime/py/freestanding_process_threads.py).
On Linux the owned process entry says so. On macOS the program is entered by
the system, so the ``main`` of a Python program says it, before any of its
modules runs. Code that pcc did not compile may start a thread by itself and
call back from there. It is reached through a library that the runtime opens,
which says so itself, or through ``pcc.extern`` and ``pcc.unsafe``: a module
with an import of one of these takes the word back when it starts to run. The
modules of pcc itself are not asked. pcc/proof/extract_darwin_threads.py reads
each of them.
"""

from __future__ import annotations

import os

from pcc.frontends.python.codegen.hoist_analysis import _dataclass_field_names, _dataclass_field_value
from pcc.frontends.python.pipeline_dependency_closure import _pcc_package_dir_candidates
from pcc.frontends.python.py_ast import Expr, Import, ImportFrom, Type

RAW_MODULES = ("pcc.extern", "pcc.unsafe")
_RAW_NAMES = ("extern", "unsafe", "*")


def _is_raw(name: str) -> bool:
    return name.startswith(RAW_MODULES)


def imports_raw_access(node) -> bool:
    """Whether a statement in ``node``, at any depth, imports ``pcc.extern`` or ``pcc.unsafe``."""
    if node is None or isinstance(node, (Expr, Type, str, int)):
        return False
    if isinstance(node, (tuple, list)):
        for item in node:
            if imports_raw_access(item):
                return True
        return False
    if isinstance(node, Import):
        # ``import pcc`` alone reaches both as attributes.
        return any([name == "pcc" or _is_raw(name) for name, _alias in node.names])
    if isinstance(node, ImportFrom):
        if node.level:
            return False
        if node.module == "pcc":
            return any([name in _RAW_NAMES for name, _alias in node.names])
        return _is_raw(node.module)
    for field in _dataclass_field_names(node):
        if imports_raw_access(_dataclass_field_value(node, field, None)):
            return True
    return False


def belongs_to_pcc(path: str) -> bool:
    """Whether the source file lies in the installed or checked out ``pcc`` package."""
    if not path:
        return False
    place = os.path.realpath(path)
    for package in _pcc_package_dir_candidates():
        if place.startswith(os.path.realpath(package) + os.sep):
            return True
    return False


def says_threads(host) -> bool:
    """Whether programs for the host's target say how many threads they have."""
    triple = getattr(host, "_target_triple", "") or ""
    if not triple:
        from pcc.frontends.python.pipeline_targets import host_target_triple
        triple = host_target_triple()
    from pcc.backend.self_backend_target_match import is_aarch64_apple_triple
    return is_aarch64_apple_triple(triple)


def emit_process_alone(host) -> None:
    """At the start of ``main``: nothing of the program has run."""
    if says_threads(host):
        host.builder.call(host.runtime["pcc_process_alone"], [])


def emit_foreign_access(host) -> None:
    """Before a module's first statement, if it can call code that pcc did not compile."""
    if (says_threads(host) and imports_raw_access(host.ast_module.body)
            and not belongs_to_pcc(getattr(host, "_module_source_path", "") or "")):
        host.builder.call(host.runtime["pcc_process_foreign"], [])
