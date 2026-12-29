"""Darwin LP64 scalar interfaces over the PCC runtime and the process clock."""
from pcc import i64
from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, extern
from pcc.unsafe import clock_gettime, load_i64, null, stack_alloc, unsigned_div_i64

__pcc_freestanding__ = True

strtol = extern("strtol", (c_ptr, c_ptr, c_int32), c_int64)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)


@c_abi_typed_export("getenv", "ptr", ("ptr",))
def getenv_c(name: c_ptr) -> c_ptr:
    return pcc_platform_getenv(name)


@c_abi_typed_export("atol", "i64", ("ptr",))
def atol_c(text: c_ptr) -> i64:
    return strtol(text, null(), 10)


@c_abi_typed_export("labs", "i64", ("i64",))
def labs_c(value: i64) -> i64:
    return -value if value < 0 else value


@c_abi_typed_export("clock", "i64", ())
def clock_c() -> i64:
    # Darwin CLOCK_PROCESS_CPUTIME_ID, measured in microseconds by clock().
    value = stack_alloc(16)
    if clock_gettime(2, value) != 0:
        return -1
    return load_i64(value, 0) * 1000000 + unsigned_div_i64(load_i64(value, 8), 1000)
