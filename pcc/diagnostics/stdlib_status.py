"""Native-stdlib support matrix.

The roadmap requires each Python feature/module to be classified as native
static, native dynamic, compatibility bridge, or unsupported.  Keeping this as
code makes status drift testable instead of leaving it as prose.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, Tuple

MODE_NATIVE_STATIC = "native_static"
MODE_NATIVE_DYNAMIC = "native_dynamic"
MODE_COMPAT_BRIDGE = "compat_bridge"
MODE_UNSUPPORTED = "unsupported"

VALID_MODES = {
    MODE_NATIVE_STATIC,
    MODE_NATIVE_DYNAMIC,
    MODE_COMPAT_BRIDGE,
    MODE_UNSUPPORTED,
}


@dataclass(frozen=True)
class StdlibModuleStatus:
    module: str
    mode: str
    summary: str
    tests: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        return {
            "module": self.module,
            "mode": self.mode,
            "summary": self.summary,
            "tests": list(self.tests),
            "notes": list(self.notes),
        }


_STATUSES: Dict[str, StdlibModuleStatus] = {
    "compression.zstd": StdlibModuleStatus(
        "compression.zstd",
        MODE_NATIVE_DYNAMIC,
        "CPython's package over _zstd, which calls the target's libzstd",
        ("tests/python/test_native_library_ports.py", "tests/python/test_native_zstd.py"),
        ("Requires libzstd 1.x with ZSTD_compress2 on Linux or macOS.",),
    ),
    "sys": StdlibModuleStatus(
        "sys",
        MODE_NATIVE_DYNAMIC,
        "native argv/stdout/stderr/platform subset",
        ("tests/python/test_native_sys_platform.py",),
    ),
    "os": StdlibModuleStatus(
        "os",
        MODE_NATIVE_DYNAMIC,
        "native getenv/path/listdir/access subset",
        ("tests/python/test_native_os_misc.py",),
    ),
    "pathlib": StdlibModuleStatus(
        "pathlib",
        MODE_NATIVE_DYNAMIC,
        "CPython's package over the owned os and posixpath",
        ("tests/python/test_native_library_ports.py",),
    ),
    "re": StdlibModuleStatus(
        "re",
        MODE_NATIVE_DYNAMIC,
        "runtime-backed match subset",
        ("tests/python/test_python_cpython_alignment.py",),
    ),
    "gc": StdlibModuleStatus(
        "gc",
        MODE_NATIVE_DYNAMIC,
        "pcc_gc_* backed controls and telemetry",
        ("tests/python/test_gc_api.py",),
    ),
    "weakref": StdlibModuleStatus(
        "weakref",
        MODE_NATIVE_DYNAMIC,
        "weakref.ref/proxy, no-argument weak dictionaries and WeakSet "
        "(CPython _weakrefset compiled over the native ref)",
        ("tests/python/test_gc_g3_weakref.py",
         "tests/python/test_weakset_weakref_order_native.py"),
    ),
    "threading": StdlibModuleStatus(
        "threading",
        MODE_NATIVE_DYNAMIC,
        "CPython's Thread, Timer, Barrier, local and iterators compiled over "
        "native threads; Lock, RLock, Event, Condition and semaphores are runtime objects",
        ("tests/python/test_threading_provider.py",
         "tests/python/test_threading_module_native.py"),
        ("Lock, Event, Condition and semaphores have no class to subclass",
         "Condition takes only a Lock or an RLock as its lock",
         "trace and profile hooks"),
    ),
    "dataclasses": StdlibModuleStatus(
        "dataclasses",
        MODE_NATIVE_DYNAMIC,
        "compile-time expansion plus runtime helpers",
        ("tests/python/test_dataclasses_full.py",),
    ),
    "decimal": StdlibModuleStatus(
        "decimal",
        MODE_NATIVE_DYNAMIC,
        "CPython 3.15 _pydecimal.py with the results and messages of the C module",
        ("tests/python/test_native_decimal_module.py",),
        ("the last digit of an inexact power can differ from the C module's",),
    ),
    "array": StdlibModuleStatus(
        "array",
        MODE_NATIVE_DYNAMIC,
        "every type code of CPython 3.15; memoryview shares the items",
        ("tests/python/test_native_array_module.py",),
        ("resizing an array while another thread uses it is not excluded",),
    ),
    "typing": StdlibModuleStatus(
        "typing", MODE_NATIVE_STATIC, "mostly compile-time annotations", ()
    ),
    "json": StdlibModuleStatus(
        "json",
        MODE_COMPAT_BRIDGE,
        "minimal pure-Python port, not full CPython parity",
        (),
    ),
    "multiprocessing": StdlibModuleStatus(
        "multiprocessing",
        MODE_NATIVE_DYNAMIC,
        "CPython's package over _multiprocessing and _posixshmem",
        ("tests/python/test_native_library_ports.py",),
        (
            "macOS and Linux; ImportError on Windows",
            "fork is refused while the program has other threads",
        ),
    ),
    "tkinter": StdlibModuleStatus(
        "tkinter",
        MODE_UNSUPPORTED,
        "no port of _tkinter, which needs Tcl and Tk",
    ),
}


def get_status(module: str) -> StdlibModuleStatus:
    try:
        return _STATUSES[module]
    except KeyError:
        return StdlibModuleStatus(
            module, MODE_COMPAT_BRIDGE, "not in pcc native matrix yet"
        )


def iter_statuses() -> tuple[StdlibModuleStatus, ...]:
    return tuple(_STATUSES[name] for name in sorted(_STATUSES))


def validate_statuses() -> None:
    for status in _STATUSES.values():
        if status.mode not in VALID_MODES:
            raise AssertionError(
                f"invalid stdlib mode for {status.module}: {status.mode}"
            )
        if not status.summary:
            raise AssertionError(f"missing stdlib summary for {status.module}")
