"""Builtin exception classes of CPython 3.15 that nothing in pcc raises.

A module that names one without binding it imports it from here
(pcc.frontends.python.builtin_function_values).
"""


class ImportCycleError(ImportError):
    """Import produces a cycle."""


class PythonFinalizationError(RuntimeError):
    """Operation blocked during Python finalization."""


for _made in (ImportCycleError, PythonFinalizationError):
    _made.__module__ = "builtins"
del _made
