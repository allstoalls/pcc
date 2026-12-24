"""Import this before pcc's sys port in a test that runs on CPython.

The port takes SimpleNamespace from _namespace, a name that only programs
compiled by pcc know.
"""

import importlib
import sys

import pytest

with pytest.MonkeyPatch.context() as _patch:
    _patch.setitem(sys.modules, "_namespace", importlib.import_module("pcc.stdlib._namespace"))
    importlib.import_module("pcc.stdlib.sys")
