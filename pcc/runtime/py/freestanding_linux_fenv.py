"""C11 floating-point exception providers for Linux x86-64."""
from pcc.extern import c_abi_typed_export
from pcc import i64
from pcc.unsafe import x86_fenv_clear, x86_fenv_raise, x86_fenv_test

__pcc_freestanding__ = True


@c_abi_typed_export("fetestexcept", "i32", ("i32",))
def pcc_fetestexcept(excepts: i64) -> i64:
    return x86_fenv_test(excepts)


@c_abi_typed_export("feclearexcept", "i32", ("i32",))
def pcc_feclearexcept(excepts: i64) -> i64:
    return x86_fenv_clear(excepts)


@c_abi_typed_export("feraiseexcept", "i32", ("i32",))
def pcc_feraiseexcept(excepts: i64) -> i64:
    if (excepts & 0x3d) == 0:
        return 0
    return x86_fenv_raise(excepts)
