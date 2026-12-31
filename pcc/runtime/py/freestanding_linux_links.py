"""The C functions that make hard and symbolic links on Linux, over kernel calls.

They have a module of their own: ``link`` is a name that C programs give their
own functions, also those that use the calls of freestanding_linux_files.py.
"""

from pcc import i64
from pcc.extern import c_abi_typed_export, c_int64, c_ptr, extern
from pcc.unsafe import syscall6

__pcc_freestanding__ = True

pcc_linux_file_call_number = extern("pcc_linux_file_call_number", (c_int64, c_int64), c_int64)
pcc_linux_file_call_result = extern("pcc_linux_file_call_result", (c_int64,), c_int64)


@c_abi_typed_export("symlink", "i32", ("ptr", "ptr"))
def symlink_c(target: c_ptr, path: c_ptr) -> i64:
    return pcc_linux_file_call_result(syscall6(pcc_linux_file_call_number(266, 36), target, -100, path, 0, 0, 0))


@c_abi_typed_export("symlinkat", "i32", ("ptr", "i32", "ptr"))
def symlinkat_c(target: c_ptr, folder: i64, path: c_ptr) -> i64:
    return pcc_linux_file_call_result(syscall6(pcc_linux_file_call_number(266, 36), target, folder, path, 0, 0, 0))


@c_abi_typed_export("link", "i32", ("ptr", "ptr"))
def link_c(old: c_ptr, new: c_ptr) -> i64:
    return pcc_linux_file_call_result(syscall6(pcc_linux_file_call_number(265, 37), -100, old, -100, new, 0, 0))


@c_abi_typed_export("linkat", "i32", ("i32", "ptr", "i32", "ptr", "i32"))
def linkat_c(old_folder: i64, old: c_ptr, new_folder: i64, new: c_ptr, flags: i64) -> i64:
    return pcc_linux_file_call_result(syscall6(pcc_linux_file_call_number(265, 37), old_folder, old, new_folder, new, flags, 0))
