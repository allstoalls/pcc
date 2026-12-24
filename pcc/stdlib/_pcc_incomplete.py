"""The builtin ``_IncompleteInputError`` of CPython 3.15.

compile() raises it for the flag PyCF_ALLOW_INCOMPLETE_INPUT when more source
could complete the statement. A module that names the class without binding it
imports it from here (pcc.frontends.python.builtin_function_values).
"""


class _IncompleteInputError(SyntaxError):
    """incomplete input."""


_IncompleteInputError.__module__ = "builtins"
