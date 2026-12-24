"""Static imports between the freestanding modules of one kernel image."""
from pathlib import Path
import shutil
import subprocess

import pytest

from pcc.driver.cli_kernel_image import KernelImageError, build_kernel_image
from pcc.frontends.python.freestanding_closure import load_freestanding_closure
from pcc.frontends.python.pipeline_modes import PyPipelineError

QEMU = shutil.which("qemu-system-aarch64")

_HEAD = """
from pcc import i64
from pcc.extern import c_abi_export, c_ptr
from pcc.unsafe import aarch64_hypervisor_call, cstr, int_to_ptr, load_i8, volatile_store_i32

__pcc_freestanding__ = True
"""
_CONSOLE = _HEAD + """
from kernel.steps import STEP

UART = 0x09000000
OFFSET = STEP * 2 - 9


def same(value: i64) -> i64:
    return value


def scale(value: float, up: bool) -> float:
    if up:
        return value * 2.0
    return value * 0.5


def put_text(text: c_ptr) -> None:
    index: i64 = 0
    while load_i8(text, index) != 0:
        volatile_store_i32(int_to_ptr(UART), 0, load_i8(text, index))
        index = index + 1


@c_abi_export("console_first")
def first(text: c_ptr) -> i64:
    return load_i8(text, 0)
"""
# main -> steps -> console, and steps -> main: a cycle is fine without
# module initialization.
_STEPS = _HEAD + """
from kernel.console import OFFSET, UART, same as unchanged
from kernel.main import advance

STEP = 3
DEVICE = UART | STEP & 0


def same(value: i64) -> i64:
    return advance(value) + OFFSET


def device() -> c_ptr:
    return int_to_ptr(DEVICE)
"""
_MAIN = _HEAD + """
from .console import first, put_text as say, scale
from .steps import device, same


def advance(value: i64) -> i64:
    return value + 1


@c_abi_export("kernel_trap")
def kernel_trap(frame: c_ptr, vector: i64) -> c_ptr:
    return frame


@c_abi_export("kernel_main")
def kernel_main(boot_argument: c_ptr, image_end: i64) -> None:
    say(cstr("modules "))
    volatile_store_i32(device(), 0, same(first(cstr("C"))))
    if scale(3.0, True) == 6.0:
        if scale(3.0, False) == 1.5:
            say(cstr(" ok"))
    aarch64_hypervisor_call(0x84000008, 0, 0, 0)
"""


def _package(tmp_path, **modules):
    package = tmp_path / "kernel"
    package.mkdir()
    (package / "__init__.py").write_text("")
    sources = {"main": _MAIN, "steps": _STEPS, "console": _CONSOLE, **modules}
    for name, source in sources.items():
        (package / (name + ".py")).write_text(source)
    return str(package / "main.py")


@pytest.mark.pcc_gate(unavailable=None if QEMU else "needs qemu-system-aarch64")
def test_functions_and_constants_cross_modules(tmp_path):
    image = tmp_path / "kernel.elf"
    image.write_bytes(build_kernel_image(_package(tmp_path)))
    result = subprocess.run(
        [QEMU, "-M", "virt", "-cpu", "cortex-a72", "-display", "none", "-serial", "stdio",
         "-monitor", "none", "-kernel", str(image)],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout) == (0, "modules A ok")


_COPY = _HEAD.replace("load_i8,", "load_i8, memcpy, memmove, memset, strlen, volatile_load_i8,") + """
from pcc.unsafe import ptr_add, store_i64


@c_abi_export("kernel_trap")
def kernel_trap(frame: c_ptr, vector: i64) -> c_ptr:
    return frame


@c_abi_export("kernel_main")
def kernel_main(boot_argument: c_ptr, image_end: i64) -> None:
    text = int_to_ptr((image_end + 15) & -16)
    memset(text, 46, 32)
    store_i64(text, 0, 0x67666564636261)
    memcpy(ptr_add(text, 24), text, 8)
    memmove(ptr_add(text, 8), text, 16)
    volatile_store_i32(int_to_ptr(0x09000000), 0, 48 + strlen(text))
    index: i64 = 0
    while index < 32:
        volatile_store_i32(int_to_ptr(0x09000000), 0, volatile_load_i8(text, index) | 32)
        index = index + 1
    aarch64_hypervisor_call(0x84000008, 0, 0, 0)
"""


@pytest.mark.pcc_gate(unavailable=None if QEMU else "needs qemu-system-aarch64")
def test_memory_operations_are_linked_in(tmp_path):
    image = tmp_path / "kernel.elf"
    image.write_bytes(build_kernel_image(_package(tmp_path, main=_COPY)))
    result = subprocess.run(
        [QEMU, "-M", "virt", "-cpu", "cortex-a72", "-display", "none", "-serial", "stdio",
         "-monitor", "none", "-kernel", str(image)],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout) == (0, "7abcdefg abcdefg ........abcdefg ")


def test_closure_order_and_symbols(tmp_path):
    main, console, steps = load_freestanding_closure(_package(tmp_path))
    assert [main.name, console.name, steps.name] == ["kernel.main", "kernel.console", "kernel.steps"]
    assert main.imported_symbols == {
        "console_first", "user_kernel_console_put_text", "user_kernel_console_scale",
        "user_kernel_steps_device", "user_kernel_steps_same",
    }
    # An import that is never called still names only this one symbol.
    assert steps.imported_symbols == {"user_kernel_console_same", "user_kernel_main_advance"}


@pytest.mark.usefixtures("host_compiler")
@pytest.mark.parametrize("statement,message", [
    ("from kernel.missing import name", "freestanding module not found: kernel.missing"),
    ("from kernel import console", "must declare __pcc_freestanding__"),
    ("from kernel.console import absent", "defines no function or integer constant 'absent'"),
    ("from kernel.loose import CIRCULAR", "defines no function or integer constant 'CIRCULAR'"),
    ("from kernel.console import *", "names each function or constant"),
    ("from kernel.console import same as advance", "'advance' is both imported and defined"),
    ("from kernel.console import UART as same", "'same' is both imported and defined"),
    ("from ...console import UART", "goes above the top-level package"),
    ("from kernel.hosted import value", "must declare __pcc_freestanding__"),
    ("from kernel.loose import untyped", "parameter 'value' needs a raw annotation"),
    ("from kernel.loose import text", "parameter 'value' needs a raw annotation"),
    ("from kernel.loose import optional", "parameter 'value' must be a plain positional parameter"),
    ("from kernel.loose import silent", "its result needs a raw annotation"),
    ("import kernel.console", "only support scaffold from-imports"),
    ("from time import sleep", "freestanding module not found: time"),
])
def test_unsupported_import_is_a_located_error(tmp_path, statement, message):
    loose = _HEAD + """
CIRCULAR = CIRCULAR + 1


def untyped(value) -> i64:
    return 0


def text(value: str) -> i64:
    return 0


def optional(value: i64 = 1) -> i64:
    return value


def silent():
    pass
"""
    path = _package(tmp_path, main=_MAIN + "\n" + statement + "\n", loose=loose, hosted="value = 1\n")
    with pytest.raises((PyPipelineError, RuntimeError)) as error:
        build_kernel_image(path)
    assert message in str(error.value)


@pytest.mark.usefixtures("host_compiler")
def test_call_of_an_unlisted_symbol_is_still_rejected(tmp_path):
    main = _MAIN.replace("from pcc.extern import", "from pcc.extern import c_void, extern,").replace(
        "def advance", 'escape = extern("escape", (), c_void)\n\n\ndef advance', 1,
    ).replace('say(cstr("modules "))', "escape()")
    with pytest.raises(PyPipelineError, match="call outside its verified closure"):
        build_kernel_image(_package(tmp_path, main=main))


@pytest.mark.usefixtures("host_compiler")
def test_entry_functions_may_live_in_any_module(tmp_path):
    trap = _MAIN[_MAIN.index('@c_abi_export("kernel_trap")'):_MAIN.index('@c_abi_export("kernel_main")')]
    path = _package(tmp_path, main=_MAIN.replace(trap, ""), console=_CONSOLE + "\n\n" + trap)
    assert build_kernel_image(path)[:4] == b"\x7fELF"
    path = Path(path).with_name("console.py")
    path.write_text(_CONSOLE)
    with pytest.raises(KernelImageError, match="must define .*kernel_trap"):
        build_kernel_image(str(path.with_name("main.py")))
