from __future__ import annotations

from . import BackendUnavailable
from .self_backend_aarch64_darwin_abi import (
    abi_value_reg_names,
    aggregate_fits_reg_abi,
    reg_name,
    reg_name_indexed,
)
from .self_backend_aarch64_darwin_mem import (
    emitted_scalar_register_line,
    emitted_scalar_immediate_line,
    emitted_addsub_register_line,
    emitted_cset_line,
    emitted_move_register_line,
)
from .self_backend_ir import TypeDesc
from .self_backend_kernel import (
    _scalar_window_is_complete,
    TYPE_KIND_FP,
    TYPE_KIND_INT,
    TYPE_KIND_PTR,
    IndexedFunctionKernel,
)
from .self_backend_value_arena import CompilerInt4


def emit_binop(op: str, value_type: TypeDesc) -> list[str]:
    if not value_type.is_int:
        raise BackendUnavailable(
            f"self backend only supports integer binops, got {value_type.describe()}"
        )
    r9 = reg_name(value_type, 9)
    r10 = reg_name(value_type, 10)
    r11 = reg_name(value_type, 11)
    if op == "add" or op == "sub":
        return [emitted_addsub_register_line(op, r11, r9, r10)]
    mapping = {
        "mul": "mul",
        "umulh": "umulh",
        "sdiv": "sdiv",
        "udiv": "udiv",
        "and": "and",
        "or": "orr",
        "xor": "eor",
        "shl": "lslv",
        "lshr": "lsrv",
        "ashr": "asrv",
    }
    if op == "srem":
        return [
            emitted_scalar_register_line('sdiv', r11, r9, r10),
            emitted_scalar_register_line('msub', r11, r11, r10, r9),
        ]
    if op == "urem":
        return [
            emitted_scalar_register_line('udiv', r11, r9, r10),
            emitted_scalar_register_line('msub', r11, r11, r10, r9),
        ]
    if op not in mapping:
        raise BackendUnavailable(f"self backend does not support binop {op!r}")
    return [emitted_scalar_register_line(mapping[op], r11, r9, r10)]


def emit_binop_indexed(
    kernel: IndexedFunctionKernel, op: str, type_id: int,
    lhs_register: int = 9, rhs_register: int = 10, result_register: int = 11,
) -> list[str]:
    header_is_scalar = False
    if type(kernel) is IndexedFunctionKernel:
        header_scalar_id = type_id
        header_is_scalar = _scalar_window_is_complete(
            kernel.type_scalars, header_scalar_id, 12, 0
        )
        if header_is_scalar:
            header_scalar = kernel.type_scalars.get_unchecked(
                header_scalar_id * 12 + 0
            )
        else:
            header: CompilerInt4 = kernel.type_header(header_scalar_id)
    else:
        header: CompilerInt4 = kernel.type_header(type_id)
    if (header_scalar if header_is_scalar else header.first) != TYPE_KIND_INT:
        raise BackendUnavailable(
            f"self backend only supports integer binops, got type_id={type_id}"
        )
    r9 = reg_name_indexed(kernel, type_id, lhs_register)
    r10 = reg_name_indexed(kernel, type_id, rhs_register)
    r11 = reg_name_indexed(kernel, type_id, result_register)
    if op == "add" or op == "sub":
        return [emitted_addsub_register_line(op, r11, r9, r10)]
    mapping = {
        "mul": "mul",
        "umulh": "umulh",
        "sdiv": "sdiv",
        "udiv": "udiv",
        "and": "and",
        "or": "orr",
        "xor": "eor",
        "shl": "lslv",
        "lshr": "lsrv",
        "ashr": "asrv",
    }
    # The quotient cannot overwrite either input before MSUB consumes it.
    quotient = reg_name_indexed(kernel, type_id, 11)
    if op == "srem":
        return [
            emitted_scalar_register_line('sdiv', quotient, r9, r10),
            emitted_scalar_register_line('msub', r11, quotient, r10, r9),
        ]
    if op == "urem":
        return [
            emitted_scalar_register_line('udiv', quotient, r9, r10),
            emitted_scalar_register_line('msub', r11, quotient, r10, r9),
        ]
    if op not in mapping:
        raise BackendUnavailable(f"self backend does not support binop {op!r}")
    return [emitted_scalar_register_line(mapping[op], r11, r9, r10)]


def emit_aggregate_bitwise_binop(
    op: str,
    value_type: TypeDesc,
    *,
    lhs_start: int,
    rhs_start: int,
    dest_start: int,
) -> list[str]:
    if not (value_type.is_array or value_type.is_struct):
        raise BackendUnavailable(
            f"self backend aggregate bitwise binop expected aggregate type, got {value_type.describe()}"
        )
    if not aggregate_fits_reg_abi(value_type):
        raise BackendUnavailable(
            "self backend aggregate bitwise binop currently requires register-fit aggregates, got "
            f"{value_type.describe()}"
        )
    mnemonic = {"and": "and", "or": "orr", "xor": "eor"}.get(op)
    if mnemonic is None:
        raise BackendUnavailable(
            f"self backend aggregate binop currently only supports and/or/xor, got {op!r}"
        )
    lines: list[str] = []
    for lhs_reg, rhs_reg, dest_reg in zip(
        abi_value_reg_names(value_type, lhs_start),
        abi_value_reg_names(value_type, rhs_start),
        abi_value_reg_names(value_type, dest_start),
    ):
        lines.append(emitted_scalar_register_line(mnemonic, dest_reg, lhs_reg, rhs_reg))
    return lines


def emit_fbinop(op: str, value_type: TypeDesc) -> list[str]:
    if not value_type.is_fp:
        raise BackendUnavailable(
            f"self backend only supports floating binops on fp values, got {value_type.describe()}"
        )
    r9 = reg_name(value_type, 9)
    r10 = reg_name(value_type, 10)
    r11 = reg_name(value_type, 11)
    mapping = {
        "fadd": "fadd",
        "fsub": "fsub",
        "fmul": "fmul",
        "fdiv": "fdiv",
    }
    if op not in mapping:
        raise BackendUnavailable(f"self backend does not support floating binop {op!r}")
    return [emitted_scalar_register_line(mapping[op], r11, r9, r10)]


def emit_cast(op: str, src_type: TypeDesc, dst_type: TypeDesc) -> list[str]:
    src9 = reg_name(src_type, 9)
    dst10 = reg_name(dst_type, 10)

    if op == "bitcast":
        if src_type.bits != dst_type.bits:
            raise BackendUnavailable(
                f"self backend bitcast requires same-size scalars, got {src_type.describe()} -> {dst_type.describe()}"
            )
        if src_type.is_fp and dst_type.is_int:
            return [emitted_scalar_register_line('fmov', dst10, src9)]
        if src_type.is_int and dst_type.is_fp:
            return [emitted_scalar_register_line('fmov', dst10, src9)]
        return [emitted_move_register_line(dst10, src9)]

    if op == "fpext":
        if not src_type.is_fp or not dst_type.is_fp:
            raise BackendUnavailable(
                f"self backend fpext mismatch: {src_type.describe()} -> {dst_type.describe()}"
            )
        return [emitted_scalar_register_line('fcvt', dst10, src9)]

    if op == "fptrunc":
        if not src_type.is_fp or not dst_type.is_fp:
            raise BackendUnavailable(
                f"self backend fptrunc mismatch: {src_type.describe()} -> {dst_type.describe()}"
            )
        return [emitted_scalar_register_line('fcvt', dst10, src9)]

    if op == "ptrtoint":
        if not src_type.is_ptr or not dst_type.is_int:
            raise BackendUnavailable(
                f"self backend ptrtoint mismatch: {src_type.describe()} -> {dst_type.describe()}"
            )
        if dst_type.width > 32:
            return [emitted_move_register_line(dst10, "x9")]
        return [emitted_move_register_line(dst10, "w9")]

    if op == "inttoptr":
        if not src_type.is_int or not dst_type.is_ptr:
            raise BackendUnavailable(
                f"self backend inttoptr mismatch: {src_type.describe()} -> {dst_type.describe()}"
            )
        if src_type.width > 32:
            return [emitted_move_register_line("x10", "x9")]
        return [emitted_move_register_line("w10", "w9")]

    if op == "trunc":
        if not src_type.is_int or not dst_type.is_int:
            raise BackendUnavailable(
                f"self backend trunc mismatch: {src_type.describe()} -> {dst_type.describe()}"
            )
        if src_type.width <= dst_type.width:
            raise BackendUnavailable(
                f"self backend trunc expects narrowing cast, got {src_type.describe()} -> {dst_type.describe()}"
            )
        if dst_type.width == 1:
            return [emitted_scalar_immediate_line("and", dst10, "w9", 1)]
        if dst_type.width <= 32:
            return [emitted_move_register_line(dst10, "w9")]
        return [emitted_move_register_line(dst10, "x9")]

    if op == "zext":
        if not src_type.is_int or not dst_type.is_int:
            raise BackendUnavailable(
                f"self backend zext mismatch: {src_type.describe()} -> {dst_type.describe()}"
            )
        if src_type.width == 1:
            return [emitted_scalar_immediate_line("and", "w10", "w9", 1)]
        if src_type.width not in (8, 16, 32, 64):
            return _zero_extend_odd_width("x10" if src_type.width > 32 else "w10",
                                          "x9" if src_type.width > 32 else "w9",
                                          src_type.width)
        if src_type.width <= 32 and dst_type.width > 32:
            return [emitted_move_register_line("w10", "w9")]
        return [emitted_move_register_line(dst10, src9)]

    if op == "sext":
        if not src_type.is_int or not dst_type.is_int:
            raise BackendUnavailable(
                f"self backend sext mismatch: {src_type.describe()} -> {dst_type.describe()}"
            )
        if src_type.width == 8:
            return [emitted_scalar_register_line("sxtb", "x10" if dst_type.width > 32 else "w10", "w9")]
        if src_type.width == 16:
            return [emitted_scalar_register_line("sxth", "x10" if dst_type.width > 32 else "w10", "w9")]
        if src_type.width == 32 and dst_type.width > 32:
            return [emitted_scalar_register_line("sxtw", "x10", "w9")]
        if src_type.width == 1:
            return (
                [
                    emitted_scalar_immediate_line("and", "w10", "w9", 1),
                    emitted_scalar_register_line("neg", "w10", "w10"),
                ]
                if dst_type.width <= 32
                else [
                    emitted_scalar_immediate_line("and", "w10", "w9", 1),
                    emitted_scalar_register_line("neg", "x10", "x10"),
                ]
            )
        if src_type.width not in (8, 16, 32, 64):
            wide = dst_type.width > 32
            return _sign_extend_odd_width("x10" if wide else "w10", "x9" if wide else "w9",
                                          src_type.width, 64 if wide else 32)
        return [emitted_move_register_line(dst10, src9)]

    if op == "sitofp":
        if not src_type.is_int or not dst_type.is_fp:
            raise BackendUnavailable(
                f"self backend sitofp mismatch: {src_type.describe()} -> {dst_type.describe()}"
            )
        return _signed_integer_to_fp(dst10, 9, src_type.width)

    if op == "uitofp":
        if not src_type.is_int or not dst_type.is_fp:
            raise BackendUnavailable(
                f"self backend uitofp mismatch: {src_type.describe()} -> {dst_type.describe()}"
            )
        if src_type.width > 32:
            return [emitted_scalar_register_line('ucvtf', dst10, 'x9')]
        return [emitted_scalar_register_line('ucvtf', dst10, 'w9')]

    if op == "fptosi":
        if not src_type.is_fp or not dst_type.is_int:
            raise BackendUnavailable(
                f"self backend fptosi mismatch: {src_type.describe()} -> {dst_type.describe()}"
            )
        return [emitted_scalar_register_line('fcvtzs', dst10, src9)]

    if op == "fptoui":
        if not src_type.is_fp or not dst_type.is_int:
            raise BackendUnavailable(
                f"self backend fptoui mismatch: {src_type.describe()} -> {dst_type.describe()}"
            )
        return [emitted_scalar_register_line('fcvtzu', dst10, src9)]

    raise BackendUnavailable(f"self backend does not support cast op {op!r}")


def _cast_move(destination: str, source: str) -> list[str]:
    # A coalesced no-op cast shares its source's register; nothing to move.
    if destination == source:
        return []
    return [emitted_move_register_line(destination, source)]


def emit_cast_indexed(
    kernel: IndexedFunctionKernel,
    op: str,
    src_type_id: int,
    dst_type_id: int,
    src_index: int = 9,
    dst_index: int = 10,
    zero_extended_source: bool = False,
) -> list[str]:
    """``zero_extended_source``: the source register's upper bits are already
    zero (a 32-bit-or-narrower load wrote it), so a zext to 64 bits is the
    register itself."""
    src: CompilerInt4 = kernel.type_header(src_type_id)
    dst: CompilerInt4 = kernel.type_header(dst_type_id)
    src9 = reg_name_indexed(kernel, src_type_id, src_index)
    dst10 = reg_name_indexed(kernel, dst_type_id, dst_index)
    src_x = "x" + str(src_index)
    src_w = "w" + str(src_index)
    dst_x = "x" + str(dst_index)
    dst_w = "w" + str(dst_index)
    src_layout: CompilerInt4 = kernel.type_layout(src_type_id)
    dst_layout: CompilerInt4 = kernel.type_layout(dst_type_id)
    src_bits = src_layout.third
    dst_bits = dst_layout.third

    if op == "bitcast":
        if src_bits != dst_bits:
            raise BackendUnavailable(
                f"self backend bitcast requires same-size scalar type IDs: {src_type_id} -> {dst_type_id}"
            )
        if (
            (src.first == TYPE_KIND_FP and dst.first == TYPE_KIND_INT)
            or (src.first == TYPE_KIND_INT and dst.first == TYPE_KIND_FP)
        ):
            return [emitted_scalar_register_line('fmov', dst10, src9)]
        return _cast_move(dst10, src9)
    if op == "fpext" or op == "fptrunc":
        if src.first != TYPE_KIND_FP or dst.first != TYPE_KIND_FP:
            raise BackendUnavailable(f"self backend {op} type mismatch")
        return [emitted_scalar_register_line('fcvt', dst10, src9)]
    if op == "ptrtoint":
        if src.first != TYPE_KIND_PTR or dst.first != TYPE_KIND_INT:
            raise BackendUnavailable("self backend ptrtoint type mismatch")
        return _cast_move(dst10, src_x if dst.second > 32 else src_w)
    if op == "inttoptr":
        if src.first != TYPE_KIND_INT or dst.first != TYPE_KIND_PTR:
            raise BackendUnavailable("self backend inttoptr type mismatch")
        return _cast_move(
            dst_x if src.second > 32 else dst_w,
            src_x if src.second > 32 else src_w,
        )
    if op == "trunc":
        if src.first != TYPE_KIND_INT or dst.first != TYPE_KIND_INT:
            raise BackendUnavailable("self backend trunc type mismatch")
        if src.second <= dst.second:
            raise BackendUnavailable("self backend trunc expects a narrowing cast")
        if dst.second == 1:
            return [emitted_scalar_immediate_line("and", dst_w, src_w, 1)]
        return [
            emitted_move_register_line(
                dst10,
                src_w if dst.second <= 32 else src_x,
            )
        ]
    if op == "zext":
        if src.first != TYPE_KIND_INT or dst.first != TYPE_KIND_INT:
            raise BackendUnavailable("self backend zext type mismatch")
        if src.second == 1:
            return [emitted_scalar_immediate_line("and", dst_w, src_w, 1)]
        if src.second not in (8, 16, 32, 64):
            return _zero_extend_odd_width(dst_x if src.second > 32 else dst_w,
                                          src_x if src.second > 32 else src_w,
                                          src.second)
        if src.second <= 32 and dst.second > 32:
            if zero_extended_source:
                return _cast_move(dst_x, src_x)
            return [emitted_move_register_line(dst_w, src_w)]
        return _cast_move(dst10, src9)
    if op == "sext":
        if src.first != TYPE_KIND_INT or dst.first != TYPE_KIND_INT:
            raise BackendUnavailable("self backend sext type mismatch")
        if src.second == 8:
            return [
                emitted_scalar_register_line("sxtb", dst_x if dst.second > 32 else dst_w, src_w)
            ]
        if src.second == 16:
            return [
                emitted_scalar_register_line("sxth", dst_x if dst.second > 32 else dst_w, src_w)
            ]
        if src.second == 32 and dst.second > 32:
            return [emitted_scalar_register_line("sxtw", dst_x, src_w)]
        if src.second == 1:
            return (
                [emitted_scalar_immediate_line("and", dst_w, src_w, 1), emitted_scalar_register_line("neg", dst_w, dst_w)]
                if dst.second <= 32
                else [emitted_scalar_immediate_line("and", dst_w, src_w, 1), emitted_scalar_register_line("neg", dst_x, dst_x)]
            )
        if src.second not in (8, 16, 32, 64):
            wide = dst.second > 32
            return _sign_extend_odd_width(dst_x if wide else dst_w, src_x if wide else src_w,
                                          src.second, 64 if wide else 32)
        return _cast_move(dst10, src9)
    if op == "sitofp" or op == "uitofp":
        if src.first != TYPE_KIND_INT or dst.first != TYPE_KIND_FP:
            raise BackendUnavailable(f"self backend {op} type mismatch")
        if op == "sitofp":
            return _signed_integer_to_fp(dst10, src_index, src.second)
        return [emitted_scalar_register_line("ucvtf", dst10, src_x if src.second > 32 else src_w)]
    if op == "fptosi" or op == "fptoui":
        if src.first != TYPE_KIND_FP or dst.first != TYPE_KIND_INT:
            raise BackendUnavailable(f"self backend {op} type mismatch")
        mnemonic = "fcvtzs" if op == "fptosi" else "fcvtzu"
        return [emitted_scalar_register_line(mnemonic, dst10, src9)]
    raise BackendUnavailable(f"self backend does not support cast op {op!r}")


def _signed_integer_to_fp(dst: str, src_index: int, width: int) -> list[str]:
    """``scvtf`` of an integer whose register holds its zero-extended bits.

    The instruction reads a whole W or X register, so a narrower source is
    sign-extended first, in the scratch register: an allocated source keeps
    its value.
    """
    bank = "x" if width > 32 else "w"
    src = bank + str(src_index)
    if width in (32, 64):
        return [emitted_scalar_register_line("scvtf", dst, src)]
    scratch = bank + "9"
    if width in (8, 16):
        extended = [emitted_scalar_register_line("sxtb" if width == 8 else "sxth", scratch, src)]
    else:
        extended = _sign_extend_odd_width(scratch, src, width, 64 if width > 32 else 32)
    return extended + [emitted_scalar_register_line("scvtf", dst, scratch)]


def _zero_extend_odd_width(dst: str, src: str, width: int) -> list[str]:
    """Keep exactly the low ``width`` bits of an arbitrary-width integer.

    Values such as bit-field reads (i3, i28, i40) may carry bits above their
    width after a truncation; extension must not expose those bits. A W
    destination also clears the upper half of its X register.
    """
    return [emitted_scalar_immediate_line('and', dst, src, (1 << width) - 1)]


def _sign_extend_odd_width(dst: str, src: str, width: int, reg_bits: int) -> list[str]:
    """Sign-extend from bit ``width - 1`` with the shift pair used elsewhere."""
    shift = reg_bits - width
    return [emitted_scalar_immediate_line('lsl', dst, src, shift), emitted_scalar_immediate_line('asr', dst, dst, shift)]


def sign_extend_int_reg(value_type: TypeDesc, reg: str) -> list[str]:
    if not value_type.is_int:
        raise BackendUnavailable(
            f"self backend sign-extension helper expects int type, got {value_type.describe()}"
        )
    width = value_type.width
    if width >= 32:
        return []
    if width == 1:
        return [
            emitted_scalar_immediate_line('and', reg, reg, 1),
            emitted_scalar_register_line('neg', reg, reg),
        ]
    if width == 8:
        return [emitted_scalar_register_line('sxtb', reg, reg)]
    if width == 16:
        return [emitted_scalar_register_line('sxth', reg, reg)]
    shift = 32 - width
    return [
        emitted_scalar_immediate_line('lsl', reg, reg, shift),
        emitted_scalar_immediate_line('asr', reg, reg, shift),
    ]


def sign_extend_int_reg_indexed(
    kernel: IndexedFunctionKernel,
    type_id: int,
    reg: str,
) -> list[str]:
    header: CompilerInt4 = kernel.type_header(type_id)
    if header.first != TYPE_KIND_INT:
        raise BackendUnavailable(
            f"self backend sign-extension helper expects int type_id, got {type_id}"
        )
    width = header.second
    if width >= 32:
        return []
    if width == 1:
        return [emitted_scalar_immediate_line('and', reg, reg, 1), emitted_scalar_register_line('neg', reg, reg)]
    if width == 8:
        return [emitted_scalar_register_line('sxtb', reg, reg)]
    if width == 16:
        return [emitted_scalar_register_line('sxth', reg, reg)]
    shift = 32 - width
    return [
        emitted_scalar_immediate_line('lsl', reg, reg, shift),
        emitted_scalar_immediate_line('asr', reg, reg, shift),
    ]


def aarch64_cc(cond: str) -> str:
    mapping = {
        "eq": "eq",
        "ne": "ne",
        "slt": "lt",
        "sle": "le",
        "sgt": "gt",
        "sge": "ge",
        "ult": "lo",
        "ule": "ls",
        "ugt": "hi",
        "uge": "hs",
    }
    if cond not in mapping:
        raise BackendUnavailable(f"self backend does not support icmp {cond!r}")
    return mapping[cond]


def aarch64_inverse_cc(cond: str) -> str:
    """The AArch64 condition that holds when icmp ``cond`` is false."""
    mapping = {
        "eq": "ne",
        "ne": "eq",
        "slt": "ge",
        "sle": "gt",
        "sgt": "le",
        "sge": "lt",
        "ult": "hs",
        "ule": "hi",
        "ugt": "ls",
        "uge": "lo",
    }
    if cond not in mapping:
        raise BackendUnavailable(f"self backend does not support icmp {cond!r}")
    return mapping[cond]


def emit_fcmp_result(cond: str) -> list[str]:
    direct = {
        "oeq": "eq",
        "ogt": "gt",
        "oge": "ge",
        "olt": "mi",
        "ole": "ls",
        "ord": "vc",
        "une": "ne",
        "ugt": "hi",
        "uge": "pl",
        "ult": "lt",
        "ule": "le",
        "uno": "vs",
    }
    if cond in direct:
        return [emitted_cset_line("w11", direct[cond])]
    if cond == "ueq":
        return [
            emitted_cset_line("w11", "eq"),
            emitted_cset_line("w12", "vs"),
            emitted_scalar_register_line("orr", "w11", "w11", "w12"),
        ]
    if cond == "one":
        return [
            emitted_cset_line("w11", "mi"),
            emitted_cset_line("w12", "gt"),
            emitted_scalar_register_line("orr", "w11", "w11", "w12"),
        ]
    raise BackendUnavailable(f"self backend does not support fcmp {cond!r}")
