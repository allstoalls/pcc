"""Volatile access and AArch64 EL1 intrinsics for code that runs without an OS.

Volatile accesses are ordinary target-independent IR. Each privileged
operation is a call to one leaf routine with a fixed symbol, which only
``pcc.backend.aarch64_kernel_image`` defines, so a hosted program that names
one fails to link instead of trapping at run time.
"""
from pcc.backend.aarch64_system import (
    KERNEL_BARRIERS,
    KERNEL_READABLE_REGISTERS,
    KERNEL_WRITABLE_REGISTERS,
)
from pcc.frontends.python.py_ast import StrLit
from pcc.ir import ir

_VOLATILE_WIDTHS = {"i8": 8, "i16": 16, "i32": 32, "i64": 64}

# intrinsic -> (literal operand choices, parameter kinds, returns an integer).
# A literal operand selects the routine and is not passed to it.
_MACHINE_INTRINSICS = {
    "aarch64_sysreg_read": (KERNEL_READABLE_REGISTERS, "", True),
    "aarch64_sysreg_write": (KERNEL_WRITABLE_REGISTERS, "i", False),
    "aarch64_barrier": (KERNEL_BARRIERS, "", False),
    "aarch64_wait_for_interrupt": ((), "", False),
    "aarch64_hypervisor_call": ((), "iiii", True),
    "aarch64_secure_monitor_call": ((), "iiii", True),
    "aarch64_tlb_invalidate_all": ((), "", False),
    "aarch64_tlb_invalidate_page": ((), "i", False),
    "aarch64_resume_frame": ((), "p", False),
}

KERNEL_INTRINSICS = tuple(
    ["volatile_load_" + width for width in _VOLATILE_WIDTHS]
    + ["volatile_store_" + width for width in _VOLATILE_WIDTHS]
    + list(_MACHINE_INTRINSICS)
)


def _routine_symbol(intrinsic: str, choice: str) -> str:
    if intrinsic == "aarch64_sysreg_read":
        return "pcc_aarch64_read_" + choice
    if intrinsic == "aarch64_sysreg_write":
        return "pcc_aarch64_write_" + choice
    if intrinsic == "aarch64_barrier":
        return "pcc_aarch64_barrier_" + choice
    return "pcc_" + intrinsic


def boundary_symbols() -> dict[str, tuple[str, ...]]:
    """Every routine each intrinsic may reach, for the freestanding verifier."""
    symbols = {}
    for intrinsic, (choices, _parameters, _result) in _MACHINE_INTRINSICS.items():
        symbols[intrinsic] = tuple(
            [_routine_symbol(intrinsic, choice) for choice in (choices or ("",))]
        )
    return symbols


def emit(owner, intrinsic, expr):
    if intrinsic.startswith("volatile_"):
        return _emit_volatile(owner, intrinsic, expr)
    choices, parameters, returns_integer = _MACHINE_INTRINSICS[intrinsic]
    literals = 1 if choices else 0
    owner._unsafe_expect_arity(intrinsic, expr, literals + len(parameters))
    if (owner._target_machine_text() not in ("aarch64", "arm64")
            or owner._target_sys_platform_text() != "linux"):
        raise NotImplementedError(
            "pcc.unsafe." + intrinsic + " requires an AArch64 kernel image"
        )
    choice = ""
    if choices:
        operand = expr.args[0]
        if not isinstance(operand, StrLit):
            raise NotImplementedError(
                "pcc.unsafe." + intrinsic + " needs a string literal operand"
            )
        choice = operand.value
        if choice not in choices:
            raise NotImplementedError(
                "pcc.unsafe." + intrinsic + " does not support " + repr(choice)
                + "; allowed: " + ", ".join(choices)
            )
    i64 = ir.IntType(64)
    pointer = ir.IntType(8).as_pointer()
    types = []
    values = []
    for index, kind in enumerate(parameters):
        operand = expr.args[literals + index]
        if kind == "p":
            types.append(pointer)
            values.append(owner._unsafe_address_arg(operand))
        else:
            types.append(i64)
            values.append(owner._unsafe_i64_arg(operand))
    function = owner._declare_external_function(
        _routine_symbol(intrinsic, choice), i64 if returns_integer else ir.VoidType(), types,
    )
    result = owner.builder.call(function, values)
    return result if returns_integer else owner._unsafe_void_result()


def _emit_volatile(owner, intrinsic, expr):
    load = intrinsic.startswith("volatile_load_")
    owner._unsafe_expect_arity(intrinsic, expr, 2 if load else 3)
    width = _VOLATILE_WIDTHS[intrinsic.rsplit("_", 1)[1]]
    i64 = ir.IntType(64)
    memory_type = ir.IntType(width)
    # Natural alignment is part of the contract: a device register must be
    # reached by one access of exactly this width.
    align = width // 8
    address = owner._unsafe_typed_addr(
        owner._unsafe_address_arg(expr.args[0]),
        owner._unsafe_i64_arg(expr.args[1]),
        memory_type,
    )
    if load:
        value = owner.builder.load_volatile(
            address, name=owner._fresh("unsafe.volatile.load"), align=align,
        )
        if width == 64:
            return value
        return owner.builder.sext(value, i64, name=owner._fresh("unsafe.volatile.to.i64"))
    value = owner._unsafe_i64_arg(expr.args[2])
    if width != 64:
        value = owner.builder.trunc(value, memory_type, name=owner._fresh("unsafe.volatile.from.i64"))
    owner.builder.store_volatile(value, address, align=align)
    return owner._unsafe_void_result()
