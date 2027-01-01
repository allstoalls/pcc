from __future__ import annotations

"""Floating point in typed x64 MIR.

A floating number is held as the bits of its width, in a general register or
in its home, as an integer of that width is: loads, stores, copies along
edges, a choice between two and a change of the sign need nothing else. Where
one is computed it goes through ``xmm1`` and ``xmm2``. No number stays in a
vector register from one instruction of the IR to the next.
"""

from .self_backend_ir import TypeDesc
from .self_backend_float_bits import float32_to_bits, float64_to_bits
from .wide_float import encode_float_bits

#: What the flags of ``ucomisd left, right`` answer: whether the two sides are
#: exchanged first, and the condition; the two that take the parity flag as
#: well are the last ones. pcc/proof/float_compare.py proves each.
COMPARISONS = {
    "ogt": (False, "a"), "oge": (False, "ae"), "olt": (True, "a"), "ole": (True, "ae"),
    "ugt": (True, "b"), "uge": (True, "be"), "ult": (False, "b"), "ule": (False, "be"),
    "one": (False, "ne"), "ueq": (False, "e"), "ord": (False, "np"), "uno": (False, "p"),
}
_WITH_PARITY = {"oeq": ("e", "np", "and"), "une": ("ne", "p", "or")}
_ARITHMETIC = {"fadd": "add", "fsub": "sub", "fmul": "mul", "fdiv": "div"}


def constant_bits(value: str, width: int) -> int:
    """The bits of a floating constant as a signed number of that width."""
    if value in ("null", "poison", "undef", "zeroinitializer"):
        return 0
    if width == 4:
        # An LLVM hexadecimal float is spelled as the double of its value.
        bits = encode_float_bits(value, 32) if value.startswith("0x") else float32_to_bits(float(value))
    else:
        bits = int(value, 16) if value.startswith("0x") else float64_to_bits(float(value))
    return bits - (1 << 8 * width) if bits >> (8 * width - 1) else bits


def _kind(width: int) -> str:
    return "sd" if width == 8 else "ss"


def _move(width: int) -> str:
    return "movq" if width == 8 else "movd"


def take(lowerer, location, register: str) -> list[str]:
    """Move a number from its place to a vector register."""
    from .self_backend_x86_mir_emit import _memory, _register, _text
    if _memory(location):
        return [f"  mov{_kind(location.width)} {register}, {_text(location)}"]
    if location.kind == "imm" and int(location.payload) == 0:
        return [f"  xorps {register}, {register}"]
    lines = []
    if location.kind != "reg":
        temporary = _register(10, location.width)
        lines = lowerer.copy(temporary, location)
        location = temporary
    lines.append(f"  {_move(location.width)} {register}, {_text(location)}")
    return lines


def put(location, register: str) -> list[str]:
    """Move a number from a vector register to its place."""
    from .self_backend_x86_mir_emit import _text
    if location.kind == "reg":
        return [f"  {_move(location.width)} {_text(location)}, {register}"]
    return [f"  mov{_kind(location.width)} {_text(location)}, {register}"]


def _operand(lowerer, location, lines: list[str]) -> str:
    """The second operand of a computation, read where it is in memory."""
    from .self_backend_x86_mir_emit import _memory, _text
    if _memory(location):
        return _text(location)
    lines.extend(take(lowerer, location, "xmm2"))
    return "xmm2"


def arithmetic(lowerer, data) -> list[str]:
    from .self_backend_x86_mir_emit import MIRUnsupported
    op, name, ty, left, right = data
    dest = lowerer.destination(name, ty)
    if dest is None:
        return []
    if op not in _ARITHMETIC:
        raise MIRUnsupported("floating operation " + op)
    lines = take(lowerer, lowerer.location(left, ty), "xmm1")
    operand = _operand(lowerer, lowerer.location(right, ty), lines)
    lines.append(f"  {_ARITHMETIC[op]}{_kind(dest.width)} xmm1, {operand}")
    return lines + put(dest, "xmm1")


def negation(lowerer, data) -> list[str]:
    """The sign is one bit of a number."""
    from .self_backend_x86_mir_emit import Location, _register, _text
    name, ty, value = data
    dest = lowerer.destination(name, ty)
    if dest is None:
        return []
    target = lowerer.target(dest)
    sign = _register(11, dest.width)
    lines = lowerer.copy(target, lowerer.location(value, ty))
    lines.extend(lowerer.copy(sign, Location("imm", -(1 << (8 * dest.width - 1)), dest.width)))
    lines.append(f"  xor {_text(target)}, {_text(sign)}")
    return lines + lowerer.copy(dest, target)


def intrinsic(lowerer, name, ty: TypeDesc, callee: str, args) -> list[str]:
    """One of ``VECTOR_CALLS``."""
    from .self_backend_x86_mir_emit import _register, _text
    dest = lowerer.destination(name, ty) if name is not None else None
    if dest is None:
        return []
    source = lowerer.location(args[0][1], ty)
    width = 8 * dest.width
    if callee.startswith("llvm.sqrt."):
        lines: list[str] = []
        operand = _operand(lowerer, source, lines)
        lines.append(f"  sqrt{_kind(dest.width)} xmm1, {operand}")
        return lines + put(dest, "xmm1")
    size = _text(_register(11, dest.width))
    lines = lowerer.copy(_register(11, dest.width), source) + [f"  shl {size}, 1", f"  shr {size}, 1"]
    if callee.startswith("llvm.copysign."):
        sign = _text(_register(10, dest.width))
        lines.extend(lowerer.copy(_register(10, dest.width), lowerer.location(args[1][1], ty)))
        lines.extend((f"  shr {sign}, {width - 1}", f"  shl {sign}, {width - 1}", f"  or {size}, {sign}"))
    return lines + lowerer.copy(dest, _register(11, dest.width))


def comparison(lowerer, data, fused: bool = False) -> list[str]:
    from .self_backend_x86_mir_emit import MIRUnsupported, _register, _text
    op, name, ty, left, right = data
    dest = lowerer.destination(name, TypeDesc("int", 1))
    if dest is None:
        return []
    width = ty.width // 8
    exchanged, condition = COMPARISONS.get(op, (False, ""))
    if exchanged:
        left, right = right, left
    if not condition and op not in _WITH_PARITY:
        raise MIRUnsupported("floating comparison " + op)
    lines = take(lowerer, lowerer.location(left, ty), "xmm1")
    operand = _operand(lowerer, lowerer.location(right, ty), lines)
    lines.append(f"  ucomi{_kind(width)} xmm1, {operand}")
    if fused:
        return lines
    result = lowerer.target(dest)
    if condition:
        lines.append(f"  set{condition} {_text(result)}")
    else:
        condition, parity, joined = _WITH_PARITY[op]
        other = _register(11, 1)
        lines.extend((f"  set{condition} {_text(result)}", f"  set{parity} {_text(other)}",
                      f"  {joined} {_text(result)}, {_text(other)}"))
    return lines + lowerer.copy(dest, result)


def conversion(lowerer, data) -> list[str] | None:
    """A cast to or from a floating number that changes its bits, or None."""
    from .self_backend_x86_mir_emit import _memory, _register, _text
    op, name, source_type, value, target_type = data
    if op not in ("sitofp", "uitofp", "fptosi", "fptoui", "fpext", "fptrunc"):
        return None
    dest = lowerer.destination(name, target_type)
    if dest is None:
        return []
    source = lowerer.location(value, source_type)
    lines: list[str] = []
    if op in ("fpext", "fptrunc"):
        operand = _operand(lowerer, source, lines)
        lines.append(f"  cvt{_kind(source.width)}2{_kind(dest.width)} xmm1, {operand}")
        return lines + put(dest, "xmm1")
    if op in ("fptosi", "fptoui"):
        if op == "fptoui" and dest.width == 8 or target_type.width == 1:
            return None
        # Every number that an unsigned word of 32 bits holds is one of 64.
        wide = _register(10, 8 if op == "fptoui" or dest.width == 8 else 4)
        operand = _operand(lowerer, source, lines)
        lines.append(f"  cvtt{_kind(source.width)}2si {_text(wide)}, {operand}")
        return lines + lowerer.copy(dest, _register(10, dest.width))
    if source_type.width == 1 or op == "uitofp" and source.width == 8:
        return None
    if op == "uitofp":
        lines.extend(lowerer.copy(_register(10, source.width), source))
        if source.width < 4:
            lines.append(f"  movzx r10d, {_text(_register(10, source.width))}")
        operand = "r10"
    elif source.width < 4:
        lines.extend(lowerer.copy(_register(10, source.width), source))
        lines.append(f"  movsx r10d, {_text(_register(10, source.width))}")
        operand = "r10d"
    elif source.kind == "reg" or _memory(source):
        operand = _text(source)
    else:
        lines.extend(lowerer.copy(_register(10, source.width), source))
        operand = _text(_register(10, source.width))
    # The conversion keeps the upper half of the register, so it would wait
    # for whatever wrote that last.
    lines.append("  xorps xmm1, xmm1")
    lines.append(f"  cvtsi2{_kind(dest.width)} xmm1, {operand}")
    return lines + put(dest, "xmm1")
