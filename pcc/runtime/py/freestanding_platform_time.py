"""Freestanding wall clock, monotonic clock, and sleep primitives."""

from pcc import i64
from pcc.extern import c_abi_export
from pcc.unsafe import (
    call_i64_i64_ptr,
    clock_gettime,
    cstr,
    define_global_null_ptr_array,
    global_addr,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    nanosleep,
    null,
    ptr_add,
    ptr_is_null,
    stack_alloc,
    store_i64,
    store_ptr,
    unsigned_div_i64,
    unsigned_rem_i64,
)

__pcc_freestanding__ = True

# The clock_gettime of the page that Linux maps into each process (vDSO), which
# answers without entering the kernel. Null where there is none.
define_global_null_ptr_array("pcc_platform_kernel_clock", 1)


@c_abi_export("pcc_platform_find_kernel_clock")
def pcc_platform_find_kernel_clock(image) -> None:
    """Look clock_gettime up in the ELF image that the kernel mapped.

    Its name is ``__vdso_clock_gettime`` on x86-64 and ``__kernel_clock_gettime``
    on AArch64. The headers and the dynamic section hold offsets from ``image``.
    Without a symbol table of the known shape the clocks go on asking the kernel.
    """
    if load_i32(image, 0) != 1179403647:  # "\x7fELF"
        return
    header = ptr_add(image, load_i64(image, 32))
    stride: i64 = load_i32(image, 52) >> 16 & 65535
    count: i64 = load_i32(image, 56) & 65535
    dynamic = null()
    while count > 0 and ptr_is_null(dynamic):
        if load_i32(header, 0) == 2:  # PT_DYNAMIC
            dynamic = ptr_add(image, load_i64(header, 16))
        header = ptr_add(header, stride)
        count = count - 1
    if ptr_is_null(dynamic):
        return
    names: i64 = 0
    symbols: i64 = 0
    table: i64 = 0
    tag: i64 = load_i64(dynamic, 0)
    while tag != 0:
        if tag == 4:  # DT_HASH
            table = load_i64(dynamic, 8)
        elif tag == 5:  # DT_STRTAB
            names = load_i64(dynamic, 8)
        elif tag == 6:  # DT_SYMTAB
            symbols = load_i64(dynamic, 8)
        dynamic = ptr_add(dynamic, 16)
        tag = load_i64(dynamic, 0)
    if names == 0 or symbols == 0 or table == 0:
        return
    wanted = cstr("clock_gettime")
    # DT_HASH holds the number of buckets and then that of symbols.
    left: i64 = load_i32(image, table + 4)
    symbol = ptr_add(image, symbols)
    while left > 0:
        # st_name, st_info, st_other, st_shndx, st_value, st_size
        name = ptr_add(image, names + load_i32(symbol, 0))
        size: i64 = 0
        while load_i8(name, size) != 0:
            size = size + 1
        same: i64 = 0
        while same < 13 and size >= 13 and load_i8(name, size - 13 + same) == load_i8(wanted, same):
            same = same + 1
        if same == 13 and load_i32(symbol, 4) >> 16 != 0:
            store_ptr(global_addr("pcc_platform_kernel_clock"), 0, ptr_add(image, load_i64(symbol, 8)))
            return
        symbol = ptr_add(symbol, 24)
        left = left - 1


@c_abi_export("pcc_platform_ask_kernel_clock")
def _kernel_clock(kind: i64, value) -> i64:
    """1 if the kernel's own function wrote the clock ``kind`` to ``value``."""
    read = load_ptr(global_addr("pcc_platform_kernel_clock"), 0)
    # It returns a C int, whose upper half is not defined.
    if ptr_is_null(read) == 0 and (call_i64_i64_ptr(read, kind, value) & 4294967295) == 0:
        return 1
    return 0


@c_abi_export("pcc_platform_wall_time_us")
def pcc_platform_wall_time_us() -> i64:
    value = stack_alloc(16)
    if _kernel_clock(0, value) == 0 and clock_gettime(0, value) != 0:
        return 0
    return load_i64(value, 0) * 1000000 + unsigned_div_i64(load_i64(value, 8), 1000)


@c_abi_export("pcc_platform_monotonic_us")
def pcc_platform_monotonic_us() -> i64:
    value = stack_alloc(16)
    if _kernel_clock(1, value) == 0 and clock_gettime(1, value) != 0:
        return 0
    return load_i64(value, 0) * 1000000 + unsigned_div_i64(load_i64(value, 8), 1000)


@c_abi_export("pcc_platform_wall_time_ns")
def pcc_platform_wall_time_ns() -> i64:
    value = stack_alloc(16)
    if _kernel_clock(0, value) == 0 and clock_gettime(0, value) != 0:
        return 0
    return load_i64(value, 0) * 1000000000 + load_i64(value, 8)


@c_abi_export("pcc_platform_monotonic_ns")
def pcc_platform_monotonic_ns() -> i64:
    value = stack_alloc(16)
    if _kernel_clock(1, value) == 0 and clock_gettime(1, value) != 0:
        return 0
    return load_i64(value, 0) * 1000000000 + load_i64(value, 8)


@c_abi_export("pcc_platform_sleep_interruptible_ns")
def pcc_platform_sleep_interruptible_ns(delay_ns: i64) -> i64:
    """Sleep until the delay passes or a signal arrives; the time left in ns."""
    if delay_ns <= 0:
        return 0
    request = stack_alloc(16)
    remaining = stack_alloc(16)
    store_i64(request, 0, unsigned_div_i64(delay_ns, 1000000000))
    store_i64(request, 8, unsigned_rem_i64(delay_ns, 1000000000))
    store_i64(remaining, 0, 0)
    store_i64(remaining, 8, 0)
    if nanosleep(request, remaining) == 0:
        return 0
    return load_i64(remaining, 0) * 1000000000 + load_i64(remaining, 8)


@c_abi_export("pcc_platform_sleep_ns")
def pcc_platform_sleep_ns(delay_ns: i64) -> i64:
    if delay_ns <= 0:
        return 0
    request = stack_alloc(16)
    remaining = stack_alloc(16)
    store_i64(request, 0, unsigned_div_i64(delay_ns, 1000000000))
    store_i64(request, 8, unsigned_rem_i64(delay_ns, 1000000000))
    attempts: i64 = 0
    while nanosleep(request, remaining) != 0:
        if attempts >= 64:
            return -1
        seconds = load_i64(remaining, 0)
        nanoseconds = load_i64(remaining, 8)
        if seconds < 0 or nanoseconds < 0 or nanoseconds >= 1000000000:
            return -1
        old_request = request
        request = remaining
        remaining = old_request
        attempts = attempts + 1
    return 0
