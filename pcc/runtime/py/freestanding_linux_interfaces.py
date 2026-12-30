"""The names and the indexes of network interfaces on static Linux programs.

Both functions ask the kernel through a socket, as glibc does: the requests
SIOCGIFINDEX and SIOCGIFNAME of netdevice(7).
"""
from pcc import i64
from pcc.extern import c_abi_typed_export, c_abi_export, c_int32, c_ptr, c_void, extern
from pcc.unsafe import (
    load_i8, load_i32, memcpy, memset, null, ptr_to_int, stack_alloc, store_i32, syscall6, target_platform_machine,
)

__pcc_freestanding__ = True

pcc_errno_set = extern("pcc_errno_set", (c_int32,), c_void)


@c_abi_export("pcc_linux_interface_request")
def _request(number: i64, record: c_ptr) -> i64:
    """Fill the 40 bytes of `struct ifreq`: zero, or a negative error number."""
    arm: i64 = 1 if load_i8(target_platform_machine(), 0) == 97 else 0
    # AF_UNIX, SOCK_DGRAM | SOCK_CLOEXEC: this needs no network protocol.
    fd: i64 = syscall6(198 if arm else 41, 1, 524290, 0, 0, 0, 0)
    if fd < 0:
        return fd
    result: i64 = syscall6(29 if arm else 16, fd, number, ptr_to_int(record), 0, 0, 0)
    syscall6(57 if arm else 3, fd, 0, 0, 0, 0, 0)
    return result


@c_abi_typed_export("if_nametoindex", "i32", ("ptr",))
def if_nametoindex_c(name: c_ptr) -> i64:
    record: c_ptr = stack_alloc(40)
    memset(record, 0, 40)
    length: i64 = 0
    while length < 16 and load_i8(name, length) != 0:
        length = length + 1
    if length == 16:
        pcc_errno_set(19)  # ENODEV
        return 0
    memcpy(record, name, length)
    result: i64 = _request(35123, record)
    if result < 0:
        pcc_errno_set(0 - result)
        return 0
    return load_i32(record, 16)


@c_abi_typed_export("if_indextoname", "ptr", ("i32", "ptr"))
def if_indextoname_c(index: i64, name: c_ptr) -> c_ptr:
    record: c_ptr = stack_alloc(40)
    memset(record, 0, 40)
    store_i32(record, 16, index)
    result: i64 = _request(35088, record)
    if result < 0:
        pcc_errno_set(6 if result == -19 else 0 - result)  # ENXIO for ENODEV
        return null()
    memcpy(name, record, 16)
    return name
