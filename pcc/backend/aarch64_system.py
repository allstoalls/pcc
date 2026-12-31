"""The finite AArch64 system-instruction set owned by pcc.

One table names every EL1 system register, barrier and maintenance operation
that pcc's assembler encodes and that ``pcc.unsafe`` exposes to a kernel. An
unlisted name is an error at compile time; nothing falls back to raw words.
"""
from __future__ import annotations

# name -> (op0, op1, CRn, CRm, op2, access), access being "rw" or "r".
SYSTEM_REGISTERS = {
    "midr_el1": (3, 0, 0, 0, 0, "r"),
    "mpidr_el1": (3, 0, 0, 0, 5, "r"),
    "id_aa64mmfr0_el1": (3, 0, 0, 7, 0, "r"),
    "sctlr_el1": (3, 0, 1, 0, 0, "rw"),
    "cpacr_el1": (3, 0, 1, 0, 2, "rw"),
    "ttbr0_el1": (3, 0, 2, 0, 0, "rw"),
    "ttbr1_el1": (3, 0, 2, 0, 1, "rw"),
    "tcr_el1": (3, 0, 2, 0, 2, "rw"),
    "spsr_el1": (3, 0, 4, 0, 0, "rw"),
    "elr_el1": (3, 0, 4, 0, 1, "rw"),
    "sp_el0": (3, 0, 4, 1, 0, "rw"),
    "currentel": (3, 0, 4, 2, 2, "r"),
    "esr_el1": (3, 0, 5, 2, 0, "rw"),
    "far_el1": (3, 0, 6, 0, 0, "rw"),
    "mair_el1": (3, 0, 10, 2, 0, "rw"),
    "vbar_el1": (3, 0, 12, 0, 0, "rw"),
    "tpidr_el1": (3, 0, 13, 0, 4, "rw"),
    "nzcv": (3, 3, 4, 2, 0, "rw"),
    "daif": (3, 3, 4, 2, 1, "rw"),
    "fpcr": (3, 3, 4, 4, 0, "rw"),
    "fpsr": (3, 3, 4, 4, 1, "rw"),
    "tpidr_el0": (3, 3, 13, 0, 2, "rw"),
    "cntfrq_el0": (3, 3, 14, 0, 0, "r"),
    "cntpct_el0": (3, 3, 14, 0, 1, "r"),
    "cntvct_el0": (3, 3, 14, 0, 2, "r"),
    "cntp_tval_el0": (3, 3, 14, 2, 0, "rw"),
    "cntp_ctl_el0": (3, 3, 14, 2, 1, "rw"),
    "cntp_cval_el0": (3, 3, 14, 2, 2, "rw"),
    "cntv_tval_el0": (3, 3, 14, 3, 0, "rw"),
    "cntv_ctl_el0": (3, 3, 14, 3, 1, "rw"),
    "cntv_cval_el0": (3, 3, 14, 3, 2, "rw"),
}

# Whole instructions without a register operand, by exact canonical spelling.
_FIXED_WORDS = {
    "eret": 0xD69F03E0,
    "wfi": 0xD503207F,
    "yield": 0xD503203F,
    "isb": 0xD5033FDF,
    "dsb sy": 0xD5033F9F,
    "dsb ish": 0xD5033B9F,
    "dsb ishst": 0xD5033A9F,
    "tlbi vmalle1is": 0xD508831F,
    "msr daifset, #15": 0xD5034FDF,
    "msr spsel, #1": 0xD50041BF,
}

# NZCV is condition state the compiler already owns, so it is an assembler
# operand only: a kernel cannot name it.
KERNEL_READABLE_REGISTERS = tuple(
    name for name in SYSTEM_REGISTERS if name != "nzcv"
)
KERNEL_WRITABLE_REGISTERS = tuple(
    name for name in KERNEL_READABLE_REGISTERS if SYSTEM_REGISTERS[name][5] == "rw"
)
KERNEL_BARRIERS = ("isb", "dsb_sy", "dsb_ish", "dsb_ishst", "dmb_ish")


def system_register_word(name: str, register: int, read: bool) -> int | None:
    """Encode one MRS/MSR, or None when the register or direction is unlisted."""
    entry = SYSTEM_REGISTERS.get(name)
    if entry is None or not 0 <= register <= 31:
        return None
    op0, op1, crn, crm, op2, access = entry
    if not read and access != "rw":
        return None
    word = 0xD5100000 | ((op0 - 2) << 19) | (op1 << 16) | (crn << 12)
    word |= (crm << 8) | (op2 << 5) | register
    if read:
        word |= 0x200000
    return word


def fixed_system_word(mnemonic: str, operands) -> int | None:
    """Encode one operand-free system instruction, or None when unlisted."""
    text = mnemonic
    if operands:
        text += " " + ", ".join([operand.strip().lower() for operand in operands])
    return _FIXED_WORDS.get(text)
