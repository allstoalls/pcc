"""Import this before pcc's sys port in a test that runs on CPython.

The port takes SimpleNamespace from _namespace, a name that only programs
compiled by pcc know.
"""

import importlib
import sys

import pytest

with pytest.MonkeyPatch.context() as _patch:
    # Only the runtime can refuse weak references to a class.
    _patch.setattr("pcc.extern.ExternFn.__call__", lambda self, *arguments: None)
    _patch.setitem(sys.modules, "_namespace", importlib.import_module("pcc.stdlib._namespace"))
    importlib.import_module("pcc.stdlib.sys")
