"""Process identity for Linux and Windows. Darwin uses the OS entry."""
from pcc import i64
from pcc.extern import c_abi_typed_export, c_int64, extern

__pcc_freestanding__ = True

pcc_platform_getpid = extern("pcc_platform_getpid", (), c_int64)


@c_abi_typed_export("getpid", "i32", ())
def getpid_c() -> i64:
    return pcc_platform_getpid()
