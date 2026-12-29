"""LLVM and pcc intrinsic calls for the owned wasm64 target."""

from __future__ import annotations

from .self_backend_ir import TypeDesc
from .self_backend_literals import const_int_from_value
from .wasm64_encode import (
    F32_BINARY, F32_COMPARE, F32_UNARY, F64, F64_BINARY, F64_COMPARE, F64_UNARY, I32, I32_BINARY,
    I32_CLZ, I32_COMPARE, I32_CTZ, I32_POPCNT, I32_ROTL, I32_ROTR, I32_WRAP_I64,
    I64, I64_BINARY, I64_CLZ, I64_COMPARE, I64_CTZ, I64_EXTEND_I32_U,
    I64_POPCNT, I64_ROTL, I64_ROTR, OP_CALL, OP_GLOBAL_GET,
    OP_GLOBAL_SET, OP_SELECT, OP_UNREACHABLE, R_FUNCTION_INDEX_LEB, R_GLOBAL_INDEX_LEB,
    STACK_POINTER,
)
from .wasm64_types import INT32, INT64, POINTER, is_aggregate, scalar_code

_NO_CODE = (
    "llvm.lifetime.", "llvm.assume", "llvm.va_end", "llvm.dbg.", "llvm.prefetch.",
    "llvm.donothing", "llvm.experimental.noalias.scope.decl", "llvm.invariant.",
)
_FLOAT_UNARY = {
    "llvm.fabs.": "abs", "llvm.floor.": "floor", "llvm.ceil.": "ceil", "llvm.trunc.": "trunc",
    "llvm.rint.": "nearest", "llvm.nearbyint.": "nearest", "llvm.roundeven.": "nearest",
    "llvm.sqrt.": "sqrt",
}
_FLOAT_BINARY = {"llvm.copysign.": "copysign", "llvm.minimum.": "min", "llvm.maximum.": "max"}
# The C mathematical functions, named without the "f" of the float versions.
_LIBRARY = {
    "llvm.sin.": "sin", "llvm.cos.": "cos", "llvm.pow.": "pow", "llvm.exp.": "exp",
    "llvm.exp2.": "exp2", "llvm.log.": "log", "llvm.log2.": "log2", "llvm.log10.": "log10",
    "llvm.fma.": "fma", "llvm.round.": "round",
}
_INLINE_COPY_LIMIT = 64


def emit_intrinsic(emitter, dest: str | None, ret_type: TypeDesc, callee: str, args) -> None:
    if callee.startswith(_NO_CODE):
        return
    if callee.startswith(("llvm.memcpy.", "llvm.memmove.", "llvm.memset.")):
        _memory(emitter, callee, args)
        return
    if callee in ("llvm.trap", "llvm.debugtrap", "llvm.ubsantrap"):
        emitter.op(OP_UNREACHABLE)
        return
    if callee.startswith("llvm.va_start"):
        offset = emitter.push_address(args[0][1])
        if emitter.variadic_local < 0:
            raise emitter.unavailable("va_start outside a variadic function")
        emitter.raw_get(emitter.variadic_local)
        emitter.store_op(POINTER, offset)
        return
    if callee.startswith("llvm.va_copy"):
        offset = emitter.push_address(args[0][1])
        emitter.load_scalar(POINTER, args[1][1], 0)
        emitter.store_op(POINTER, offset)
        return
    if ".with.overflow." in callee:
        _overflow(emitter, dest, callee.split(".")[1], args)
        return
    if callee.startswith("llvm.pcc.dynamic.alloca"):
        _dynamic_alloca(emitter, args)
        emitter.finish_value(dest, ret_type)
        return
    if callee.startswith("llvm.stacksave"):
        emitter.relocated(OP_GLOBAL_GET, R_GLOBAL_INDEX_LEB, STACK_POINTER)
        emitter.finish_value(dest, ret_type)
        return
    if callee.startswith("llvm.stackrestore"):
        emitter.push(args[0][1], POINTER)
        emitter.relocated(OP_GLOBAL_SET, R_GLOBAL_INDEX_LEB, STACK_POINTER)
        return
    if callee == "llvm.pcc.capture.gc.registers":
        # WebAssembly keeps no reference in a register that the program can
        # name; the buffer reads as sixteen empty registers.
        emitter.push(args[0][1], POINTER)
        emitter.i32_const(0)
        emitter.i64_const(128)
        emitter.fill_memory()
        emitter.relocated(OP_GLOBAL_GET, R_GLOBAL_INDEX_LEB, STACK_POINTER)
        emitter.finish_value(dest, ret_type)
        return
    if dest is None or emitter.uses.get(dest, 0) == 0:
        # Everything left only computes a value.
        return
    if callee.startswith("llvm.vector.reduce."):
        _reduce(emitter, callee, args)
    elif is_aggregate(ret_type):
        for lane in range(ret_type.count):
            columns = []
            for type_desc, value in args:
                if is_aggregate(type_desc):
                    columns.append((type_desc.elem, emitter.parts(value, type_desc)[lane]))
                else:
                    columns.append((type_desc, value))
            _value(emitter, ret_type.elem, callee, columns)
    else:
        _value(emitter, ret_type, callee, args)
    emitter.finish_value(dest, ret_type)


def _table(type_desc: TypeDesc) -> dict[str, int]:
    return I64_BINARY if scalar_code(type_desc) == I64 else I32_BINARY


def _compares(type_desc: TypeDesc) -> dict[str, int]:
    return I64_COMPARE if scalar_code(type_desc) == I64 else I32_COMPARE


def _value(emitter, ret_type: TypeDesc, callee: str, args) -> None:
    """Push the scalar result of a side-effect-free intrinsic."""
    for prefix, name in _FLOAT_UNARY.items():
        if callee.startswith(prefix):
            emitter.push(args[0][1], args[0][0])
            emitter.op((F64_UNARY if ret_type.width == 64 else F32_UNARY)[name])
            return
    for prefix, name in _FLOAT_BINARY.items():
        if callee.startswith(prefix):
            emitter.push(args[0][1], args[0][0])
            emitter.push(args[1][1], args[1][0])
            emitter.op((F64_BINARY if ret_type.width == 64 else F32_BINARY)[name])
            return
    for prefix, name in _LIBRARY.items():
        if callee.startswith(prefix):
            symbol = name if ret_type.width == 64 else name + "f"
            for type_desc, value in args:
                emitter.push(value, type_desc)
            code = scalar_code(ret_type)
            wanted = (tuple(scalar_code(arg[0]) for arg in args), (code,))
            if emitter.module.function_signature(symbol, wanted) != wanted:
                raise emitter.unavailable("@" + symbol + " has another prototype")
            emitter.relocated(OP_CALL, R_FUNCTION_INDEX_LEB, symbol)
            return
    if callee.startswith("llvm.fmuladd."):
        table = F64_BINARY if ret_type.width == 64 else F32_BINARY
        emitter.push(args[0][1], ret_type)
        emitter.push(args[1][1], ret_type)
        emitter.op(table["fmul"])
        emitter.push(args[2][1], ret_type)
        emitter.op(table["fadd"])
        return
    if callee.startswith(("llvm.minnum.", "llvm.maxnum.")):
        _number_extreme(emitter, ret_type, callee.startswith("llvm.minnum."), args)
        return
    if callee.startswith(("llvm.smax.", "llvm.smin.", "llvm.umax.", "llvm.umin.")):
        _integer_extreme(emitter, ret_type, callee[5:9], args)
        return
    if callee.startswith("llvm.abs."):
        value = emitter.temporary(scalar_code(ret_type))
        emitter.push_signed(args[0][1], ret_type)
        emitter.local_tee(value)
        code = scalar_code(ret_type)
        emitter.constant(0, code)
        emitter.raw_get(value)
        emitter.op(_table(ret_type)["sub"])
        emitter.raw_get(value)
        emitter.constant(0, code)
        emitter.op(_compares(ret_type)["sge"])
        emitter.op(OP_SELECT)
        emitter.normalize(ret_type)
        emitter.release(value)
        return
    if callee.startswith(("llvm.ctlz.", "llvm.cttz.", "llvm.ctpop.")):
        _count_bits(emitter, ret_type, callee, args[0][1])
        return
    if callee.startswith("llvm.bswap."):
        _swap_bytes(emitter, ret_type, args[0][1])
        return
    if callee.startswith(("llvm.fshl.", "llvm.fshr.")):
        _funnel_shift(emitter, ret_type, callee.startswith("llvm.fshl."), args)
        return
    if callee.startswith(("llvm.fptosi.sat.", "llvm.fptoui.sat.")):
        if ret_type.width not in (32, 64):
            raise emitter.unavailable("saturating conversion to " + ret_type.describe())
        emitter.cast(callee[5:11], args[0][0], args[0][1], ret_type)
        return
    if ".sat." in callee:
        _saturating(emitter, ret_type, callee[5:9], args)
        return
    if callee.startswith(("llvm.scmp.", "llvm.ucmp.")):
        sign = callee[5]
        source = args[0][0]
        left = _held_integer(emitter, args[0][1], source, sign == "s")
        right = _held_integer(emitter, args[1][1], source, sign == "s")
        for test in ("gt", "lt"):
            emitter.raw_get(left)
            emitter.raw_get(right)
            emitter.op(_compares(source)[sign + test])
        emitter.op(I32_BINARY["sub"])
        emitter.release(left)
        emitter.release(right)
        if scalar_code(ret_type) == I64:
            emitter.op(0xAC)
        emitter.normalize(ret_type)
        return
    if callee.startswith("llvm.is.fpclass."):
        _float_class(emitter, args)
        return
    if callee.startswith(("llvm.expect.", "llvm.launder.", "llvm.strip.", "llvm.ssa.copy", "llvm.ptrmask.",
                          "llvm.threadlocal.address")):
        emitter.push(args[0][1], args[0][0])
        if callee.startswith("llvm.ptrmask."):
            emitter.push(args[1][1], args[1][0])
            emitter.op(I64_BINARY["and"])
        return
    if callee.startswith("llvm.is.constant."):
        emitter.i32_const(0)
        return
    if callee.startswith("llvm.objectsize."):
        emitter.constant(-1 if args[1][1] in ("0", "false") else 0, scalar_code(ret_type))
        return
    if callee.startswith("llvm.frameaddress"):
        if const_int_from_value(args[0][1]) != 0:
            raise emitter.unavailable("llvm.frameaddress supports only depth 0")
        emitter.push_frame(0)
        return
    if callee.startswith("llvm.returnaddress"):
        emitter.i64_const(0)
        return
    raise emitter.unavailable("intrinsic @" + callee)


def _held_integer(emitter, value: str, type_desc: TypeDesc, signed: bool) -> int:
    if signed:
        emitter.push_signed(value, type_desc)
    else:
        emitter.push(value, type_desc)
    local = emitter.temporary(scalar_code(type_desc))
    emitter.local_set(local)
    emitter.last_set_end = -1
    return local


def _memory(emitter, callee: str, args) -> None:
    size = const_int_from_value(emitter.resolve(args[2][1]))
    if size == 0:
        return
    if callee.startswith("llvm.memcpy.") and size is not None and 0 < size <= _INLINE_COPY_LIMIT:
        target, target_offset = emitter.held_address(args[0][1])
        source, source_offset = emitter.held_address(args[1][1])
        done = 0
        for width in (8, 4, 2, 1):
            chunk = TypeDesc("int", width * 8)
            while size - done >= width:
                emitter.raw_get(target)
                emitter.raw_get(source)
                emitter.load_op(chunk, source_offset + done)
                emitter.store_op(chunk, target_offset + done)
                done += width
        emitter.release_address(target)
        emitter.release_address(source)
        return
    if callee.startswith("llvm.memset.") and size is not None and 0 < size <= _INLINE_COPY_LIMIT:
        byte = const_int_from_value(emitter.resolve(args[1][1]))
        if byte is not None:
            byte &= 255
            target, target_offset = emitter.held_address(args[0][1])
            done = 0
            for width in (8, 4, 2, 1):
                chunk = TypeDesc("int", width * 8)
                pattern = int.from_bytes(bytes([byte]) * width, "little")
                while size - done >= width:
                    emitter.raw_get(target)
                    emitter.constant(pattern, scalar_code(chunk))
                    emitter.store_op(chunk, target_offset + done)
                    done += width
            emitter.release_address(target)
            return
    emitter.push(args[0][1], POINTER)
    if callee.startswith("llvm.memset."):
        emitter.push(args[1][1], args[1][0])
        emitter.push_i64(args[2][1], args[2][0], False)
        emitter.fill_memory()
        return
    emitter.push(args[1][1], POINTER)
    emitter.push_i64(args[2][1], args[2][0], False)
    emitter.copy_memory()


def _dynamic_alloca(emitter, args) -> None:
    alignment = const_int_from_value(args[1][1]) or 16
    emitter.relocated(OP_GLOBAL_GET, R_GLOBAL_INDEX_LEB, STACK_POINTER)
    emitter.push(args[0][1], INT64)
    emitter.op(I64_BINARY["sub"])
    emitter.i64_const(-max(16, alignment))
    emitter.op(I64_BINARY["and"])
    top = emitter.temporary(I64)
    emitter.local_tee(top)
    emitter.relocated(OP_GLOBAL_SET, R_GLOBAL_INDEX_LEB, STACK_POINTER)
    emitter.raw_get(top)
    emitter.release(top)


def _overflow(emitter, dest: str | None, name: str, args) -> None:
    signed = name[0] == "s"
    op = name[1:]
    type_desc = args[0][0]
    if dest is None or emitter.uses.get(dest, 0) == 0:
        return
    width = type_desc.width
    if width < 64 and (width <= 32 or op != "mul"):
        # The exact result fits in 64 bits, so compare it with its own
        # truncation to the operand width.
        emitter.push_i64(args[0][1], type_desc, signed)
        emitter.push_i64(args[1][1], type_desc, signed)
        emitter.op(I64_BINARY[op])
        exact = emitter.temporary(I64)
        emitter.local_tee(exact)
        if signed:
            emitter.i64_const(64 - width)
            emitter.op(I64_BINARY["shl"])
            emitter.i64_const(64 - width)
            emitter.op(I64_BINARY["ashr"])
        else:
            emitter.i64_const((1 << width) - 1)
            emitter.op(I64_BINARY["and"])
        emitter.raw_get(exact)
        emitter.op(I64_COMPARE["ne"])
        emitter.store_leaf(dest, 1)
        emitter.last_set_end = -1
        emitter.raw_get(exact)
        if width <= 32:
            emitter.op(I32_WRAP_I64)
        emitter.normalize(type_desc)
        emitter.store_leaf(dest, 0)
        emitter.release(exact)
        return
    if width != 64:
        raise emitter.unavailable("overflow check on " + type_desc.describe())
    left = emitter.held(args[0][1], type_desc)
    right = emitter.held(args[1][1], type_desc)
    result = emitter.temporary(I64)
    emitter.raw_get(left)
    emitter.raw_get(right)
    emitter.op(I64_BINARY[op])
    emitter.local_set(result)
    emitter.last_set_end = -1
    if op == "mul":
        from .wasm64_select import UMULH_HELPER
        emitter.raw_get(left)
        emitter.raw_get(right)
        emitter.call_helper(UMULH_HELPER)
        if signed:
            for first, second in ((left, right), (right, left)):
                emitter.raw_get(first)
                emitter.i64_const(63)
                emitter.op(I64_BINARY["ashr"])
                emitter.raw_get(second)
                emitter.op(I64_BINARY["and"])
                emitter.op(I64_BINARY["sub"])
            emitter.raw_get(result)
            emitter.i64_const(63)
            emitter.op(I64_BINARY["ashr"])
        else:
            emitter.i64_const(0)
        emitter.op(I64_COMPARE["ne"])
    elif not signed:
        emitter.raw_get(result if op == "add" else left)
        emitter.raw_get(left if op == "add" else right)
        emitter.op(I64_COMPARE["ult"])
    else:
        # Overflow flips the sign against both addends, or against the
        # minuend when the operands' signs differ.
        emitter.raw_get(left)
        emitter.raw_get(result)
        emitter.op(I64_BINARY["xor"])
        emitter.raw_get(right if op == "add" else left)
        emitter.raw_get(result if op == "add" else right)
        emitter.op(I64_BINARY["xor"])
        emitter.op(I64_BINARY["and"])
        emitter.i64_const(0)
        emitter.op(I64_COMPARE["slt"])
    emitter.store_leaf(dest, 1)
    emitter.last_set_end = -1
    emitter.raw_get(result)
    emitter.store_leaf(dest, 0)
    for local in (left, right, result):
        emitter.release(local)


def _number_extreme(emitter, type_desc: TypeDesc, minimum: bool, args) -> None:
    """minnum/maxnum: a NaN operand yields the other one."""
    code = scalar_code(type_desc)
    compare = F64_COMPARE if code == F64 else F32_COMPARE
    left = emitter.held(args[0][1], type_desc)
    right = emitter.held(args[1][1], type_desc)
    emitter.raw_get(left)
    emitter.raw_get(right)
    emitter.raw_get(left)
    emitter.raw_get(right)
    emitter.op((F64_BINARY if code == F64 else F32_BINARY)["min" if minimum else "max"])
    for local in (left, right):
        emitter.raw_get(local)
        emitter.raw_get(local)
        emitter.op(compare["ne"])
        emitter.op(OP_SELECT)
    emitter.release(left)
    emitter.release(right)


def _integer_extreme(emitter, type_desc: TypeDesc, name: str, args) -> None:
    signed = name[0] == "s"
    left = _held_integer(emitter, args[0][1], type_desc, signed)
    right = _held_integer(emitter, args[1][1], type_desc, signed)
    emitter.raw_get(left)
    emitter.raw_get(right)
    emitter.raw_get(left)
    emitter.raw_get(right)
    emitter.op(_compares(type_desc)[name[0] + ("gt" if name[1:] == "max" else "lt")])
    emitter.op(OP_SELECT)
    if signed:
        emitter.normalize(type_desc)
    emitter.release(left)
    emitter.release(right)


def _count_bits(emitter, type_desc: TypeDesc, callee: str, value: str) -> None:
    wide = scalar_code(type_desc) == I64
    natural = 64 if wide else 32
    emitter.push(value, type_desc)
    if callee.startswith("llvm.ctpop."):
        emitter.op(I64_POPCNT if wide else I32_POPCNT)
        return
    if callee.startswith("llvm.ctlz."):
        emitter.op(I64_CLZ if wide else I32_CLZ)
        if type_desc.width != natural:
            emitter.constant(natural - type_desc.width, I64 if wide else I32)
            emitter.op(_table(type_desc)["sub"])
        return
    if type_desc.width != natural:
        emitter.constant(1 << type_desc.width, I64 if wide else I32)
        emitter.op(_table(type_desc)["or"])
    emitter.op(I64_CTZ if wide else I32_CTZ)


def _swap_word(emitter, local: int) -> None:
    emitter.raw_get(local)
    emitter.i32_const(8)
    emitter.op(I32_ROTL)
    emitter.i32_const(0x00FF00FF)
    emitter.op(I32_BINARY["and"])
    emitter.raw_get(local)
    emitter.i32_const(8)
    emitter.op(I32_ROTR)
    emitter.i32_const(0xFF00FF00)
    emitter.op(I32_BINARY["and"])
    emitter.op(I32_BINARY["or"])


def _swap_bytes(emitter, type_desc: TypeDesc, value: str) -> None:
    if type_desc.width in (16, 32):
        word = emitter.held(value, type_desc)
        _swap_word(emitter, word)
        if type_desc.width == 16:
            emitter.i32_const(16)
            emitter.op(I32_BINARY["lshr"])
        emitter.release(word)
        return
    if type_desc.width != 64:
        raise emitter.unavailable("byte swap of " + type_desc.describe())
    whole = emitter.held(value, type_desc)
    word = emitter.temporary(I32)
    for shift in (0, 32):
        emitter.raw_get(whole)
        if shift:
            emitter.i64_const(shift)
            emitter.op(I64_BINARY["lshr"])
        emitter.op(I32_WRAP_I64)
        emitter.local_set(word)
        emitter.last_set_end = -1
        _swap_word(emitter, word)
        emitter.op(I64_EXTEND_I32_U)
        if not shift:
            emitter.i64_const(32)
            emitter.op(I64_BINARY["shl"])
    emitter.op(I64_BINARY["or"])
    emitter.release(whole)
    emitter.release(word)


def _funnel_shift(emitter, type_desc: TypeDesc, left: bool, args) -> None:
    code = scalar_code(type_desc)
    table = _table(type_desc)
    width = type_desc.width
    high = emitter.resolve(args[0][1])
    low = emitter.resolve(args[1][1])
    if width in (32, 64) and high == low:
        first = emitter.held(high, type_desc)
        emitter.raw_get(first)
        emitter.push(args[2][1], type_desc)
        if left:
            emitter.op(I64_ROTL if code == I64 else I32_ROTL)
        else:
            emitter.op(I64_ROTR if code == I64 else I32_ROTR)
        emitter.release(first)
        return
    if width & (width - 1):
        raise emitter.unavailable("funnel shift of " + type_desc.describe())
    upper = emitter.held(high, type_desc)
    lower = emitter.held(low, type_desc)
    emitter.push(args[2][1], type_desc)
    emitter.constant(width - 1, code)
    emitter.op(table["and"])
    count = emitter.temporary(code)
    emitter.local_set(count)
    emitter.last_set_end = -1
    # The other word moves by width - count in two steps, because a shift by
    # the whole width would wrap around to zero.
    near, far = (upper, lower) if left else (lower, upper)
    toward, away = ("shl", "lshr") if left else ("lshr", "shl")
    emitter.raw_get(near)
    emitter.raw_get(count)
    emitter.op(table[toward])
    emitter.raw_get(far)
    emitter.constant(1, code)
    emitter.op(table[away])
    emitter.raw_get(count)
    emitter.constant(width - 1, code)
    emitter.op(table["xor"])
    emitter.op(table[away])
    emitter.op(table["or"])
    emitter.normalize(type_desc)
    for local in (upper, lower, count):
        emitter.release(local)


def _saturating(emitter, type_desc: TypeDesc, name: str, args) -> None:
    signed = name[0] == "s"
    op = name[1:]
    width = type_desc.width
    if width <= 32:
        emitter.push_i64(args[0][1], type_desc, signed)
        emitter.push_i64(args[1][1], type_desc, signed)
        emitter.op(I64_BINARY[op])
        exact = emitter.temporary(I64)
        emitter.local_set(exact)
        emitter.last_set_end = -1
        low = -(1 << (width - 1)) if signed else 0
        high = (1 << (width - 1)) - 1 if signed else (1 << width) - 1
        for bound, test in ((low, "slt"), (high, "sgt")):
            emitter.i64_const(bound)
            emitter.raw_get(exact)
            emitter.raw_get(exact)
            emitter.i64_const(bound)
            emitter.op(I64_COMPARE[test])
            emitter.op(OP_SELECT)
            emitter.local_set(exact)
            emitter.last_set_end = -1
        emitter.raw_get(exact)
        emitter.op(I32_WRAP_I64)
        emitter.normalize(type_desc)
        emitter.release(exact)
        return
    if width != 64:
        raise emitter.unavailable("saturating arithmetic on " + type_desc.describe())
    left = emitter.held(args[0][1], type_desc)
    right = emitter.held(args[1][1], type_desc)
    result = emitter.temporary(I64)
    if not signed:
        emitter.i64_const(-1 if op == "add" else 0)
        emitter.raw_get(left)
        emitter.raw_get(right)
        emitter.op(I64_BINARY[op])
        emitter.local_tee(result)
        emitter.raw_get(result if op == "add" else left)
        emitter.raw_get(left if op == "add" else right)
        emitter.op(I64_COMPARE["ult"])
        emitter.op(OP_SELECT)
    else:
        # The limit on the side of the left operand's sign.
        emitter.raw_get(left)
        emitter.i64_const(63)
        emitter.op(I64_BINARY["ashr"])
        emitter.i64_const((1 << 63) - 1)
        emitter.op(I64_BINARY["xor"])
        emitter.raw_get(left)
        emitter.raw_get(right)
        emitter.op(I64_BINARY[op])
        emitter.local_tee(result)
        emitter.raw_get(left)
        emitter.raw_get(result)
        emitter.op(I64_BINARY["xor"])
        emitter.raw_get(right if op == "add" else left)
        emitter.raw_get(result if op == "add" else right)
        emitter.op(I64_BINARY["xor"])
        emitter.op(I64_BINARY["and"])
        emitter.i64_const(0)
        emitter.op(I64_COMPARE["slt"])
        emitter.op(OP_SELECT)
    for local in (left, right, result):
        emitter.release(local)


def _float_class(emitter, args) -> None:
    """llvm.is.fpclass on the bit pattern; the mask is LangRef's ten classes."""
    type_desc = args[0][0]
    mask = const_int_from_value(args[1][1])
    if mask is None:
        raise emitter.unavailable("llvm.is.fpclass needs a constant mask")
    wide = type_desc.width == 64
    integer = INT64 if wide else INT32
    code = I64 if wide else I32
    table = I64_BINARY if wide else I32_BINARY
    compare = I64_COMPARE if wide else I32_COMPARE
    fraction = 52 if wide else 23
    infinity = 0x7FF << 52 if wide else 0xFF << 23
    emitter.push(args[0][1], type_desc)
    emitter.op(0xBD if wide else 0xBC)
    bits = emitter.temporary(code)
    emitter.local_tee(bits)
    emitter.constant((1 << (integer.width - 1)) - 1, code)
    emitter.op(table["and"])
    size = emitter.temporary(code)
    emitter.local_set(size)
    emitter.last_set_end = -1
    emitter.i32_const(0)
    quiet = infinity | 1 << (fraction - 1)
    smallest = 1 << fraction
    # Each class is a closed range of magnitudes, with one mask bit per sign.
    ranges = (
        (infinity + 1, quiet - 1, 0x1, 0x1),
        (quiet, (1 << (integer.width - 1)) - 1, 0x2, 0x2),
        (infinity, infinity, 0x4, 0x200),
        (smallest, infinity - 1, 0x8, 0x100),
        (1, smallest - 1, 0x10, 0x80),
        (0, 0, 0x20, 0x40),
    )
    for low, high, negative, positive in ranges:
        below = bool(mask & negative)
        above = bool(mask & positive)
        if not below and not above:
            continue
        emitter.raw_get(size)
        emitter.constant(low, code)
        emitter.op(table["sub"])
        emitter.constant(high - low, code)
        emitter.op(compare["ule"])
        if below != above:
            emitter.raw_get(bits)
            emitter.constant(0, code)
            emitter.op(compare["slt" if below else "sge"])
            emitter.op(I32_BINARY["and"])
        emitter.op(I32_BINARY["or"])
    emitter.release(bits)
    emitter.release(size)


def _reduce(emitter, callee: str, args) -> None:
    name = callee[len("llvm.vector.reduce."):].split(".")[0]
    vector = args[-1][0]
    lanes = emitter.parts(args[-1][1], vector)
    element = vector.elem
    if name in ("add", "mul", "and", "or", "xor"):
        table = _table(element)
        emitter.push(lanes[0], element)
        for lane in lanes[1:]:
            emitter.push(lane, element)
            emitter.op(table[name])
        emitter.normalize(element)
        return
    if name in ("fadd", "fmul"):
        table = F64_BINARY if element.width == 64 else F32_BINARY
        emitter.push(args[0][1], element)
        for lane in lanes:
            emitter.push(lane, element)
            emitter.op(table[name])
        return
    if name in ("smax", "smin", "umax", "umin"):
        signed = name[0] == "s"
        best = _held_integer(emitter, lanes[0], element, signed)
        for lane in lanes[1:]:
            other = _held_integer(emitter, lane, element, signed)
            emitter.raw_get(best)
            emitter.raw_get(other)
            emitter.raw_get(best)
            emitter.raw_get(other)
            emitter.op(_compares(element)[name[0] + ("gt" if name[1:] == "max" else "lt")])
            emitter.op(OP_SELECT)
            emitter.local_set(best)
            emitter.last_set_end = -1
            emitter.release(other)
        emitter.raw_get(best)
        emitter.normalize(element)
        emitter.release(best)
        return
    raise emitter.unavailable("intrinsic @" + callee)

