"""Encode one AArch64 instruction and its scalar operands.

Layout, branch relaxation and the structured instruction stream belong to
arm64_encode. The text encoder depends only on scalar encoding helpers and
the relocation schema. This keeps the two large instruction selectors in
separate compilation units without introducing a second operand dialect.
"""

from __future__ import annotations

from . import macho_spec as spec
from .aarch64_fp_immediates import direct_fp_immediate_encoding
from .aarch64_system import fixed_system_word, system_register_word
from .macho_obj import Relocation


class EncodeError(Exception):
    """The instruction is outside the differentially proven subset."""


def encode_emitted_nop_parts() -> int:
    """Canonical fixed word shared by text and native fragment producers."""
    return 0xD503201F


def encode_prefetch_base(hint: int, base: int) -> int:
    """A64 PRFM (unsigned immediate), with an unmodified base and imm12=0."""
    if not 0 <= hint < 32 or not 0 <= base < 32:
        raise EncodeError("invalid AArch64 prefetch hint or base register")
    return 0xF9800000 | (base << 5) | hint


# --- operand parsing --------------------------------------------------------

_XREG_ALIASES = {"fp": 29, "lr": 30}

# Arm ARM, floating-point data-processing (2 source), scalar S/D forms.
_SCALAR_FP_BINARY = {
    "fmul": 0x0800, "fdiv": 0x1800, "fadd": 0x2800, "fsub": 0x3800,
    "fmax": 0x4800, "fmin": 0x5800,
}


def _reg(tok: str) -> tuple[int, bool]:
    """Parse a register -> (number, is64). sp/zr map to 31 in their domains."""
    t = tok.strip().lower().rstrip(",")
    if t == "sp":
        return 31, True
    if t == "wsp":
        return 31, False
    if t == "xzr":
        return 31, True
    if t == "wzr":
        return 31, False
    if t in _XREG_ALIASES:
        return _XREG_ALIASES[t], True
    if t and t[0] in "xw" and t[1:].isdigit():
        n = int(t[1:])
        if 0 <= n <= 30:
            return n, t[0] == "x"
    raise EncodeError(f"bad register {tok!r}")


def _imm(tok: str) -> int:
    t = tok.strip().rstrip(",")
    if not t.startswith("#"):
        raise EncodeError(f"expected immediate, got {tok!r}")
    return int(t[1:], 0)


def _imm_exact(tok: str):
    # A bitmask immediate is a 64-bit pattern (``#0x8000000000000000``); the
    # unannotated return keeps it exact instead of an i64 lane, which raised
    # (formerly zeroed) in pcc's own build.
    t = tok.strip().rstrip(",")
    if not t.startswith("#"):
        raise EncodeError(f"expected immediate, got {tok!r}")
    return int(t[1:], 0)


def _fp_imm8(tok: str) -> int:
    """Encode the direct FP literals emitted by the self backend.

    AArch64's scalar ``fmov`` immediate is an encoded 8-bit floating-point
    value rather than an IEEE bit pattern.  The materializer currently emits
    only these two direct literals; all other constants travel through a GPR.
    Keep this inventory exact and fail closed when the emitter grows.
    """
    t = tok.strip().rstrip(",")
    if not t.startswith("#"):
        raise EncodeError(f"expected floating immediate, got {tok!r}")
    literal = t[1:]
    encoded = direct_fp_immediate_encoding(literal)
    if encoded is None:
        raise EncodeError(f"floating immediate {tok!r} is not proven")
    return encoded


def _vreg8b(tok: str) -> int:
    """Parse 'vN.8b' -> N (the only vector shape the emitter uses: popcount)."""
    t = tok.strip().rstrip(",").lower()
    if t.endswith(".8b") and t.startswith("v") and t[1:-3].isdigit():
        n = int(t[1:-3])
        if 0 <= n <= 31:
            return n
    raise EncodeError(f"bad vector register {tok!r} (only vN.8b is proven)")


# FEAT_SHA256 rounds and schedule, plus the three full-vector operations they
# need. Suffixed names keep vector operands away from the scalar spellings.
SHA256_VECTOR_OPERATIONS = {
    "sha256h": (0x5E004000, True),
    "sha256h2": (0x5E005000, True),
    "sha256su0": (0x5E282800, False),
    "sha256su1": (0x5E006000, True),
    "add.4s": (0x4EA08400, True),
    "mov.16b": (0x4EA01C00, False),
    "rev32.16b": (0x6E200800, False),
}


def encode_sha256_vector(operation: str, destination: int, left: int, right: int = -1) -> int:
    if operation not in SHA256_VECTOR_OPERATIONS:
        raise EncodeError("unsupported SHA-256 vector operation")
    base, takes_right = SHA256_VECTOR_OPERATIONS[operation]
    if not 0 <= destination <= 31 or not 0 <= left <= 31:
        raise EncodeError("SHA-256 vector register index out of range")
    if takes_right != (right >= 0) or right > 31:
        raise EncodeError("invalid SHA-256 vector operand count")
    if operation == "mov.16b":  # ORR (vector) with both sources equal
        right = left
    word = base | (left << 5) | destination
    return word | (right << 16) if right >= 0 else word


def sha256_vector_operands(operation: str, destination: int, left: int, right: int = -1) -> list[str]:
    """Assembly spelling of the operands, shared by the emitter and parser."""
    if operation in ("sha256h", "sha256h2"):
        return ["q" + str(destination), "q" + str(left), "v" + str(right) + ".4s"]
    lanes = ".16b" if operation in ("mov.16b", "rev32.16b") else ".4s"
    names = ["v" + str(destination) + lanes, "v" + str(left) + lanes]
    if right >= 0:
        names.append("v" + str(right) + lanes)
    return names


def _parse_sha256_vector(mnemonic: str, ops: list[str]) -> int:
    """Encode a SHA-256 vector instruction, or -1 for any other line."""
    operation = mnemonic
    if not mnemonic.startswith("sha256"):
        if not ops or ops[0][:1].lower() != "v" or mnemonic not in ("add", "mov", "rev32"):
            return -1
        operation = mnemonic + (".4s" if mnemonic == "add" else ".16b")
    numbers = []
    for op in ops:
        digits = op.strip().lower()[1:].split(".")[0]
        if not digits.isdigit():
            raise EncodeError("bad SHA-256 vector operand " + repr(op))
        numbers.append(int(digits))
    if len(numbers) not in (2, 3):
        raise EncodeError("invalid SHA-256 vector operand count")
    right = numbers[2] if len(numbers) == 3 else -1
    word = encode_sha256_vector(operation, numbers[0], numbers[1], right)
    if [op.strip().lower() for op in ops] != sha256_vector_operands(
            operation, numbers[0], numbers[1], right):
        raise EncodeError("SHA-256 vector arrangement is not supported")
    return word


def _vector_register(tok: str) -> int:
    t = tok.strip().lower()
    if t[:1] == "q" and t[1:].isdigit() and int(t[1:]) <= 31:
        return int(t[1:])
    raise EncodeError(f"bad vector register {tok!r}")


def _freg(tok: str) -> tuple[int, str]:
    """Parse a float register -> (number, 'd'|'s')."""
    t = tok.strip().lower().rstrip(",")
    if t and t[0] in "ds" and t[1:].isdigit():
        n = int(t[1:])
        if 0 <= n <= 31:
            return n, t[0]
    raise EncodeError(f"bad float register {tok!r}")


def _scalar_freg(tok: str) -> tuple[int, str]:
    """`_freg` for the instruction that also has half-precision registers."""
    t = tok.strip().lower().rstrip(",")
    if t[:1] == "h" and t[1:].isdigit() and int(t[1:]) <= 31:
        return int(t[1:]), "h"
    return _freg(tok)


def _reg_kind(tok: str) -> str:
    """'x'/'w'/'d'/'s' for dispatching mixed-domain instructions."""
    t = tok.strip().lower().rstrip(",")
    if t in ("sp", "xzr", "lr", "fp") or (t and t[0] == "x" and t[1:].isdigit()):
        return "x"
    if t in ("wsp", "wzr") or (t and t[0] == "w" and t[1:].isdigit()):
        return "w"
    if t and t[0] == "d" and t[1:].isdigit():
        return "d"
    if t and t[0] == "s" and t[1:].isdigit():
        return "s"
    raise EncodeError(f"bad register {tok!r}")


_COND = {
    "eq": 0, "ne": 1, "cs": 2, "hs": 2, "cc": 3, "lo": 3, "mi": 4, "pl": 5,
    "vs": 6, "vc": 7, "hi": 8, "ls": 9, "ge": 10, "lt": 11, "gt": 12, "le": 13,
}


def _cond(tok: str) -> int:
    t = tok.strip().rstrip(",").lower()
    if t not in _COND:
        raise EncodeError(f"bad condition code {tok!r}")
    return _COND[t]


def _split_operands(rest: str) -> list[str]:
    """Split on commas not inside brackets: 'x0, [x1, #8]' -> ['x0', '[x1, #8]']."""
    out, depth, cur = [], 0, ""
    for ch in rest:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def _mem(tok: str) -> tuple[int, int, str]:
    """Parse '[xN]' / '[xN, #imm]' -> (base, imm, mode). mode: '', 'pre', 'post'
    is handled by the caller for ldp/stp."""
    t = tok.strip()
    if not (t.startswith("[") and (t.endswith("]") or t.endswith("]!"))):
        raise EncodeError(f"bad memory operand {tok!r}")
    pre = t.endswith("]!")
    inner = t[1:-2] if pre else t[1:-1]
    parts = [p.strip() for p in inner.split(",")]
    base, base64 = _reg(parts[0])
    if not base64:
        raise EncodeError(f"memory base must be 64-bit: {tok!r}")
    imm = _imm(parts[1]) if len(parts) > 1 else 0
    if len(parts) > 2:
        raise EncodeError(f"unsupported memory operand {tok!r}")
    return base, imm, "pre" if pre else ""


# --- ARMv8.1 LSE atomics -----------------------------------------------------

_LSE_ORDERING_SUFFIXES = ("", "a", "l", "al")
# (o3, opc) of the atomic memory operation class: LDADD/LDCLR/LDEOR/LDSET and SWP.
_LSE_RMW_OPCODES = {
    "ldadd": (0, 0), "ldclr": (0, 1), "ldeor": (0, 2), "ldset": (0, 3), "swp": (1, 0),
}


def lse_atomic_mnemonic_parts(mnemonic: str):
    """Split an LSE mnemonic into (base, ordering, size), or return None.

    ``base`` is ldadd/ldclr/ldeor/ldset/swp/cas; ``ordering`` is "", "a", "l"
    or "al" (acquire/release bits); ``size`` is "b", "h" or "" (W or X by the
    registers).  The ordering suffix precedes the size suffix: ``ldaddalb``.
    """
    name = mnemonic.lower()
    for base in ("ldadd", "ldclr", "ldeor", "ldset", "swp", "cas"):
        if not name.startswith(base):
            continue
        rest = name[len(base):]
        size = ""
        if rest.endswith("b") or rest.endswith("h"):
            size = rest[-1]
            rest = rest[:-1]
        if rest in _LSE_ORDERING_SUFFIXES:
            return base, rest, size
        return None
    return None


def lse_atomic_kind(mnemonic: str) -> int:
    """0: not LSE. 1: LD<op>/SWP read Rs and write Rt. 2: CAS reads Rs and Rt and writes Rs."""
    parts = lse_atomic_mnemonic_parts(mnemonic)
    if parts is None:
        return 0
    return 2 if parts[0] == "cas" else 1


def _encode_lse_atomic(mn: str, ops: list, line: str) -> int:
    """LD<op>/SWP: size 111000 A R 1 Rs o3 opc 00 Rn Rt; CAS: size 0010001 L 1 Rs o0 11111 Rn Rt."""
    parts = lse_atomic_mnemonic_parts(mn)
    if parts is None or len(ops) != 3:
        raise EncodeError(f"bad LSE atomic: {line!r}")
    base, ordering, size_suffix = parts
    rs, s64 = _reg(ops[0])
    rt, t64 = _reg(ops[1])
    rn, imm, mode = _mem(ops[2])
    if imm or mode:
        raise EncodeError(f"{mn} takes a bare [Xn|SP] address: {line!r}")
    if s64 != t64:
        raise EncodeError(f"{mn} register widths differ: {line!r}")
    if size_suffix:
        if s64:
            raise EncodeError(f"{mn} takes W registers: {line!r}")
        size = 0 if size_suffix == "b" else 1
    else:
        size = 3 if s64 else 2
    acquire = 1 if ordering in ("a", "al") else 0
    release = 1 if ordering in ("l", "al") else 0
    if base == "cas":
        return ((size << 30) | 0x08A07C00 | (acquire << 22) | (rs << 16)
                | (release << 15) | (rn << 5) | rt)
    o3, opc = _LSE_RMW_OPCODES[base]
    return ((size << 30) | 0x38200000 | (acquire << 23) | (release << 22) | (rs << 16)
            | (o3 << 15) | (opc << 12) | (rn << 5) | rt)


# --- bitmask (logical) immediates -------------------------------------------


_LOGICAL_IMM_CACHE: dict = {}


def _logical_imm(value, is64: bool) -> tuple[int, int, int]:
    """Encode a bitmask immediate -> (N, immr, imms); EncodeError if impossible.

    ``value`` is unannotated: a 64-bit pattern with the top bit set does not
    fit pcc's i64 lane.  The exact arithmetic is memoized -- a module repeats
    a handful of masks thousands of times.
    """
    key = (value, is64)
    cached = _LOGICAL_IMM_CACHE.get(key)
    if cached is not None:
        return cached
    encoded = _logical_imm_uncached(value, is64)
    _LOGICAL_IMM_CACHE[key] = encoded
    return encoded


def _logical_imm_uncached(value, is64: bool) -> tuple[int, int, int]:
    size = 64 if is64 else 32
    mask = (1 << size) - 1
    value &= mask
    if value in (0, mask):
        raise EncodeError(f"immediate {value:#x} is not a valid bitmask immediate")
    # Find the smallest element size whose repetition produces the value.
    for esize in (2, 4, 8, 16, 32, 64):
        if esize > size:
            break
        emask = (1 << esize) - 1
        elem = value & emask
        repeated = 0
        for i in range(0, size, esize):
            repeated |= elem << i
        if repeated != value:
            continue
        # elem must be a rotated run of ones: rotate until it is 0..01..1
        for rot in range(esize):
            rotated = ((elem >> rot) | (elem << (esize - rot))) & emask
            ones = bin(rotated).count("1")
            if rotated == (1 << ones) - 1 and 0 < ones < esize:
                immr = (esize - rot) % esize
                imms = ({2: 0x3C, 4: 0x38, 8: 0x30, 16: 0x20, 32: 0x00, 64: 0x00}[esize]
                        | (ones - 1))
                n_bit = 1 if esize == 64 else 0
                return n_bit, immr, imms
    raise EncodeError(f"immediate {value:#x} is not a valid bitmask immediate")


# --- per-family encoders -----------------------------------------------------


def _sf(is64: bool) -> int:
    return 1 << 31 if is64 else 0


_REGISTER_SHIFT_KINDS = {"lsl": 0, "lsr": 1, "asr": 2, "ror": 3}


def _shifted_register_operand(ops, index: int, line: str, allowed):
    """Parse an optional ``<kind> #<amount>`` register-shift operand.

    Returns ``(shift, shift_kind)``; ``(0, 0)`` when the operand is absent.
    Anything outside the proven subset raises instead of being ignored: a
    dropped shift silently encoded the unshifted word, which turned the self
    backend's scaled GEP adds (``add x11, x9, x10, lsl #3``) into unscaled
    ones on every dynamically indexed array.
    """
    if len(ops) <= index:
        return 0, 0
    if len(ops) > index + 1:
        raise EncodeError(f"too many operands: {line!r}")
    text = ops[index].strip().lower()
    head, sep, amount = text.partition("#")
    head = head.strip()
    if not sep or head not in allowed or head not in _REGISTER_SHIFT_KINDS:
        raise EncodeError(f"shift {ops[index]!r} not in the proven subset")
    return int(amount, 0), _REGISTER_SHIFT_KINDS[head]


def _enc_addsub_reg(
    op_sub: int,
    rd,
    rn,
    rm,
    is64: bool,
    set_flags=0,
    shift: int = 0,
    shift_kind: int = 0,
) -> int:
    # shift_kind: 0 lsl, 1 lsr, 2 asr (ror is reserved for add/sub). The shift
    # type packs into bits 23-22 and imm6 into bits 15-10 of the shifted-
    # register form; callers that pass no shift keep the unshifted encoding.
    limit = 63 if is64 else 31
    if not 0 <= shift <= limit:
        raise EncodeError(f"add/sub register shift {shift} out of range")
    if not 0 <= shift_kind <= 2:
        raise EncodeError(f"add/sub register shift kind {shift_kind} invalid")
    return (
        _sf(is64) | (op_sub << 30) | (set_flags << 29) | 0x0B000000
        | (shift_kind << 22) | (shift << 10)
        | (rm << 16) | (rn << 5) | rd
    )


def _enc_addsub_ext(op_sub: int, rd, rn, rm, is64: bool, set_flags=0) -> int:
    """ADD/SUB (extended register) — the only register form that means SP.

    In the shifted-register form above, register number 31 decodes as XZR,
    so `sub sp, sp, x15` assembled that way becomes `sub xzr, xzr, x15`: a
    silent no-op that leaves the frame unallocated. Only the extended form
    reads 31 as SP. option=UXTX (64-bit) / UXTW (32-bit), imm3=0.
    """
    option = 3 if is64 else 2
    return (
        _sf(is64) | (op_sub << 30) | (set_flags << 29) | 0x0B200000
        | (rm << 16) | (option << 13) | (rn << 5) | rd
    )


def _is_sp_token(tok: str) -> bool:
    return tok.strip().lower().rstrip(",") in ("sp", "wsp")


def _enc_addsub_imm(op_sub: int, rd, rn, imm: int, is64: bool, set_flags=0) -> int:
    if not 0 <= imm <= 0xFFF:
        raise EncodeError(f"add/sub immediate {imm} out of unsigned 12-bit range")
    return (
        _sf(is64) | (op_sub << 30) | (set_flags << 29) | 0x11000000
        | (imm << 10) | (rn << 5) | rd
    )


def _enc_logical_reg(
    opc: int, rd, rn, rm, is64: bool, shift: int = 0, shift_kind: int = 0
) -> int:
    # opc: 0 and, 1 orr, 2 eor, 3 ands
    # shift_kind: 0 lsl, 1 lsr, 2 asr, 3 ror.  The shift type packs into bits
    # 23-22 and the amount into imm6 at bits 15-10 of the shifted-register
    # form.  Callers that pass no shift keep the unshifted encoding.
    limit = 63 if is64 else 31
    if not 0 <= shift <= limit:
        raise EncodeError(f"logical register shift {shift} out of range")
    if not 0 <= shift_kind <= 3:
        raise EncodeError(f"logical register shift kind {shift_kind} invalid")
    return (
        _sf(is64)
        | (opc << 29)
        | 0x0A000000
        | (shift_kind << 22)
        | (shift << 10)
        | (rm << 16)
        | (rn << 5)
        | rd
    )


_MOVEWIDE_OPC = {"movn": 0, "movz": 2, "movk": 3}


def _enc_movewide(opc: int, rd, imm16: int, shift: int, is64: bool) -> int:
    # opc: 0 movn, 2 movz, 3 movk
    if not 0 <= imm16 <= 0xFFFF:
        raise EncodeError(f"move-wide immediate {imm16} out of 16-bit range")
    if shift % 16 != 0 or shift // 16 > (3 if is64 else 1):
        raise EncodeError(f"move-wide shift {shift} invalid")
    return (
        _sf(is64) | (opc << 29) | 0x12800000
        | ((shift // 16) << 21) | (imm16 << 5) | rd
    )


def _enc_mov_immediate(rd, value, is64, line):
    """``mov Rd, #imm``: the MOVZ or MOVN form an assembler selects.

    Like as(1), MOVZ wins over MOVN.  The 16-bit chunks of a signed value
    stay within i64, which matters because pcc1 compiles this module.
    """
    count = 4 if is64 else 2
    chunks = [(value >> (16 * index)) & 0xFFFF for index in range(count)]
    for fill, opc in ((0, 2), (0xFFFF, 0)):
        others = [index for index in range(count) if chunks[index] != fill]
        if len(others) <= 1:
            index = others[0] if others else 0
            imm16 = chunks[index] if opc == 2 else ~chunks[index] & 0xFFFF
            return _enc_movewide(opc, rd, imm16, 16 * index, is64)
    raise EncodeError(f"mov immediate needs more than one move-wide: {line!r}")


def _enc_ldst_unscaled(size: int, opc: int, rt, rn, imm9: int) -> int:
    if not -256 <= imm9 <= 255:
        raise EncodeError(f"unscaled offset {imm9} out of 9-bit signed range")
    return (
        (size << 30) | 0x38000000 | (opc << 22)
        | ((imm9 & 0x1FF) << 12) | (rn << 5) | rt
    )


_EMITTED_REG_X = 0
_EMITTED_REG_W = 1
_EMITTED_REG_D = 2
_EMITTED_REG_S = 3
_EMITTED_REG_Q = 4


def _emitted_register_code(token: str) -> int:
    """Return number|kind<<6 for exact emitter register spellings."""

    if token == "sp" or token == "xzr":
        return 31 | (_EMITTED_REG_X << 6)
    if token == "wsp" or token == "wzr":
        return 31 | (_EMITTED_REG_W << 6)
    if token == "fp":
        return 29 | (_EMITTED_REG_X << 6)
    if token == "lr":
        return 30 | (_EMITTED_REG_X << 6)
    if len(token) < 2 or token[0] not in "xwdsq":
        return -1
    digits = token[1:]
    if not digits.isdigit():
        return -1
    number = int(digits)
    if number < 0 or number > 30:
        return -1
    first = token[0]
    if first == "x":
        kind = _EMITTED_REG_X
    elif first == "w":
        kind = _EMITTED_REG_W
    elif first == "d":
        kind = _EMITTED_REG_D
    elif first == "s":
        kind = _EMITTED_REG_S
    else:
        kind = _EMITTED_REG_Q
    return number | (kind << 6)


def _enc_ldst_unsigned(size: int, opc: int, rt, rn, imm: int) -> int:
    scale = size
    if imm % (1 << scale) != 0:
        raise EncodeError(f"offset {imm} not aligned for the access size")
    imm12 = imm >> scale
    if not 0 <= imm12 <= 0xFFF:
        raise EncodeError(f"offset {imm} out of unsigned-offset range")
    return (
        (size << 30) | 0x39000000 | (opc << 22)
        | (imm12 << 10) | (rn << 5) | rt
    )


def _enc_ldst_register(size: int, opc: int, rt: int, rn: int, rm: int, shifted: bool) -> int:
    """LDR/STR (register) with option LSL/UXTX: ``[Xn, Xm{, lsl #size}]``."""
    return (
        (size << 30) | 0x38200800 | (opc << 22) | (rm << 16)
        | (0b011 << 13) | ((1 if shifted else 0) << 12) | (rn << 5) | rt
    )


_REGISTER_OFFSET_MNEMONICS = ("ldr", "str", "ldrb", "strb", "ldrh", "strh")


def encode_emitted_load_store_register_parts(
    mnemonic: str,
    register: str,
    base: str,
    index: str,
    shift: int,
) -> int:
    """Encode ``ldr/str{b,h} Rt, [Xbase, Xindex{, lsl #shift}]``.

    Only integer data registers and an X index are proven. ``shift`` is 0 or
    log2 of the access size, the two amounts the form encodes; a byte access
    has no shifted form here.
    """

    if mnemonic not in _REGISTER_OFFSET_MNEMONICS:
        raise EncodeError("unsupported register-offset mnemonic " + mnemonic)
    register_code = _emitted_register_code(register)
    base_code = _emitted_register_code(base)
    index_code = _emitted_register_code(index)
    if register_code < 0 or register_code >> 6 not in (_EMITTED_REG_X, _EMITTED_REG_W) or register in ("sp", "wsp"):
        raise EncodeError("bad register-offset data register " + register)
    if base_code < 0 or base_code >> 6 != _EMITTED_REG_X or base == "xzr":
        raise EncodeError("bad register-offset base " + base)
    if index_code < 0 or index_code >> 6 != _EMITTED_REG_X or index == "sp":
        raise EncodeError("bad register-offset index " + index)
    if mnemonic.endswith("b") or mnemonic.endswith("h"):
        if register_code >> 6 != _EMITTED_REG_W:
            raise EncodeError("narrow register-offset access requires a w register")
        size = 0 if mnemonic.endswith("b") else 1
    else:
        size = 3 if register_code >> 6 == _EMITTED_REG_X else 2
    if shift != 0 and (size == 0 or shift != size):
        raise EncodeError("register-offset shift must be 0 or the access size")
    return _enc_ldst_register(
        size, 1 if mnemonic.startswith("ld") else 0,
        register_code & 63, base_code & 63, index_code & 63, shift != 0,
    )


def _register_offset_operand(tok: str) -> tuple[str, str, int] | None:
    """``[Xn, Xm{, lsl #s}]`` -> (base, index, s); None for an immediate form."""
    t = tok.strip()
    if not t.startswith("["):
        return None
    inner = t[1:-2] if t.endswith("]!") else t[1:-1]
    parts = [p.strip() for p in inner.split(",")]
    if len(parts) < 2 or parts[1].startswith("#") or "@" in parts[1]:
        return None
    if t.endswith("]!") or not t.endswith("]"):
        raise EncodeError(f"register-offset address cannot write back: {tok!r}")
    shift = 0
    if len(parts) == 3:
        words = parts[2].split()
        if len(words) != 2 or words[0].lower() != "lsl":
            raise EncodeError(f"unsupported register-offset extend {tok!r}")
        shift = _imm(words[1])
    elif len(parts) != 2:
        raise EncodeError(f"unsupported memory operand {tok!r}")
    return parts[0].lower(), parts[1].lower(), shift


def encode_emitted_load_store_parts(
    mnemonic: str,
    register: str,
    base: str,
    immediate: int,
) -> int:
    """Encode one emitter-owned scalar memory instruction from typed parts."""

    unscaled = mnemonic in (
        "ldur",
        "stur",
        "ldurb",
        "sturb",
        "ldurh",
        "sturh",
    )
    scaled = mnemonic in (
        "ldr",
        "str",
        "ldrb",
        "strb",
        "ldrh",
        "strh",
    )
    signed_word = mnemonic in ("ldrsw", "ldursw")
    if not unscaled and not scaled and not signed_word:
        raise EncodeError("unsupported emitted load/store mnemonic " + mnemonic)
    register_code = _emitted_register_code(register)
    base_code = _emitted_register_code(base)
    if register_code < 0:
        raise EncodeError("bad emitted load/store register " + register)
    if base_code < 0 or base_code >> 6 != _EMITTED_REG_X:
        raise EncodeError("bad emitted load/store base " + base)
    if signed_word:
        # A 32-bit load sign-extended into an X register: size 2, opc 2.
        if register_code >> 6 != _EMITTED_REG_X:
            raise EncodeError(mnemonic + " requires an x register")
        if mnemonic == "ldursw":
            return _enc_ldst_unscaled(2, 2, register_code & 63, base_code & 63, immediate)
        return _enc_ldst_unsigned(2, 2, register_code & 63, base_code & 63, immediate)

    register_kind = register_code >> 6
    if register_kind == _EMITTED_REG_Q:
        if mnemonic not in ("ldr", "str", "ldur", "stur"):
            raise EncodeError("q register requires a full-width load/store")
        load = mnemonic.startswith("ld")
        if unscaled:
            return _enc_ldst_unscaled(0, 3 if load else 2, register_code & 63, base_code & 63, immediate) | (1 << 26)
        if immediate < 0 or immediate % 16 or immediate // 16 > 4095:
            raise EncodeError("q load/store offset must be a nonnegative 16-byte multiple below 65536")
        return (0x3DC00000 if load else 0x3D800000) | ((immediate // 16) << 10) | ((base_code & 63) << 5) | (register_code & 63)
    byte_access = mnemonic.endswith("b")
    half_access = mnemonic.endswith("h")
    if byte_access or half_access:
        if register_kind != _EMITTED_REG_W:
            raise EncodeError("narrow emitted load/store requires a w register")
        size = 0 if byte_access else 1
        vector = 0
    elif register_kind == _EMITTED_REG_X:
        size = 3
        vector = 0
    elif register_kind == _EMITTED_REG_W:
        size = 2
        vector = 0
    elif register_kind == _EMITTED_REG_D:
        size = 3
        vector = 1 << 26
    elif register_kind == _EMITTED_REG_S:
        size = 2
        vector = 1 << 26
    else:
        raise EncodeError("unsupported emitted load/store register class")

    is_load = mnemonic.startswith("ld")
    if unscaled:
        return _enc_ldst_unscaled(
            size,
            1 if is_load else 0,
            register_code & 63,
            base_code & 63,
            immediate,
        ) | vector
    return _enc_ldst_unsigned(
        size,
        1 if is_load else 0,
        register_code & 63,
        base_code & 63,
        immediate,
    ) | vector


def _enc_ldstp(load: int, mode: str, rt, rt2, rn, imm: int, is64: bool) -> int:
    scale = 3 if is64 else 2
    if imm % (1 << scale) != 0:
        raise EncodeError(f"pair offset {imm} not aligned")
    imm7 = imm >> scale
    if not -64 <= imm7 <= 63:
        raise EncodeError(f"pair offset {imm} out of 7-bit range")
    base = {"pre": 0x29800000, "post": 0x28C00000, "signed": 0x29000000}[mode]
    if mode == "signed" and load:
        base |= 1 << 22
    elif load:
        base |= 1 << 22
    word = base | ((imm7 & 0x7F) << 15) | (rt2 << 10) | (rn << 5) | rt
    if is64:
        word |= 0x80000000
    return word


def _encode_one(line, at, labels, resolve_branch, relocations, undefined,
                same_atom) -> int:
    parts = line.split(None, 1)
    mn = parts[0].lower()
    rest = parts[1] if len(parts) > 1 else ""
    ops = _split_operands(rest)

    if mn == "ret":
        return 0xD65F03C0
    if mn in ("add", "mov", "rev32") or mn.startswith("sha256"):
        vector_word = _parse_sha256_vector(mn, ops)
        if vector_word >= 0:
            return vector_word
    if mn == "nop":
        if ops:
            raise EncodeError(f"nop takes no operands: {line!r}")
        return encode_emitted_nop_parts()
    if mn == "paciasp":
        return 0xD503233F
    if mn == "autiasp":
        return 0xD50323BF
    if mn == "bti" and ops == ["c"]:
        return 0xD503245F

    if mn in ("add", "sub", "adds", "subs"):
        op_sub = 1 if mn.startswith("sub") else 0
        set_flags = 1 if mn in ("adds", "subs") else 0
        rd, d64 = _reg(ops[0])
        rn, n64 = _reg(ops[1])
        third = ops[2]
        if "@PAGEOFF" in third:
            if set_flags:
                raise EncodeError(f"{mn} with @PAGEOFF not proven")
            symbol = third.split("@")[0]
            undefined_or_local(symbol, labels, undefined)
            relocations.append(Relocation(
                at, symbol, spec.ARM64_RELOC_PAGEOFF12, pcrel=False))
            return _enc_addsub_imm(op_sub, rd, rn, 0, d64)
        if third.startswith("#"):
            return _enc_addsub_imm(op_sub, rd, rn, _imm(third), d64, set_flags)
        rm, _ = _reg(third)
        if _is_sp_token(ops[0]) or _is_sp_token(ops[1]):
            if len(ops) > 3:
                raise EncodeError(f"{mn} with SP does not take a shift: {line!r}")
            return _enc_addsub_ext(op_sub, rd, rn, rm, d64, set_flags)
        shift, shift_kind = _shifted_register_operand(
            ops, 3, line, allowed=("lsl", "lsr", "asr")
        )
        return _enc_addsub_reg(
            op_sub, rd, rn, rm, d64, set_flags, shift, shift_kind
        )

    if mn == "cmp":
        rn, n64 = _reg(ops[0])
        if ops[1].startswith("#"):
            return _enc_addsub_imm(1, 31, rn, _imm(ops[1]), n64, set_flags=1)
        rm, _ = _reg(ops[1])
        if _is_sp_token(ops[0]):
            return _enc_addsub_ext(1, 31, rn, rm, n64, set_flags=1)
        return _enc_addsub_reg(1, 31, rn, rm, n64, set_flags=1)

    if mn in ("and", "orr", "eor"):
        opc = {"and": 0, "orr": 1, "eor": 2}[mn]
        rd, d64 = _reg(ops[0])
        rn, _ = _reg(ops[1])
        if ops[2].startswith("#"):
            n_bit, immr, imms = _logical_imm(_imm_exact(ops[2]), d64)
            return (
                _sf(d64) | 0x12000000 | (opc << 29) | (n_bit << 22)
                | (immr << 16) | (imms << 10) | (rn << 5) | rd
            )
        rm, _ = _reg(ops[2])
        shift, shift_kind = _shifted_register_operand(
            ops, 3, line, allowed=("lsl", "lsr", "asr", "ror")
        )
        return _enc_logical_reg(opc, rd, rn, rm, d64, shift, shift_kind)

    if mn == "mov":
        rd_tok = ops[0].strip().lower()
        rd, d64 = _reg(ops[0])
        rm_tok = ops[1].strip().lower()
        if rm_tok.startswith("#"):
            return _enc_mov_immediate(rd, _imm(ops[1]), d64, line)
        rm, m64 = _reg(ops[1])
        if d64 != m64:
            raise EncodeError(f"mov register widths differ: {line!r}")
        if rd_tok in ("sp", "wsp") or rm_tok in ("sp", "wsp"):
            # involves sp: alias of add #0
            return _enc_addsub_imm(0, rd, rm, 0, d64)
        return _enc_logical_reg(1, rd, 31, rm, d64)

    if mn in ("movz", "movk", "movn"):
        opc = _MOVEWIDE_OPC[mn]
        rd, d64 = _reg(ops[0])
        imm16 = _imm(ops[1])
        shift = 0
        if len(ops) > 2:
            lsl = ops[2].split()
            if lsl[0].lower() != "lsl":
                raise EncodeError(f"bad move-wide shift {ops[2]!r}")
            shift = _imm(lsl[1])
        return _enc_movewide(opc, rd, imm16, shift, d64)

    if mn in ("asrv", "lslv", "lsrv"):
        op2 = {"lslv": 0b1000, "lsrv": 0b1001, "asrv": 0b1010}[mn]
        rd, d64 = _reg(ops[0])
        rn, _ = _reg(ops[1])
        rm, _ = _reg(ops[2])
        return (
            _sf(d64) | 0x1AC00000 | (rm << 16) | (op2 << 10) | (rn << 5) | rd
        )

    if mn == "adr":
        rd, d64 = _reg(ops[0])
        if not d64 or _is_sp_token(ops[0]):
            raise EncodeError(f"adr requires an x register: {line!r}")
        delta = labels[ops[1]] - at if ops[1] in labels else None
        if delta is None or not -(1 << 20) <= delta < 1 << 20:
            raise EncodeError(f"adr needs a label of this section within 1 MiB: {line!r}")
        return 0x10000000 | ((delta & 3) << 29) | (((delta >> 2) & 0x7FFFF) << 5) | rd

    if mn == "adrp":
        rd, _ = _reg(ops[0])
        target = ops[1]
        if "@GOTPAGE" in target:
            symbol = target.split("@")[0]
            reloc_type = spec.ARM64_RELOC_GOT_LOAD_PAGE21
        elif "@PAGE" in target:
            symbol = target.split("@")[0]
            reloc_type = spec.ARM64_RELOC_PAGE21
        else:
            raise EncodeError(f"adrp needs @PAGE/@GOTPAGE: {line!r}")
        undefined_or_local(symbol, labels, undefined)
        relocations.append(Relocation(at, symbol, reloc_type, pcrel=True))
        return 0x90000000 | rd

    if mn in ("ldr", "str", "ldur", "stur") and ops[0].strip().startswith("q"):
        base, imm, mode = _mem(ops[1])
        if mode:
            raise EncodeError("q load/store writeback is unsupported")
        return encode_emitted_load_store_parts(mn, ops[0].strip(), "sp" if base == 31 else "x" + str(base), imm)

    if (
        mn in ("ldur", "stur")
        and _reg_kind(ops[0]) in ("d", "s")
    ):
        rt, kind = _freg(ops[0])
        base, imm, mode = _mem(ops[1])
        if mode:
            raise EncodeError(f"{mn} with writeback not in the proven subset")
        size = 3 if kind == "d" else 2
        load = 1 if mn == "ldur" else 0
        # SIMD/FP unscaled load/store is the integer encoding with V=1.
        return _enc_ldst_unscaled(size, load, rt, base, imm) | (1 << 26)

    if mn in ("ldrsw", "ldursw"):
        rt, t64 = _reg(ops[0])
        if not t64:
            raise EncodeError(f"{mn} requires an x register: {line!r}")
        base, imm, mode = _mem(ops[1])
        if mode:
            raise EncodeError(f"{mn} with writeback not in the proven subset")
        if mn == "ldursw":
            return _enc_ldst_unscaled(2, 2, rt, base, imm)
        return _enc_ldst_unsigned(2, 2, rt, base, imm)

    if mn in ("ldur", "stur", "ldurb", "sturb", "ldurh", "sturh"):
        rt, t64 = _reg(ops[0])
        base, imm, mode = _mem(ops[1])
        if mode:
            raise EncodeError(f"{mn} with writeback not in the proven subset")
        if mn.endswith("b"):
            size, opc = 0, (1 if mn == "ldurb" else 0)
        elif mn.endswith("h"):
            if t64:
                raise EncodeError("halfword memory instructions require a w register")
            size, opc = 1, (1 if mn == "ldurh" else 0)
        else:
            size, opc = (3 if t64 else 2), (1 if mn == "ldur" else 0)
        return _enc_ldst_unscaled(size, opc, rt, base, imm)

    if mn in (
        "ldar", "ldaxr", "ldxr", "stlr", "ldarb", "ldarh", "ldaxrb", "ldaxrh",
        "ldxrb", "ldxrh", "stlrb", "stlrh", "ldapr", "ldaprb", "ldaprh",
    ):
        rt, t64 = _reg(ops[0])
        base, imm, mode = _mem(ops[1])
        if imm or mode:
            raise EncodeError(f"{mn} takes a bare [Xn] address: {line!r}")
        if mn.endswith("b") or mn.endswith("h"):
            # Byte/halfword variants use size bits 00/01 and a W data register.
            if t64:
                raise EncodeError(f"{mn} takes a W register: {line!r}")
            base_op = {
                "ldarb": 0x08DFFC00, "ldarh": 0x48DFFC00,
                "ldaxrb": 0x085FFC00, "ldaxrh": 0x485FFC00,
                "ldxrb": 0x085F7C00, "ldxrh": 0x485F7C00,
                "stlrb": 0x089FFC00, "stlrh": 0x489FFC00,
                # FEAT_LRCPC load-acquire (RCpc), Arm ARM C6.2.123/124.
                "ldaprb": 0x38BFC000, "ldaprh": 0x78BFC000,
            }[mn]
            return base_op | (base << 5) | rt
        sf_bit = 0x40000000 if t64 else 0
        if mn == "ldar":
            return 0x88DFFC00 | sf_bit | (base << 5) | rt
        if mn == "ldapr":
            # FEAT_LRCPC load-acquire (RCpc), Arm ARM C6.2.122.
            return 0xB8BFC000 | sf_bit | (base << 5) | rt
        if mn == "ldaxr":
            return 0x885FFC00 | sf_bit | (base << 5) | rt
        if mn == "ldxr":
            # o0 (bit 15) clear: the load-exclusive without acquire.
            return 0x885F7C00 | sf_bit | (base << 5) | rt
        return 0x889FFC00 | sf_bit | (base << 5) | rt

    if mn in ("stlxr", "stlxrb", "stlxrh", "stxr", "stxrb", "stxrh"):
        rs, s64 = _reg(ops[0])
        if s64:
            raise EncodeError(f"{mn} status register must be a W register: {line!r}")
        rt, t64 = _reg(ops[1])
        base, imm, mode = _mem(ops[2])
        if imm or mode:
            raise EncodeError(f"{mn} takes a bare [Xn] address: {line!r}")
        # o0 (bit 15) selects the release store-exclusive.
        release_bit = 0x8000 if mn.startswith("stlxr") else 0
        if mn.endswith("b") or mn.endswith("h"):
            if t64:
                raise EncodeError(f"{mn} takes a W data register: {line!r}")
            base_op = 0x08007C00 if mn.endswith("b") else 0x48007C00
            return base_op | release_bit | (rs << 16) | (base << 5) | rt
        sf_bit = 0x40000000 if t64 else 0
        return 0x88007C00 | release_bit | sf_bit | (rs << 16) | (base << 5) | rt

    if mn == "clrex":
        if ops:
            raise EncodeError(f"clrex operands not proven: {line!r}")
        return 0xD5033F5F

    if lse_atomic_kind(mn):
        return _encode_lse_atomic(mn, ops, line)

    if mn == "prfm":
        if len(ops) != 2 or not ops[0].startswith("#"):
            raise EncodeError(f"prfm expects a numeric hint and [Xn]: {line!r}")
        base, imm, mode = _mem(ops[1])
        if imm or mode or (base == 31 and ops[1].strip() != "[sp]"):
            raise EncodeError(f"prfm requires a bare base address: {line!r}")
        return encode_prefetch_base(_imm(ops[0]), base)

    if mn == "dmb":
        if len(ops) != 1 or ops[0].strip().lower() != "ish":
            raise EncodeError(f"dmb domain not in the proven subset: {line!r}")
        return 0xD5033BBF

    if mn in ("ldr", "str") and _reg_kind(ops[0]) in ("d", "s"):
        rt, kind = _freg(ops[0])
        base, imm, mode = _mem(ops[1])
        if mode:
            raise EncodeError(f"{mn} with writeback not in the proven subset")
        size = 3 if kind == "d" else 2
        load = 1 if mn == "ldr" else 0
        # SIMD/FP unsigned-offset load/store is the integer encoding with V=1.
        return _enc_ldst_unsigned(size, load, rt, base, imm) | (1 << 26)

    if mn in ("ldr", "str", "ldrb", "strb", "ldrh", "strh"):
        rt, t64 = _reg(ops[0])
        memop = ops[1]
        if "@GOTPAGEOFF" in memop:
            inner = memop.strip()[1:-1]
            base_tok, sym_tok = [p.strip() for p in inner.split(",")]
            base, _ = _reg(base_tok)
            symbol = sym_tok.split("@")[0]
            undefined_or_local(symbol, labels, undefined)
            relocations.append(Relocation(
                at, symbol, spec.ARM64_RELOC_GOT_LOAD_PAGEOFF12, pcrel=False))
            if mn != "ldr" or not t64:
                raise EncodeError("@GOTPAGEOFF only proven for 64-bit ldr")
            return _enc_ldst_unsigned(3, 1, rt, base, 0)
        if "@PAGEOFF" in memop:
            # LDR/STR (unsigned offset) whose imm12 the linker fills with the
            # symbol's page offset scaled by the access size.
            inner = memop.strip()[1:-1]
            base_tok, sym_tok = [p.strip() for p in inner.split(",")]
            base_name = base_tok.lower()
            symbol = sym_tok.split("@")[0]
            if not sym_tok.endswith("@PAGEOFF") or "+" in symbol or "-" in symbol:
                raise EncodeError(f"unsupported @PAGEOFF operand {memop!r}")
            word = encode_emitted_load_store_parts(mn, ops[0].strip().lower(), base_name, 0)
            undefined_or_local(symbol, labels, undefined)
            relocations.append(Relocation(
                at, symbol, spec.ARM64_RELOC_PAGEOFF12, pcrel=False))
            return word
        register_form = _register_offset_operand(memop)
        if register_form is not None:
            return encode_emitted_load_store_register_parts(
                mn, ops[0].strip().lower(), register_form[0], register_form[1], register_form[2],
            )
        base, imm, mode = _mem(memop)
        if mode:
            raise EncodeError(f"{mn} with writeback not in the proven subset")
        if mn.endswith("b"):
            size, opc = 0, (1 if mn == "ldrb" else 0)
        elif mn.endswith("h"):
            if t64:
                raise EncodeError("halfword memory instructions require a w register")
            size, opc = 1, (1 if mn == "ldrh" else 0)
        else:
            size, opc = (3 if t64 else 2), (1 if mn == "ldr" else 0)
        return _enc_ldst_unsigned(size, opc, rt, base, imm)

    if mn in ("ldp", "stp"):
        load = 1 if mn == "ldp" else 0
        if len(ops) == 3 and ops[0][:1].lower() == "q":
            # Full vector registers, as an exception entry must save them.
            base, imm, mode = _mem(ops[2])
            if mode or imm % 16 or not -1024 <= imm <= 1008:
                raise EncodeError(f"{mn} vector offset not in the proven subset: {line!r}")
            return (
                0xAD000000 | (load << 22) | (((imm // 16) & 0x7F) << 15)
                | (_vector_register(ops[1]) << 10) | (base << 5) | _vector_register(ops[0])
            )
        rt, t64 = _reg(ops[0])
        rt2, _ = _reg(ops[1])
        memop = ops[2]
        post_imm = None
        if len(ops) > 3:  # post-index: [sp], #16
            post_imm = _imm(ops[3])
        base, imm, mode = _mem(memop)
        if post_imm is not None:
            if mode:
                raise EncodeError("both pre and post index")
            return _enc_ldstp(load, "post", rt, rt2, base, post_imm, t64)
        if mode == "pre":
            return _enc_ldstp(load, "pre", rt, rt2, base, imm, t64)
        return _enc_ldstp(load, "signed", rt, rt2, base, imm, t64)

    if mn == "b" or mn == "bl":
        target = ops[0]
        base_word = 0x14000000 if mn == "b" else 0x94000000
        # A transfer to another atom needs a relocation even when defined in
        # this input; the linker can reorder symbol subsections. Local labels
        # and self-recursion remain relative within their current atom.
        if (target.startswith("L") and target in labels) or same_atom(target, at):
            return base_word | resolve_branch(target, 26, at)
        if mn == "b" and target.startswith("L"):
            return base_word | resolve_branch(target, 26, at)
        if target not in labels:
            undefined.add(target)
        relocations.append(Relocation(
            at, target, spec.ARM64_RELOC_BRANCH26, pcrel=True))
        return base_word

    if mn.startswith("b.") and len(mn) == 4:
        return 0x54000000 | (resolve_branch(ops[0], 19, at) << 5) | _cond(mn[2:])

    if mn in ("cbz", "cbnz"):
        rt, t64 = _reg(ops[0])
        if ops[0].strip().lower().rstrip(",") in ("sp", "wsp"):
            raise EncodeError("bad emitted zero-branch register")
        base = 0x35000000 if mn == "cbnz" else 0x34000000
        word = base | (resolve_branch(ops[1], 19, at) << 5) | rt
        if t64:
            word |= 0x80000000
        return word

    if mn in ("tbz", "tbnz"):
        rt, t64 = _reg(ops[0])
        if _is_sp_token(ops[0]):
            raise EncodeError("bad emitted test-branch register")
        bit = _imm(ops[1])
        if not 0 <= bit < (64 if t64 else 32):
            raise EncodeError(f"test-branch bit out of range: {line!r}")
        return ((0x37000000 if mn == "tbnz" else 0x36000000)
                | ((bit >> 5) << 31) | ((bit & 31) << 19)
                | (resolve_branch(ops[2], 14, at) << 5) | rt)

    if mn == "csel":
        rd, d64 = _reg(ops[0])
        rn, _ = _reg(ops[1])
        rm, _ = _reg(ops[2])
        return (
            _sf(d64) | 0x1A800000 | (rm << 16)
            | (_cond(ops[3]) << 12) | (rn << 5) | rd
        )

    if mn == "cset":
        # alias of csinc rd, zr, zr, invert(cond)
        rd, d64 = _reg(ops[0])
        inv = _cond(ops[1]) ^ 1
        return (
            _sf(d64) | 0x1A800400 | (31 << 16) | (inv << 12) | (31 << 5) | rd
        )

    if mn in ("mul", "sdiv", "udiv", "smulh", "umulh"):
        rd, d64 = _reg(ops[0])
        rn, _ = _reg(ops[1])
        rm, _ = _reg(ops[2])
        if mn == "mul":  # alias of madd rd, rn, rm, zr
            return _sf(d64) | 0x1B007C00 | (rm << 16) | (rn << 5) | rd
        if mn in ("smulh", "umulh"):
            if not d64:
                raise EncodeError(f"{mn} is 64-bit only")
            u = 1 << 23 if mn == "umulh" else 0
            return 0x9B407C00 | u | (rm << 16) | (rn << 5) | rd
        return _sf(d64) | 0x1AC00800 | (rm << 16) | ((mn == "sdiv") << 10) | (rn << 5) | rd

    if mn in ("smull", "umull"):
        rd, d64 = _reg(ops[0])
        rn, _ = _reg(ops[1])
        rm, _ = _reg(ops[2])
        if not d64:
            raise EncodeError(f"{mn} destination must be 64-bit")
        u = 1 << 23 if mn == "umull" else 0
        return 0x9B207C00 | u | (rm << 16) | (rn << 5) | rd

    if mn in ("madd", "msub"):
        if len(ops) != 4:
            raise EncodeError(f"{mn} expects four same-width GPR operands")
        for operand in ops:
            if operand.strip().lower() == "sp":
                raise EncodeError(f"{mn} does not accept sp")
        rd, d64 = _reg(ops[0])
        rn, n64 = _reg(ops[1])
        rm, m64 = _reg(ops[2])
        ra, a64 = _reg(ops[3])
        if not (d64 == n64 == m64 == a64):
            raise EncodeError(f"{mn} expects four same-width GPR operands")
        if mn == "madd" and not d64:
            raise EncodeError("madd is proven only for the AArch64 i64 slice")
        subtract = 1 << 15 if mn == "msub" else 0
        return (
            _sf(d64)
            | 0x1B000000
            | subtract
            | (rm << 16)
            | (ra << 10)
            | (rn << 5)
            | rd
        )

    if mn == "neg":  # alias of sub rd, zr, rm
        rd, d64 = _reg(ops[0])
        rm, _ = _reg(ops[1])
        return _enc_addsub_reg(1, rd, 31, rm, d64)

    if mn == "mvn":  # alias of orn rd, zr, rm (shifted register, no shift)
        if len(ops) != 2:
            raise EncodeError(f"mvn takes two registers: {line!r}")
        rd, d64 = _reg(ops[0])
        rm, m64 = _reg(ops[1])
        if d64 != m64:
            raise EncodeError(f"mvn register widths differ: {line!r}")
        return (0xAA2003E0 if d64 else 0x2A2003E0) | (rm << 16) | rd

    if mn in ("asr", "lsr", "lsl") and ops[2].startswith("#"):
        rd, d64 = _reg(ops[0])
        rn, _ = _reg(ops[1])
        sh = _imm(ops[2])
        width = 64 if d64 else 32
        if not 0 <= sh < width:
            raise EncodeError(f"{mn} shift {sh} out of range")
        n_bit = (1 << 22) if d64 else 0
        if mn == "asr":   # sbfm rd, rn, #sh, #width-1
            return _sf(d64) | 0x13000000 | n_bit | (sh << 16) | ((width - 1) << 10) | (rn << 5) | rd
        if mn == "lsr":   # ubfm rd, rn, #sh, #width-1
            return _sf(d64) | 0x53000000 | n_bit | (sh << 16) | ((width - 1) << 10) | (rn << 5) | rd
        # lsl: ubfm rd, rn, #(width-sh)%width, #(width-1-sh)
        immr = (width - sh) % width
        imms = width - 1 - sh
        return _sf(d64) | 0x53000000 | n_bit | (immr << 16) | (imms << 10) | (rn << 5) | rd

    if mn == "tst":  # alias of ands zr, rn, rm / ands zr, rn, #imm
        rn, n64 = _reg(ops[0])
        if ops[1].strip().startswith("#"):
            n_bit, immr, imms = _logical_imm(_imm_exact(ops[1]), n64)
            return (
                _sf(n64) | 0x72000000 | (n_bit << 22)
                | (immr << 16) | (imms << 10) | (rn << 5) | 31
            )
        rm, _ = _reg(ops[1])
        return _enc_logical_reg(3, 31, rn, rm, n64)

    if mn in ("sxtb", "sxth", "sxtw"):
        rd, d64 = _reg(ops[0])
        rn, _ = _reg(ops[1])
        imms = {"sxtb": 7, "sxth": 15, "sxtw": 31}[mn]
        n_bit = (1 << 22) if d64 else 0
        return _sf(d64) | 0x13000000 | n_bit | (imms << 10) | (rn << 5) | rd

    if mn in ("clz", "rbit", "rev", "rev16"):
        rd, d64 = _reg(ops[0])
        rn, _ = _reg(ops[1])
        op2 = {"rbit": 0, "rev16": 1, "rev": 3 if d64 else 2, "clz": 4}[mn]
        return _sf(d64) | 0x5AC00000 | (op2 << 10) | (rn << 5) | rd

    if mn == "cneg":  # alias of csneg rd, rn, rn, invert(cond)
        rd, d64 = _reg(ops[0])
        rn, _ = _reg(ops[1])
        inv = _cond(ops[2]) ^ 1
        return _sf(d64) | 0x5A800400 | (rn << 16) | (inv << 12) | (rn << 5) | rd

    if mn == "csinv":
        rd, d64 = _reg(ops[0])
        rn, _ = _reg(ops[1])
        rm, _ = _reg(ops[2])
        return _sf(d64) | 0x5A800000 | (rm << 16) | (_cond(ops[3]) << 12) | (rn << 5) | rd

    if mn in ("mrs", "msr"):
        if len(ops) != 2:
            raise EncodeError(mn + " needs a register and a system register")
        if mn == "msr" and ops[1].startswith("#"):
            word = fixed_system_word(mn, ops)
            if word is None:
                raise EncodeError(f"msr immediate not in the proven subset: {line!r}")
            return word
        register = ops[0] if mn == "mrs" else ops[1]
        system = ops[1] if mn == "mrs" else ops[0]
        rn, n64 = _reg(register)
        word = None
        if n64 and register.lower() != "sp":
            word = system_register_word(system.lower(), rn, mn == "mrs")
        if word is None:
            raise EncodeError("unsupported 64-bit system-register transfer")
        return word

    if mn == "tlbi":
        word = fixed_system_word(mn, ops)
        if word is not None:
            return word
        # The only maintenance operation with an address operand.
        if len(ops) != 2 or ops[0].lower() != "vaae1is":
            raise EncodeError(f"tlbi operation not in the proven subset: {line!r}")
        rt, t64 = _reg(ops[1])
        if not t64 or ops[1].lower() == "sp":
            raise EncodeError("tlbi needs a 64-bit register")
        return 0xD5088360 | rt

    if mn in ("br", "blr"):
        rn, n64 = _reg(ops[0])
        if not n64:
            raise EncodeError(f"{mn} needs a 64-bit register")
        return (0xD63F0000 if mn == "blr" else 0xD61F0000) | (rn << 5)

    if mn in ("svc", "hvc", "smc"):
        imm = _imm(ops[0])
        if not 0 <= imm <= 0xFFFF:
            raise EncodeError(mn + " immediate out of range")
        return 0xD4000000 | (imm << 5) | {"svc": 1, "hvc": 2, "smc": 3}[mn]

    if mn == "brk":
        imm = _imm(ops[0])
        if not 0 <= imm <= 0xFFFF:
            raise EncodeError(f"brk immediate {imm} out of range")
        return 0xD4200000 | (imm << 5)

    # --- floating point (double, with fcvt/scvtf/fcvtzs domain crossings) ---

    # Scalar FP was encoded for double precision only, a deliberate scope
    # boundary that the pcc-C runtime build walked straight into (py_json.c's
    # float paths). Single precision is the same encoding with ftype 01 -> 00,
    # i.e. base 0x1E600000 -> 0x1E200000 and nothing else moved; verified
    # against the system assembler for fmul/fdiv/fadd/fsub, fneg/fabs/fsqrt,
    # frintn/p/m/z, fcmp and fcsel with Rd=9 Rn=10 Rm=11.
    if mn in _SCALAR_FP_BINARY:
        if len(ops) != 3:
            raise EncodeError(f"{mn} requires three FP registers")
        rd, kd = _freg(ops[0])
        rn, kn = _freg(ops[1])
        rm, km = _freg(ops[2])
        if kd not in ("d", "s") or kn != kd or km != kd:
            raise EncodeError(f"{mn} requires matching single/double precision operands")
        base = 0x1E600000 if kd == "d" else 0x1E200000
        return base | _SCALAR_FP_BINARY[mn] | (rm << 16) | (rn << 5) | rd

    if mn in (
        "fneg", "fabs", "fsqrt",
        "frintn", "frintp", "frintm", "frintz",
    ):
        rd, kd = _freg(ops[0])
        rn, _ = _freg(ops[1])
        if kd not in ("d", "s"):
            raise EncodeError(f"{mn} only proven for single/double precision")
        # FP data-processing (1 source): opc packs opcode<<15 with the fixed
        # 10000 field at bits 14-10 (0x4000).  The frint* opcodes are 001000
        # (N, nearest-even), 001001 (P, +inf), 001010 (M, -inf) and 001011
        # (Z, toward zero) -- the four the aarch64 call lowering emits for
        # round/ceil/floor/trunc.
        opc = {
            "fabs": 0x0C000,
            "fneg": 0x14000,
            "fsqrt": 0x1C000,
            "frintn": 0x44000,
            "frintp": 0x4C000,
            "frintm": 0x54000,
            "frintz": 0x5C000,
        }[mn]
        return (0x1E600000 if kd == "d" else 0x1E200000) | opc | (rn << 5) | rd

    if mn == "fmov":
        if ops[1].strip().startswith("#"):
            rd, kd = _freg(ops[0])
            imm8 = _fp_imm8(ops[1])
            base = 0x1E601000 if kd == "d" else 0x1E201000
            return base | (imm8 << 13) | rd
        kd = _reg_kind(ops[0])
        ks = _reg_kind(ops[1])
        if kd == "d" and ks == "d":
            rd, _ = _freg(ops[0]); rn, _ = _freg(ops[1])
            return 0x1E604000 | (rn << 5) | rd
        # The single-precision mirrors of the three shapes below. Only the
        # double forms were encoded, so `fmov s9, s10` -- which the pcc-C
        # runtime build emits for py_capi_shim_oracle.c -- aborted with
        # "shape not proven". Bases verified against the system assembler:
        # fmov s9,s10 = 1e204149, fmov s9,w10 = 1e270149,
        # fmov w9,s10 = 1e260149, with (Rn<<5)|Rd = 0x149.
        if kd == "s" and ks == "s":
            rd, _ = _freg(ops[0]); rn, _ = _freg(ops[1])
            return 0x1E204000 | (rn << 5) | rd
        if kd == "s" and ks == "w":
            rd, _ = _freg(ops[0]); rn, _ = _reg(ops[1])
            return 0x1E270000 | (rn << 5) | rd
        if kd == "w" and ks == "s":
            rd, _ = _reg(ops[0]); rn, _ = _freg(ops[1])
            return 0x1E260000 | (rn << 5) | rd
        if kd == "d" and ks == "x":
            rd, _ = _freg(ops[0]); rn, _ = _reg(ops[1])
            return 0x9E670000 | (rn << 5) | rd
        if kd == "x" and ks == "d":
            rd, _ = _reg(ops[0]); rn, _ = _freg(ops[1])
            return 0x9E660000 | (rn << 5) | rd
        raise EncodeError(f"fmov shape {line!r} not proven")

    if mn == "fcvt":
        rd, kd = _scalar_freg(ops[0])
        rn, ks = _scalar_freg(ops[1])
        if "h" in (kd, ks) and kd != ks:  # Arm ARM, "FCVT": ftype 11 is half precision, opc the same of the result.
            code = {"s": 0, "d": 1, "h": 3}
            return 0x1E224000 | code[ks] << 22 | code[kd] << 15 | (rn << 5) | rd
        if kd == "d" and ks == "s":
            return 0x1E22C000 | (rn << 5) | rd
        if kd == "s" and ks == "d":
            return 0x1E624000 | (rn << 5) | rd
        raise EncodeError(f"fcvt shape {line!r} not proven")

    # Single-precision bases verified against the system assembler with
    # Rd=9 Rn=10 (low bits 0x149): scvtf s9,w10 = 1e220149,
    # scvtf s9,x10 = 9e220149, fcvtzs w9,s10 = 1e380149,
    # fcvtzs x9,s10 = 9e380149; the unsigned forms add 0x10000, and the
    # double bases below are the ones the assembler confirms unchanged.
    if mn in ("scvtf", "ucvtf"):
        rd, kd = _freg(ops[0])
        rn, n64 = _reg(ops[1])
        if kd not in ("d", "s"):
            raise EncodeError(f"{mn} only proven for single/double destinations")
        u = 0x10000 if mn == "ucvtf" else 0
        if kd == "d":
            base = 0x9E620000 if n64 else 0x1E620000
        else:
            base = 0x9E220000 if n64 else 0x1E220000
        return base | u | (rn << 5) | rd

    if mn in ("fcvtzs", "fcvtzu"):
        rd, d64 = _reg(ops[0])
        rn, ks = _freg(ops[1])
        if ks not in ("d", "s"):
            raise EncodeError(f"{mn} only proven from single/double sources")
        u = 0x10000 if mn == "fcvtzu" else 0
        if ks == "d":
            base = 0x9E780000 if d64 else 0x1E780000
        else:
            base = 0x9E380000 if d64 else 0x1E380000
        return base | u | (rn << 5) | rd

    if mn == "uxtw":  # zero-extend w -> x
        rd, d64 = _reg(ops[0])
        rn, _ = _reg(ops[1])
        if not d64:
            raise EncodeError("uxtw destination must be 64-bit")
        # ubfm xd, xn, #0, #31
        return 0xD3407C00 | (rn << 5) | rd

    if mn == "cnt":  # popcount lane: cnt vN.8b, vM.8b
        rd = _vreg8b(ops[0])
        rn = _vreg8b(ops[1])
        return 0x0E205800 | (rn << 5) | rd

    if mn == "addv":  # addv bN, vM.8b
        bd = ops[0].strip().rstrip(",").lower()
        if not (bd.startswith("b") and bd[1:].isdigit()):
            raise EncodeError(f"addv destination {ops[0]!r} not proven")
        rd = int(bd[1:])
        rn = _vreg8b(ops[1])
        return 0x0E31B800 | (rn << 5) | rd

    if mn == "umov":  # umov wN, vM.b[0]
        rd, d64 = _reg(ops[0])
        if d64:
            raise EncodeError("umov only proven for w destinations")
        src = ops[1].strip().lower()
        if not src.endswith(".b[0]"):
            raise EncodeError(f"umov source {ops[1]!r} not proven")
        rn = _vreg8b(src.split(".")[0] + ".8b")
        return 0x0E013C00 | (rn << 5) | rd

    if mn == "movi":  # movi vN.16b, #0
        name = ops[0].strip().lower()
        if len(ops) != 2 or not name.endswith(".16b") or ops[1].strip() != "#0":
            raise EncodeError("movi only proven for sixteen zero bytes")
        # Q=1, op=0, cmode=1110, imm8=0.
        return 0x4F00E400 | _vreg8b(name.split(".")[0] + ".8b")

    if mn == "fcmp":
        rn, kn = _freg(ops[0])
        if kn not in ("d", "s"):
            raise EncodeError("fcmp only proven for single/double precision")
        base = 0x1E602000 if kn == "d" else 0x1E202000
        if ops[1].startswith("#"):
            if float(ops[1][1:]) != 0.0:
                raise EncodeError("fcmp immediate must be #0.0")
            return base | 0x8 | (rn << 5)
        rm, _ = _freg(ops[1])
        return base | (rm << 16) | (rn << 5)

    if mn == "fcsel":
        rd, kd = _freg(ops[0])
        rn, _ = _freg(ops[1])
        rm, _ = _freg(ops[2])
        if kd not in ("d", "s"):
            raise EncodeError("fcsel only proven for single/double precision")
        base = 0x1E600C00 if kd == "d" else 0x1E200C00
        return base | (rm << 16) | (_cond(ops[3]) << 12) | (rn << 5) | rd

    if mn in ("eret", "wfi", "yield", "isb", "dsb"):
        word = fixed_system_word(mn, ops)
        if word is None:
            raise EncodeError(f"{mn} operands not in the proven subset: {line!r}")
        return word

    raise EncodeError(f"mnemonic {mn!r} not in the proven subset: {line!r}")


def undefined_or_local(symbol: str, labels: dict, undefined: set) -> None:
    if symbol not in labels:
        undefined.add(symbol)
