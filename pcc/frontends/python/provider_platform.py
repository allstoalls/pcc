"""Which of pcc's stdlib modules exist on the platform a program is built for.

CPython has ``fcntl`` on POSIX systems only and ``nt`` on Windows only. An
import of a module that the target does not have raises ModuleNotFoundError
where it runs, so its source stays out of the program.
"""

from __future__ import annotations

import os
import sys
from typing import Optional

_APPLE = ("darwin", "ios")
_POSIX = ("darwin", "ios", "linux")

_PROVIDER_PLATFORMS = {
    "_dbm": ("darwin",),
    "_locale_darwin": _APPLE,
    "_locale_linux": ("linux",),
    "_locale_windows": ("win32",),
    "_os_fwalk": _POSIX,
    "_posix_darwin": _APPLE,
    "_posix_linux": ("linux",),
    "_posix_programs": _POSIX,
    "_posix_programs_darwin": _APPLE,
    "_posix_programs_linux": ("linux",),
    "_posix_system": _POSIX,
    "_posix_system_darwin": _APPLE,
    "_posix_system_linux": ("linux",),
    "_posixsubprocess": ("darwin", "linux"),
    "_scproxy": ("darwin",),
    "_select_darwin": _APPLE,
    "_select_linux": ("linux",),
    "_select_posix": _POSIX,
    "_select_windows": ("win32",),
    "_socket_darwin": _APPLE,
    "_socket_linux": ("linux",),
    "_socket_windows": ("win32",),
    "_subprocess_windows": ("win32",),
    "_sys_windows": ("win32",),
    "_termios_darwin": _APPLE,
    "_termios_linux": ("linux",),
    "_syslog_darwin": _APPLE,
    "_syslog_linux": ("linux",),
    "_time_darwin": _APPLE,
    "_time_linux": ("linux",),
    "_time_posix": _POSIX,
    "_time_windows": ("win32",),
    "_winreg_windows": ("win32",),
    "_users_darwin": _APPLE,
    "_users_linux": ("linux",),
    "_uuid": ("darwin",),
    "fcntl": _POSIX,
    "grp": _POSIX,
    # These files are _frozen_importlib and _frozen_importlib_external, which
    # importlib puts in sys.modules under the two names.
    "importlib._bootstrap": (),
    "importlib._bootstrap_external": (),
    "msvcrt": ("win32",),
    "nt": ("win32",),
    "posix": _POSIX,
    "pty": _POSIX,
    "pwd": _POSIX,
    "resource": _POSIX,
    "syslog": _POSIX,
    "termios": _POSIX,
    "tty": _POSIX,
    "_winapi": ("win32",),
    "winreg": ("win32",),
}

# The files of modules that have another name than their file.
_SOURCE_NAMES = {
    "_frozen_importlib": "importlib._bootstrap",
    "_frozen_importlib_external": "importlib._bootstrap_external",
}

# Where a module comes from another file than its own name on one platform.
# CPython's subprocess needs _winapi, which pcc does not have.
_PLATFORM_SOURCES = {
    ("subprocess", "win32"): "_subprocess_windows",
}

# The platform of the running compilation, or "" for the host. The worker
# processes of a compilation for another platform get it by this variable.
_selected = [""]
_WORKER_VARIABLE = "PCC_PROVIDER_PLATFORM"


def platform_of_target(target_triple: Optional[str]) -> str:
    """The ``sys.platform`` of a target triple; "" when it names none."""
    triple = target_triple or ""
    if "-ios" in triple.lower():
        from pcc.backend.self_backend_target_match import ios_deployment_version
        if ios_deployment_version(triple) is not None:
            return "ios"
    if "apple" in triple or "darwin" in triple:
        return "darwin"
    # A wasm64 program has Linux's library and system calls, which its host serves.
    if "linux" in triple or triple.startswith("wasm64"):
        return "linux"
    if "windows" in triple or "mingw" in triple:
        return "win32"
    return ""


def select_provider_platform(target_triple: Optional[str]) -> str:
    """Look providers up for ``target_triple``; returns the earlier choice
    for restore_provider_platform()."""
    previous = _selected[0]
    _selected[0] = platform_of_target(target_triple)
    return previous


def restore_provider_platform(previous: str) -> None:
    _selected[0] = previous


def provider_platform() -> str:
    return _selected[0] or os.environ.get(_WORKER_VARIABLE, "") or sys.platform


def worker_platform_prefix() -> str:
    """What a worker's command line sets, with a leading space, or ""."""
    platform = provider_platform()
    return "" if platform == sys.platform else " " + _WORKER_VARIABLE + "=" + platform


def provider_exists(module_name: str) -> bool:
    """Whether CPython has the module on the selected platform."""
    platforms = _PROVIDER_PLATFORMS.get(module_name)
    return platforms is None or provider_platform() in platforms


def is_other_platform_module(module_name: str) -> bool:
    """Whether only other platforms have the module."""
    platforms = _PROVIDER_PLATFORMS.get(module_name)
    return bool(platforms) and provider_platform() not in platforms


def provider_file_name(module_name: str) -> str:
    """The name of the stdlib file that holds the module on the selected
    platform, as a dotted module name."""
    source = _PLATFORM_SOURCES.get((module_name, provider_platform()))
    return source or _SOURCE_NAMES.get(module_name, module_name)


def _platform_guard(code: str, imported: bool) -> Optional[bool]:
    """Whether the suite of ``if <code>:`` runs on the selected platform, in
    an ``imported`` module; None when the condition does not only compare
    ``sys.platform`` or ``sys.implementation.name`` or tell whether the module
    is the main program."""
    if imported and code.replace("'", '"') == '__name__ == "__main__"':
        return False
    code = code.removeprefix("_")
    if code.startswith("sys.platform"):
        rest = code[len("sys.platform"):].strip()
        running = provider_platform()
    elif code.startswith("sys.implementation.name"):
        rest = code[len("sys.implementation.name"):].strip()
        running = "pcc"
    else:
        return None
    if rest == 'in ("darwin", "ios")':
        return running in _APPLE
    if rest.startswith("=="):
        same = True
    elif rest.startswith("!="):
        same = False
    else:
        return None
    literal = rest[2:].strip()
    if len(literal) < 3 or literal[0] not in "'\"" or literal[-1] != literal[0]:
        return None
    name = literal[1:-1]
    if not name.isalnum():
        return None
    return (running == name) == same


def without_other_platforms_imports(source: str, imported: bool = True) -> str:
    """Blank the suites of a stdlib module that other platforms run, and what
    an ``imported`` module does only as the main program.

    Only for finding its imports, and only at module level: ``if sys.platform
    == "win32":`` or ``if sys.implementation.name == "pcc":`` with its
    ``elif`` and ``else:``. The compiled module keeps them all.
    """
    if "sys.platform" not in source and "sys.implementation" not in source and "__main__" not in source:
        return source
    out: list[str] = []
    active: Optional[bool] = None
    # Whether an earlier suite of the statement runs; None when unknown.
    taken: Optional[bool] = None
    in_string = ""
    for line in source.splitlines(keepends=True):
        text = line.strip()
        at_margin = bool(text) and line[0] not in " \t)]}#" and not in_string
        if at_margin:
            if text.startswith("if ") and text.endswith(":"):
                active = taken = _platform_guard(text[3:-1].strip(), imported)
            elif text.startswith("elif ") and text.endswith(":") and taken is not None:
                active = False if taken else _platform_guard(text[5:-1].strip(), imported)
                taken = True if taken else active
            elif text == "else:" and taken is not None:
                active = not taken
            else:
                active = taken = None
            out.append(line)
        elif active is False and text and not in_string:
            out.append(line[:len(line) - len(line.lstrip())] + "pass\n")
        else:
            out.append(line)
        for quote in ('"""', "'''"):
            if in_string and in_string != quote:
                continue
            if text.count(quote) % 2:
                in_string = "" if in_string else quote
                break
    return "".join(out)
