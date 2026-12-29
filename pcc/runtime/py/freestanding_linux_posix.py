"""Numbered POSIX calls over the Linux kernel, without a C library.

``pcc_posix_call`` performs the operation ``number`` and returns its result,
or a negative errno. The numbers are the x86-64 ones; AArch64 has numbers of
its own. The numbers from 1000 are operations that the C library composes;
those that need no managed code are here, and ``pcc.stdlib.posix`` composes
the others. ``freestanding_darwin_posix`` is the same interface over
libSystem. A pointer is passed as its address.

setuid, setgid and their relatives change the calling thread alone, as the
kernel defines them; a C library would tell every thread.
"""

from pcc import i64
from pcc.extern import c_abi_export
from pcc.unsafe import (
    cstr, define_global_i64_array, global_addr, int_to_ptr, load_i8, load_i32, load_i64,
    ptr_to_int, stack_alloc, store_i32, store_i64, syscall6, target_platform_machine,
)

__pcc_freestanding__ = True

# The AArch64 number of each x86-64 number, -1 where the kernel has none.
define_global_i64_array(
    "pcc_linux_posix_aarch64_numbers",
    63, 64, -1, 57, -1, -1, -1, -1, 62, 222, -1, 215, -1, 134, 135, -1,
    29, 67, 68, 65, 66, -1, -1, -1, 124, 216, 227, -1, 233, -1, -1, -1,
    23, -1, -1, -1, 102, -1, 103, 172, 71, 198, 203, 202, 206, 207, 211, 212,
    210, 200, 201, 204, 205, 199, 208, 209, -1, -1, -1, 221, -1, 260, 129, 160,
    -1, -1, -1, -1, -1, -1, -1, -1, 25, 32, 82, 83, 45, 46, -1, 17,
    49, 50, -1, -1, -1, -1, -1, -1, -1, -1, -1, 52, -1, 55, -1, 166,
    -1, 163, 165, 179, 153, -1, 174, -1, 176, 146, 144, 175, 177, 154, 173, -1,
    157, 145, 143, 158, 159, 147, 148, 149, 150, 155, -1, -1, 156, -1, -1, 136,
    137, -1, 133, 132, -1, -1, -1, -1, -1, 43, 44, -1, 141, 140, 118, 121,
    119, 120, 125, 126, 127, -1, -1, -1, -1, -1, -1, -1, -1, 167, -1, -1,
    164, 51, 81, -1, -1, -1, -1, -1, -1, -1, 161, -1, -1, -1, -1, -1,
    -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, 178, -1, 5, 6, 7, 8,
    9, 10, 11, 12, 13, 14, 15, 16, -1, -1, -1, 122, 123, -1, -1, -1,
    -1, -1, -1, -1, -1, -1, -1, -1, -1, 61, -1, -1, -1, 223, -1, -1,
    -1, -1, -1, 112, 113, 114, 115, -1, -1, 21, 131, -1, -1, -1, -1, -1,
    -1, -1, -1, -1, -1, -1, -1, 95, -1, -1, -1, -1, -1, -1, -1, -1,
    -1, 56, 34, 33, 54, -1, 79, 35, 38, 37, 36, 78, 53, 48, -1, -1,
    97, -1, -1, 76, -1, -1, -1, -1, 88, -1, -1, 85, -1, 47, 86, 87,
    242, -1, 19, 20, 24, 59, -1, 69, 70, -1, -1, -1, -1, -1, 261, -1,
    -1, -1, 267, -1, 268, -1, -1, -1, -1, -1, -1, -1, 276, -1, 278, 279,
    -1, -1, 281, -1, -1, -1, 285, 286, 287, -1, -1, -1, 291,
)


@c_abi_export("pcc_linux_posix_aarch64_call")
def _aarch64_call(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    if number == 33:  # dup2: dup3 refuses equal descriptors
        if a == b:
            result: i64 = syscall6(25, a, 1, 0, 0, 0, 0)  # F_GETFD
            if result < 0:
                return result
            return b
        return syscall6(24, a, b, 0, 0, 0, 0)
    if number == 7:  # poll: ppoll takes a timespec, which it changes
        limit: i64 = 0
        if c >= 0:
            wait = stack_alloc(16)
            store_i64(wait, 0, c // 1000)
            store_i64(wait, 8, c % 1000 * 1000000)
            limit = ptr_to_int(wait)
        return syscall6(73, a, b, limit, 0, 8, 0)
    if number == 23:  # select: pselect6 takes a timespec
        limit = 0
        if e != 0:
            wait = stack_alloc(16)
            store_i64(wait, 0, load_i64(int_to_ptr(e), 0))
            store_i64(wait, 8, load_i64(int_to_ptr(e), 8) * 1000)
            limit = ptr_to_int(wait)
        return syscall6(72, a, b, c, d, limit, 0)
    if number == 232:  # epoll_wait: epoll_pwait without a signal mask
        return syscall6(22, a, b, c, d, 0, 8)
    if number == 56:  # clone, whose other operands a copy of the process leaves 0
        return syscall6(220, a, 0, 0, 0, 0, 0)
    if number == 57:  # fork: clone with SIGCHLD alone keeps stack and TLS
        return syscall6(220, 17, 0, 0, 0, 0, 0)
    if number == 111:  # getpgrp
        return syscall6(155, 0, 0, 0, 0, 0, 0)
    if number >= 424 and number <= 462:  # one table for all machines
        return syscall6(number, a, b, c, d, e, f)
    if number < 0 or number > 332:
        return -38
    mapped: i64 = load_i64(global_addr("pcc_linux_posix_aarch64_numbers"), number * 8)
    if mapped < 0:
        return -38
    return syscall6(mapped, a, b, c, d, e, f)


@c_abi_export("pcc_linux_posix_kernel_call")
def _kernel_call(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    if load_i8(target_platform_machine(), 0) == 97:
        return _aarch64_call(number, a, b, c, d, e, f)
    return syscall6(number, a, b, c, d, e, f)


@c_abi_export("pcc_linux_posix_signal_default")
def _signal_default(number: i64) -> i64:
    # The kernel's sigaction: handler, flags, restorer and a 64-bit mask.
    action = stack_alloc(32)
    store_i64(action, 0, 0)
    store_i64(action, 8, 0)
    store_i64(action, 16, 0)
    store_i64(action, 24, 0)
    return _kernel_call(13, number, ptr_to_int(action), 0, 8, 0, 0)


@c_abi_export("pcc_linux_posix_interrupt")
def _interrupt(number: i64, interrupt: i64) -> i64:
    """siginterrupt: the kernel's sigaction with another SA_RESTART."""
    action = stack_alloc(32)
    result: i64 = _kernel_call(13, number, 0, ptr_to_int(action), 8, 0, 0)
    if result < 0:
        return result
    flags: i64 = load_i64(action, 8) & -268435457
    if interrupt == 0:
        flags = flags | 268435456
    store_i64(action, 8, flags)
    return _kernel_call(13, number, ptr_to_int(action), 0, 8, 0, 0)


@c_abi_export("pcc_system_thread_identity")
def pcc_system_thread_identity() -> i64:
    """The calling thread, for pcc_system_thread_signal."""
    return _kernel_call(186, 0, 0, 0, 0, 0, 0)


@c_abi_export("pcc_system_thread_number")
def pcc_system_thread_number() -> i64:
    """The number by which the system's tools show the calling thread."""
    return pcc_system_thread_identity()


@c_abi_export("pcc_system_thread_set_name")
def pcc_system_thread_set_name(name: c_ptr) -> i64:
    """Give the calling thread the name that the system's tools show. 0 or a
    negative errno."""
    return _kernel_call(157, 15, ptr_to_int(name), 0, 0, 0, 0)  # prctl(PR_SET_NAME)


@c_abi_export("pcc_system_thread_signal")
def pcc_system_thread_signal(thread: i64, number: i64) -> i64:
    """0 or a negative errno."""
    return _kernel_call(234, _kernel_call(39, 0, 0, 0, 0, 0, 0), thread, number, 0, 0, 0)


@c_abi_export("pcc_system_alternate_stack")
def pcc_system_alternate_stack(address: i64, size: i64) -> i64:
    """Handlers installed for it run on this memory in the calling thread."""
    stack = stack_alloc(24)
    store_i64(stack, 0, address)
    store_i64(stack, 8, 0)
    store_i64(stack, 16, size)
    return _kernel_call(131, ptr_to_int(stack), 0, 0, 0, 0, 0)


@c_abi_export("pcc_system_action_flags")
def pcc_system_action_flags(action, restart: i64) -> None:
    """SA_ONSTACK with SA_RESTART, or with SA_NODEFER."""
    store_i32(action, 136, 402653184 if restart != 0 else 1207959552)


@c_abi_export("pcc_linux_posix_login_tty")
def _login_tty(fd: i64) -> i64:
    _kernel_call(112, 0, 0, 0, 0, 0, 0)
    result: i64 = _kernel_call(16, fd, 21518, 0, 0, 0, 0)  # TIOCSCTTY
    if result < 0:
        return result
    target: i64 = 0
    while target < 3:
        while True:
            result = _kernel_call(33, fd, target, 0, 0, 0, 0)
            if result != -16 and result != -4:  # EBUSY, EINTR
                break
        if result < 0:
            return result
        target = target + 1
    if fd > 2:
        _kernel_call(3, fd, 0, 0, 0, 0, 0)
    return 0


@c_abi_export("pcc_linux_posix_close_others")
def _close_others(start: i64, keep: i64, count: i64) -> i64:
    """Close every descriptor from ``start`` on but the ``count`` ascending
    64-bit ones at ``keep``."""
    kept = int_to_ptr(keep)
    first: i64 = start
    index: i64 = 0
    result: i64 = 0
    while index <= count:
        last: i64 = 4294967295
        if index < count:
            last = load_i64(kept, index * 8) - 1
        if last >= first:
            result = _kernel_call(436, first, last, 0, 0, 0, 0)  # close_range
            if result < 0:
                break
        if index < count and last + 2 > first:
            first = last + 2
        index = index + 1
    if result >= 0:
        return 0
    # A kernel before 5.9. Its list of this process's descriptors names them.
    flags: i64 = 540672 if load_i8(target_platform_machine(), 0) == 97 else 589824
    folder: i64 = _kernel_call(257, -100, ptr_to_int(cstr("/proc/self/fd")), flags, 0, 0, 0)
    if folder < 0:
        return folder
    entries = stack_alloc(4096)
    while True:
        size: i64 = _kernel_call(217, folder, ptr_to_int(entries), 4096, 0, 0, 0)
        if size <= 0:
            break
        offset: i64 = 0
        while offset < size:
            fd: i64 = 0
            at: i64 = offset + 19
            while load_i8(entries, at) >= 48 and load_i8(entries, at) <= 57:
                fd = fd * 10 + load_i8(entries, at) - 48
                at = at + 1
            close_it: i64 = 1 if at > offset + 19 and fd >= start and fd != folder else 0
            index = 0
            while index < count:
                if load_i64(kept, index * 8) == fd:
                    close_it = 0
                index = index + 1
            if close_it:
                _kernel_call(3, fd, 0, 0, 0, 0, 0)
            offset = offset + (load_i8(entries, offset + 16) & 255) + ((load_i8(entries, offset + 17) & 255) << 8)
    _kernel_call(3, folder, 0, 0, 0, 0, 0)
    return 0


@c_abi_export("pcc_linux_posix_stat_record")
def _stat_record(directory: i64, name: i64, flags: i64, output: i64) -> i64:
    """newfstatat, written as the record of ``pcc.unsafe.fstat_fields``."""
    record = int_to_ptr(output)
    status = stack_alloc(144)
    result: i64 = _kernel_call(262, directory, name, ptr_to_int(status), flags, 0, 0)
    if result < 0:
        return result
    store_i64(record, 8, load_i64(status, 8))
    store_i64(record, 16, load_i64(status, 0))
    if load_i8(target_platform_machine(), 0) == 97:
        store_i64(record, 0, load_i32(status, 16) & 4294967295)
        store_i64(record, 24, load_i32(status, 20) & 4294967295)
        store_i64(record, 32, load_i32(status, 24) & 4294967295)
        store_i64(record, 40, load_i32(status, 28) & 4294967295)
        store_i64(record, 104, load_i32(status, 56))
        store_i64(record, 120, load_i64(status, 32))
    else:
        store_i64(record, 0, load_i32(status, 24) & 4294967295)
        store_i64(record, 24, load_i64(status, 16))
        store_i64(record, 32, load_i32(status, 28) & 4294967295)
        store_i64(record, 40, load_i32(status, 32) & 4294967295)
        store_i64(record, 104, load_i64(status, 56))
        store_i64(record, 120, load_i64(status, 40))
    store_i64(record, 48, load_i64(status, 48))
    # Access, modification and change time: seconds and nanoseconds each.
    offset: i64 = 0
    while offset < 48:
        store_i64(record, 56 + offset, load_i64(status, 72 + offset))
        offset = offset + 8
    store_i64(record, 112, load_i64(status, 64))
    return 0


@c_abi_export("pcc_linux_posix_library_call")
def _library_call(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    if number == 1005:  # seteuid
        return _kernel_call(117, -1, a, -1, 0, 0, 0)
    if number == 1006:  # setegid
        return _kernel_call(119, -1, a, -1, 0, 0, 0)
    if number == 1018:  # grantpt: the kernel sets the owner of the device
        return 0
    if number == 1019:  # unlockpt: TIOCSPTLCK
        unlock = stack_alloc(8)
        store_i64(unlock, 0, 0)
        return _kernel_call(16, a, 1074025521, ptr_to_int(unlock), 0, 0, 0)
    if number == 1020:
        return _login_tty(a)
    if number == 1021:  # mkfifoat
        return _kernel_call(259, a, b, c | 4096, 0, 0, 0)
    if number == 1040:  # tcgetattr: TCGETS
        return _kernel_call(16, a, 21505, b, 0, 0, 0)
    if number == 1041:  # tcsetattr: TCSETS, TCSETSW, TCSETSF
        if b < 0 or b > 2:
            return -22
        return _kernel_call(16, a, 21506 + b, c, 0, 0, 0)
    if number == 1042:  # tcsendbreak: TCSBRK, or TCSBRKP in tenths of a second
        if b <= 0:
            return _kernel_call(16, a, 21513, 0, 0, 0, 0)
        return _kernel_call(16, a, 21541, (b + 99) // 100, 0, 0, 0)
    if number == 1043:  # tcdrain
        return _kernel_call(16, a, 21513, 1, 0, 0, 0)
    if number == 1044:  # tcflush: TCFLSH
        return _kernel_call(16, a, 21515, b, 0, 0, 0)
    if number == 1045:  # tcflow: TCXONC
        return _kernel_call(16, a, 21514, b, 0, 0, 0)
    if number == 1050:
        return _signal_default(a)
    if number == 1052:
        return _interrupt(a, b)
    if number == 1060:
        return _close_others(a, b, c)
    if number == 1061:
        # F_SETFD: 0 keeps the descriptor open across an exec.
        return _kernel_call(72, a, 2, 0 if b != 0 else 1, 0, 0, 0)
    if number == 1262:
        return _stat_record(a, b, c, d)
    return -38


@c_abi_export("pcc_posix_call")
def pcc_posix_call(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    if number >= 1000:
        return _library_call(number, a, b, c, d, e, f)
    if number == 13 or number == 14:  # these take the size of a signal set
        return _kernel_call(number, a, b, c, 8, 0, 0)
    if number == 127 or number == 130:
        return _kernel_call(number, a, 8, 0, 0, 0, 0)
    if number == 140:  # getpriority: the kernel returns 20 - priority
        result: i64 = _kernel_call(140, a, b, 0, 0, 0, 0)
        if result < 0:
            return result
        store_i64(int_to_ptr(c), 0, 20 - result)
        return 0
    if number == 280 and b == 0:  # futimens
        return _kernel_call(280, a, 0, c, 0, 0, 0)
    if number == 295 or number == 296:  # the offset has a high word
        return _kernel_call(number, a, b, c, d, 0, 0)
    return _kernel_call(number, a, b, c, d, e, f)
