"""The part of CPython's ``_winapi`` that ``shutil`` needs on Windows."""
from pcc.extern import c_int, c_int64, c_obj, extern

# CPython has these functions in C.
__pcc_builtin_functions__ = True

# Use the process environment owner, not a replaceable Python os.environ
# binding. ntpath imports this provider before os publishes that binding.
_environ_contains = extern("py_os_environ_contains", (c_obj,), c_int)
_error_pending = extern("py_err_occurred", (), c_int64)


def NeedCurrentDirectoryForExePath(exe_name, /):
    """Whether a search for ``exe_name`` includes the current directory under
    the owned process environment."""
    if not isinstance(exe_name, str):
        raise TypeError("NeedCurrentDirectoryForExePath() argument must be str, not " + type(exe_name).__name__)
    if "\\" in exe_name:
        return True
    found = _environ_contains("NoDefaultCurrentDirectoryInExePath")
    if _error_pending():
        raise
    if found != 0 and found != 1:
        raise RuntimeError("process environment presence check failed")
    return found == 0
