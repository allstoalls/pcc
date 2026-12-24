"""Freestanding process/file-descriptor primitives authored in pcc-Python.

Darwin lowers these helpers to the explicitly named libSystem ABI. Linux
x86_64 lowers the same source to raw syscalls, so the generated object has no
libc dependency there.
"""

from pcc import i64
from pcc.extern import c_abi_export
from pcc.unsafe import (
    close,
    getpid,
    load_i8,
    ptr_add,
    pwrite_file,
    read,
    stack_alloc,
    store_i8,
    target_sys_platform,
    truncate_file,
    write,
)

__pcc_freestanding__ = True


@c_abi_export("pcc_platform_read")
def pcc_platform_read(fd: i64, buffer, size: i64) -> i64:
    return read(fd, buffer, size)


@c_abi_export("pcc_platform_write")
def pcc_platform_write(fd: i64, buffer, size: i64) -> i64:
    return write(fd, buffer, size)


@c_abi_export("pcc_platform_write_text")
def pcc_platform_write_text(fd: i64, buffer, size: i64) -> i64:
    """Write text to a standard stream and return how many of the ``size``
    bytes are written, or the failed write's own result.

    A Windows standard stream ends its lines with CR LF, as CPython's text
    layer does there. Each translated piece holds up to 4096 bytes of the
    text and is written whole, so a caller never sees half a line ending.
    """
    if load_i8(target_sys_platform(), 0) != 119:
        return write(fd, buffer, size)
    piece = stack_alloc(8192)
    source: i64 = 0
    used: i64 = 0
    while source < size and source < 4096:
        byte: i64 = load_i8(buffer, source)
        if byte == 10:
            store_i8(piece, used, 13)
            used = used + 1
        store_i8(piece, used, byte)
        used = used + 1
        source = source + 1
    done: i64 = 0
    while done < used:
        wrote: i64 = write(fd, ptr_add(piece, done), used - done)
        if wrote <= 0:
            return wrote
        done = done + wrote
    return source


@c_abi_export("pcc_platform_pwrite")
def pcc_platform_pwrite(fd: i64, buffer, size: i64, offset: i64) -> i64:
    return pwrite_file(fd, buffer, size, offset)


@c_abi_export("pcc_platform_ftruncate")
def pcc_platform_ftruncate(fd: i64, length: i64) -> i64:
    return truncate_file(fd, length)


@c_abi_export("pcc_platform_close")
def pcc_platform_close(fd: i64) -> i64:
    return close(fd)


@c_abi_export("pcc_platform_getpid")
def pcc_platform_getpid() -> i64:
    return getpid()
