"""pcc-Python runtime ported from the removed C file py_process.c.

This module is used by the pcc-Python runtime archive and defines the
program argv globals.
"""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_int, c_int32, c_int64, c_ptr, c_void
from pcc.unsafe import (
    call_void_ptr0,
    cstr,
    define_global_i32,
    define_global_ptr_null,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    load_i32,
    load_ptr,
    null,
    ptr_add,
    ptr_is_null,
    store_i32,
)


fflush = extern("fflush", (c_ptr,), c_int32)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
strncmp = extern("strncmp", (c_ptr, c_ptr, c_int64), c_int32)
platform_exit = extern("pcc_platform_exit", (c_int,), c_void)
py_signal_mark_main_thread = extern("py_signal_mark_main_thread", (), c_void)
signal_set_disposition = extern("pcc_signal_set_disposition", (c_int64, c_int64), c_int64)


define_global_i32("py_runtime_program_argc", 0)
define_global_i32("py_runtime_program_mode", 0)
define_global_ptr_null("py_runtime_program_argv")
define_global_ptr_null("py_runtime_program_module")
define_global_ptr_null("py_runtime_program_executable")
define_global_ptr_null("py_runtime_program_args_hook")


@c_abi_export("py_set_program_args")
def py_set_program_args(argc: int, argv: object) -> None:
    # Called first by the program's main function, on its main thread.
    py_signal_mark_main_thread()
    # A write to a pipe or socket that nobody reads is an error, not the end
    # of the program. Windows has no such signals.
    signal_set_disposition(13, 1)  # SIGPIPE
    signal_set_disposition(25, 1)  # SIGXFSZ
    executable = null()
    if argc > 0 and not ptr_is_null(argv):
        executable = load_ptr(argv, 0)
    global_store_ptr("py_runtime_program_module", null())
    mode_value: int = 0
    if argc >= 4 and not ptr_is_null(argv):
        marker = load_ptr(argv, 8)
        prefix: int = 0
        if not ptr_is_null(marker):
            if strcmp(marker, cstr("--pcc-internal-python-argv0-v1")) == 0:
                prefix = 3
            elif argc >= 5 and strcmp(marker, cstr("--pcc-internal-python-argv0-v2")) == 0:
                launcher = load_ptr(argv, 24)
                if not ptr_is_null(launcher) and strcmp(launcher, cstr("")) != 0:
                    prefix = 4
        if prefix != 0:
            mode = load_ptr(argv, 16)
            if not ptr_is_null(mode):
                if strcmp(mode, cstr("script")) == 0:
                    mode_value = 1
                elif strncmp(mode, cstr("module="), 7) == 0:
                    mode_value = 2
                    global_store_ptr("py_runtime_program_module", ptr_add(mode, 7))
                elif strcmp(mode, cstr("command")) == 0:
                    mode_value = 3
                elif strcmp(mode, cstr("stdin")) == 0:
                    mode_value = 4
            if mode_value != 0:
                if prefix == 4:
                    executable = load_ptr(argv, 24)
                argc -= prefix
                argv = ptr_add(argv, prefix * 8)
    global_store_ptr("py_runtime_program_executable", executable)
    argc_slot = global_addr("py_runtime_program_argc")
    if argc > 0:
        store_i32(argc_slot, 0, argc)
    else:
        store_i32(argc_slot, 0, 0)
    global_store_ptr("py_runtime_program_argv", argv)
    store_i32(global_addr("py_runtime_program_mode"), 0, mode_value)
    hook = global_load_ptr("py_runtime_program_args_hook")
    if not ptr_is_null(hook):
        call_void_ptr0(hook)


@c_abi_export("py_program_executable")
def py_program_executable():
    value = global_load_ptr("py_runtime_program_executable")
    if ptr_is_null(value):
        return cstr("")
    return value


@c_abi_export("py_program_mode")
def py_program_mode() -> int:
    return load_i32(global_addr("py_runtime_program_mode"), 0)


@c_abi_export("py_program_module")
def py_program_module():
    """The name of the module that ``-m`` runs, or NULL."""
    return global_load_ptr("py_runtime_program_module")


@c_abi_export("py_program_argc")
def py_program_argc() -> int:
    argc: int = load_i32(global_addr("py_runtime_program_argc"), 0)
    if argc > 0:
        return argc
    return 0


@c_abi_export("py_program_argv")
def py_program_argv(index: int):
    argc: int = load_i32(global_addr("py_runtime_program_argc"), 0)
    argv = global_load_ptr("py_runtime_program_argv")
    if index < 0:
        return null()
    if index >= argc:
        return null()
    if ptr_is_null(argv):
        return null()
    arg = load_ptr(argv, index * 8)
    if ptr_is_null(arg):
        return cstr("")
    return arg


@c_abi_export("py_process_exit")
def py_process_exit(code: int) -> None:
    fflush(null())
    platform_exit(code)
