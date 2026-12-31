"""Paths and directories of the C library of macOS and Linux: realpath, scandir and alphasort.

Reference: POSIX.1-2024.
"""
from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    call_c_abi, free, load_i32, load_i8, load_ptr, malloc, memcpy, null, ptr_add, ptr_is_null, realloc, stack_alloc,
    store_ptr, target_sys_platform,
)

__pcc_freestanding__ = True
__pcc_c_library__ = True

access_path = extern("access", (c_ptr, c_int32), c_int32)
errno_location = extern("pcc_errno_location", (), c_ptr)
set_errno = extern("pcc_errno_set", (c_int32,), c_void)
real_path = extern("pcc_platform_realpath", (c_ptr, c_ptr, c_int64), c_ptr)
opendir = extern("opendir", (c_ptr,), c_ptr)
readdir = extern("readdir", (c_ptr,), c_ptr)
closedir = extern("closedir", (c_ptr,), c_int32)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
qsort = extern("qsort", (c_ptr, c_int64, c_int64, c_ptr), c_void)


@c_abi_export("pcc_posix_on_linux")
def _on_linux() -> i64:
    return 1 if load_i8(target_sys_platform(), 0) == 108 else 0


@c_abi_typed_export("realpath", "ptr", ("ptr", "ptr"))
def realpath(path: c_ptr, resolved: c_ptr) -> c_ptr:
    """The absolute path without links, "." and "..". It is in ``resolved``,
    which has PATH_MAX bytes, or for NULL in memory that the caller frees."""
    if ptr_is_null(path):
        set_errno(22)  # EINVAL
        return null()
    # Every component must exist. This also reports a loop of links.
    if access_path(path, 0) != 0:
        return null()
    size: i64 = 4096 if _on_linux() != 0 else 1024
    text = malloc(size)
    if ptr_is_null(text):
        set_errno(12)  # ENOMEM
        return null()
    if ptr_is_null(real_path(path, text, size)):
        free(text)
        set_errno(36 if _on_linux() != 0 else 63)  # ENAMETOOLONG
        return null()
    if ptr_is_null(resolved):
        return text
    length: i64 = 0
    while load_i8(text, length) != 0:
        length = length + 1
    memcpy(resolved, text, length + 1)
    free(text)
    return resolved


@c_abi_typed_export("alphasort", "i32", ("ptr", "ptr"))
def alphasort(left: c_ptr, right: c_ptr) -> i64:
    """The order of two entries of scandir by their names, those of strcoll in the C locale."""
    name: i64 = 19 if _on_linux() != 0 else 21
    return strcmp(ptr_add(load_ptr(left, 0), name), ptr_add(load_ptr(right, 0), name))


@c_abi_export("pcc_posix_free_entries")
def _free_entries(entries: c_ptr, count: i64) -> None:
    while count > 0:
        count = count - 1
        free(load_ptr(entries, count * 8))
    free(entries)


@c_abi_typed_export("scandir", "i32", ("ptr", "ptr", "ptr", "ptr"))
def scandir(path: c_ptr, output: c_ptr, selected: c_ptr, order: c_ptr) -> i64:
    """Store an array of copies of the directory's entries, those for which
    ``selected`` is not 0, sorted by ``order``. Their number, or -1."""
    directory = opendir(path)
    if ptr_is_null(directory):
        return -1
    capacity: i64 = 32
    count: i64 = 0
    entries = malloc(capacity * 8)
    answer = stack_alloc(8)
    error: i64 = 12 if ptr_is_null(entries) else 0  # ENOMEM
    while error == 0:
        set_errno(0)
        entry = readdir(directory)
        if ptr_is_null(entry):
            error = load_i32(errno_location(), 0)
            break
        if not ptr_is_null(selected):
            call_c_abi(selected, "i32", ("ptr",), (entry,), answer)
            if load_i32(answer, 0) == 0:
                continue
        if count == capacity:
            larger = realloc(entries, capacity * 16)
            if ptr_is_null(larger):
                error = 12
                break
            entries = larger
            capacity = capacity * 2
        # d_reclen is after two words of 8 bytes on both systems.
        size: i64 = (load_i8(entry, 16) & 255) | ((load_i8(entry, 17) & 255) << 8)
        copy = malloc(size)
        if ptr_is_null(copy):
            error = 12
            break
        memcpy(copy, entry, size)
        store_ptr(entries, count * 8, copy)
        count = count + 1
    closedir(directory)
    if error != 0:
        if not ptr_is_null(entries):
            _free_entries(entries, count)
        set_errno(error)
        return -1
    if not ptr_is_null(order):
        qsort(entries, count, 8, order)
    store_ptr(output, 0, entries)
    return count
