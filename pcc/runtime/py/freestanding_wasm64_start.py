"""The program entry under the JavaScript host of the wasm64 target.

The host builds the same block a Linux kernel leaves on a new stack (argc,
argv, envp, each list ended by a null) and calls ``_start`` with its address.
The module has one thread: its thread-local variables are ordinary data, and
starting a second thread fails as it does when the system has none left.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_int, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    define_global_i64, define_global_null_ptr_array, function_addr, global_addr, load_i64, null, process_exit, ptr_add, store_i32,
)

__pcc_freestanding__ = True

c_main = extern("main", (c_int, c_ptr, c_ptr), c_int)
call_main = extern("pcc_process_call_main", (c_ptr, c_int64, c_ptr, c_ptr, c_ptr), c_int64)
platform_env_init = extern("pcc_platform_env_init", (c_ptr,), c_int)
c_exit = extern("exit", (c_int32,), c_void)
run_constructors = extern("__wasm_call_ctors", (), c_void)

EAGAIN = 11

# The return address of a signal handler. The host delivers no signals.
define_global_i64("pcc_linux_rt_sigreturn", 0)
# What the program publishes to libraries it loads: a header that counts zero
# names, since the host loads none.
define_global_null_ptr_array("__pcc_elf_host_exports", 2)


@c_abi_export("pcc_linux_allocate_tls")
def pcc_linux_allocate_tls(allocation_out: c_ptr) -> c_ptr:
    return null()


@c_abi_export("pcc_linux_thread_spawn")
def pcc_linux_thread_spawn(stack: c_ptr, tls: c_ptr, function: c_ptr, argument: c_ptr, record: c_ptr) -> i64:
    return -EAGAIN


@c_abi_export("pcc_linux_thread_exit_free")
def pcc_linux_thread_exit_free(stack: c_ptr, stack_size: i64, tls: c_ptr, tls_size: i64) -> None:
    process_exit(71)


@c_abi_typed_export("pcc_linux_dispatch_main", "i32", ("i32", "ptr", "ptr", "ptr"))
def pcc_linux_dispatch_main(argc: i64, argv: c_ptr, envp: c_ptr, apple: c_ptr) -> i64:
    return c_main(argc, argv, envp)


@c_abi_export("_start")
def pcc_wasm64_start(initial_block: c_ptr) -> None:
    store_i32(global_addr("pcc_sole_thread"), 0, 1)
    store_i32(global_addr("pcc_one_runs"), 0, 1)
    argc: i64 = load_i64(initial_block, 0)
    argv = ptr_add(initial_block, 8)
    envp = ptr_add(argv, (argc + 1) * 8)
    if platform_env_init(envp) != 0:
        process_exit(70)
    run_constructors()
    c_exit(call_main(function_addr("pcc_linux_dispatch_main"), argc, argv, envp, null()))
    process_exit(70)
