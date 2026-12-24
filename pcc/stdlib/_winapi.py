"""The part of CPython's ``_winapi`` that ``shutil`` needs on Windows."""
from os import environ as _environ


def NeedCurrentDirectoryForExePath(exe_name, /):
    """Whether a search for ``exe_name`` includes the current directory, as
    the function of kernel32 answers it."""
    if not isinstance(exe_name, str):
        raise TypeError("NeedCurrentDirectoryForExePath() argument must be str, not " + type(exe_name).__name__)
    return "\\" in exe_name or "NoDefaultCurrentDirectoryInExePath" not in _environ
