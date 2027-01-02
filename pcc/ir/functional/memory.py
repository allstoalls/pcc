"""Bytes: the contents of a text, memory at an address, and functions written in C.

A text is an object with bytes. Objects never move, so the address of its first
byte stays valid as long as the text does; `keep` marks the last place that
needs it. An address is an integer. Those of a process always fit in a word.

The names end in what a number is stored as: `u8` to `u64` have no sign, `i8`
to `i32` have one, `f32` and `f64` are floating-point numbers. A number of 64
bits is a wide integer. An offset counts bytes and need not be aligned.
"""
from pcc.ir import stdlib_bindings
from pcc.ir.compat import ir
from pcc.ir.managed import I8, I64, POINTER, word
from pcc.ir.objects import ELEMENTS

from . import wide
from .primitives import OPERATIONS, operation

DOUBLE, SINGLE = ir.DoubleType(), ir.FloatType()


class Whole:
    """A whole number of some bits in memory or as an argument of a function."""

    def __init__(self, bits, signed):
        self.type, self.signed = ir.IntType(bits), signed
        self.operand, self.result = ("b", "v") if bits == 64 else ("i", "i")

    def machine(self, runtime, builder, value):
        """The number of a value, cut to its size."""
        if self.type.width == 64:
            return wide.read(runtime, builder, value)
        return builder.trunc(runtime.native(builder, value), self.type)

    def value(self, runtime, builder, number):
        if self.type.width == 64:
            return wide.box(runtime, builder, number)
        return runtime.integer(builder, (builder.sext if self.signed else builder.zext)(number, I64))


class Long:
    """A whole number of 64 bits with a sign, of which a value holds 63."""
    type, operand, result = I64, "i", "i"

    @staticmethod
    def machine(runtime, builder, value):
        return runtime.native(builder, value)

    @staticmethod
    def value(runtime, builder, number):
        return runtime.integer(builder, number)


class Real:
    def __init__(self, type_):
        self.type, self.operand, self.result = type_, "b", "v"

    def machine(self, runtime, builder, value):
        number = runtime.float_value(builder, value)
        return number if self.type is DOUBLE else builder.fptrunc(number, self.type)

    def value(self, runtime, builder, number):
        return runtime.float_box(builder, number if self.type is DOUBLE else builder.fpext(number, DOUBLE))


class Address:
    type, operand, result = POINTER, "i", "i"

    @staticmethod
    def machine(runtime, builder, value):
        return builder.inttoptr(runtime.native(builder, value), POINTER)

    @staticmethod
    def value(runtime, builder, number):
        return runtime.integer(builder, builder.ptrtoint(number, I64))


class Contents:
    """A text as an argument: the address of its first byte."""
    type, operand = POINTER, "b"

    @staticmethod
    def machine(runtime, builder, value):
        return runtime.payload(builder, value)


NUMBERS = {"u8": Whole(8, False), "u16": Whole(16, False), "u32": Whole(32, False), "u64": Whole(64, False),
           "i8": Whole(8, True), "i16": Whole(16, True), "i32": Whole(32, True), "f32": Real(SINGLE), "f64": Real(DOUBLE)}
# What a function in C takes and gives. A smaller whole number is passed as one of 32 bits.
PASSED = {**NUMBERS, "i64": Long, "address": Address, "text": Contents}
BLOCKS = {"text": Contents, "memory": Address}  # Where bytes are.


def _place(runtime, builder, block, base, offset, type_=I8):
    address = builder.gep(BLOCKS[block].machine(runtime, builder, base), [runtime.native(builder, offset)])
    return address if type_ is I8 else builder.bitcast(address, type_.as_pointer())


def _access(block, name, number):
    @operation(f"{block}_get_{name}", BLOCKS[block].operand + "i", number.result)
    def get(runtime, builder, base, offset):
        place = _place(runtime, builder, block, base, offset, number.type)
        return number.value(runtime, builder, builder.load(place, align=1))

    @operation(f"{block}_set_{name}", BLOCKS[block].operand + "i" + number.operand, "i")
    def set_(runtime, builder, base, offset, value):
        place = _place(runtime, builder, block, base, offset, number.type)
        builder.store(number.machine(runtime, builder, value), place, align=1)
        return word(1)


for _block in BLOCKS:
    for _name, _number in NUMBERS.items():
        _access(_block, _name, _number)


# Blocks of bytes.

@operation("text_address", "b", "i")
def _text_address(runtime, builder, value):
    return Address.value(runtime, builder, runtime.payload(builder, value))


@operation("keep", "b", "i")
def _keep(runtime, builder, value):
    """The value lives at least until here."""
    return word(1)


@operation("shorten_text", "bi", "i")
def _shorten_text(runtime, builder, value, count):
    """A text that nobody else reads now keeps only its first bytes."""
    runtime.write(builder, value, ELEMENTS, runtime.native(builder, count))
    return word(1)


def _copy(name, into, out):
    @operation(name, BLOCKS[into].operand + "i" + BLOCKS[out].operand + "ii", "i")
    def emit(runtime, builder, target, at, source, start, count):
        """Copy bytes, whose places may overlap."""
        runtime.move(builder, _place(runtime, builder, into, target, at), _place(runtime, builder, out, source, start),
                     runtime.native(builder, count))
        return word(1)


for _name, _into, _out in (("copy_text", "text", "text"), ("copy_memory", "memory", "memory"),
                           ("copy_text_to_memory", "memory", "text"), ("copy_memory_to_text", "text", "memory")):
    _copy(_name, _into, _out)


def _fill_bytes(function, b):
    target, count, byte = function.args
    pattern = b.mul(b.and_(byte, word(255)), word(0x0101010101010101))
    words, index = b.and_(count, word(-8)), b.alloca(I64)
    b.store(word(0), index)
    for lane, limit in ((I64, words), (I8, count)):
        check, body, after = (function.append_basic_block(name) for name in ("check", "fill", "next"))
        b.branch(check)
        b.position_at_end(check)
        current = b.load(index)
        b.cbranch(b.icmp_signed("<", current, limit), body, after)
        b.position_at_end(body)
        b.store(pattern if lane is I64 else b.trunc(pattern, I8),
                b.bitcast(b.gep(target, [current]), lane.as_pointer()), align=1)
        b.store(b.add(current, word(lane.width // 8)), index)
        b.branch(check)
        b.position_at_end(after)
    b.ret_void()


def _fill(block):
    @operation("fill_" + block, BLOCKS[block].operand + "iii", "i")
    def emit(runtime, builder, target, at, count, byte):
        builder.call(runtime.helper("fill", ir.VoidType(), [POINTER, I64, I64], _fill_bytes), [
            _place(runtime, builder, block, target, at), runtime.native(builder, count), runtime.native(builder, byte)])
        return word(1)


def _compare_bytes(function, b):
    left, right, count = function.args
    index = b.alloca(I64)
    b.store(word(0), index)
    whole, both, same, rest, one, following, differs, equal = (function.append_basic_block(name) for name in (
        "words", "word", "same", "bytes", "byte", "next", "differs", "equal"))

    def load(lane):
        at = b.load(index)
        return at, *(b.load(b.bitcast(b.gep(item, [at]), lane.as_pointer()), align=1) for item in (left, right))
    b.branch(whole)
    b.position_at_end(whole)
    b.cbranch(b.icmp_signed("<=", b.add(b.load(index), word(8)), count), both, rest)
    b.position_at_end(both)
    at, first, second = load(I64)
    b.cbranch(b.icmp_unsigned("==", first, second), same, rest)
    b.position_at_end(same)
    b.store(b.add(at, word(8)), index)
    b.branch(whole)
    b.position_at_end(rest)
    b.cbranch(b.icmp_signed("<", b.load(index), count), one, equal)
    b.position_at_end(one)
    at, first, second = load(I8)
    difference = b.sub(b.zext(first, I64), b.zext(second, I64))
    b.cbranch(b.icmp_unsigned("==", difference, word(0)), following, differs)
    b.position_at_end(differs)
    b.ret(difference)
    b.position_at_end(following)
    b.store(b.add(at, word(1)), index)
    b.branch(rest)
    b.position_at_end(equal)
    b.ret(word(0))


def _compare(block):
    @operation("compare_" + block, (BLOCKS[block].operand + "i") * 2 + "i", "i")
    def emit(runtime, builder, left, at, right, start, count):
        """Below, equal to or above zero, by the first byte that differs."""
        return runtime.integer(builder, builder.call(runtime.helper("compare", I64, [POINTER, POINTER, I64], _compare_bytes), [
            _place(runtime, builder, block, left, at), _place(runtime, builder, block, right, start),
            runtime.native(builder, count)]))


for _block in BLOCKS:
    _fill(_block)
    _compare(_block)


# Files. The results are numbers of bytes and places, or the number of an error negated.

INTERRUPTED = 4


def _write_bytes(output):
    def emit(function, b):
        descriptor, address, count = function.args
        done = b.alloca(I64)
        b.store(word(0), done)
        check, body, advance, failed, over, end = (function.append_basic_block(name) for name in (
            "check", "write", "advance", "failed", "over", "end"))
        b.branch(check)
        b.position_at_end(check)
        written = b.load(done)
        b.cbranch(b.icmp_signed("<", written, count), body, end)
        b.position_at_end(body)
        result = output.outcome(b, output.write(b, descriptor, b.gep(address, [written]), b.sub(count, written)))
        b.cbranch(b.icmp_signed("<", result, word(0)), failed, advance)
        b.position_at_end(advance)
        b.store(b.add(written, result), done)
        b.branch(check)
        b.position_at_end(failed)
        b.cbranch(b.icmp_signed("==", result, word(-INTERRUPTED)), check, over)
        b.position_at_end(over)
        b.ret(result)
        b.position_at_end(end)
        b.ret(count)
    return emit


def _read_bytes(output):
    def emit(function, b):
        descriptor, address, count = function.args
        again, end = function.append_basic_block("read"), function.append_basic_block("end")
        b.branch(again)
        b.position_at_end(again)
        result = output.outcome(b, output.read(b, descriptor, address, count))
        b.cbranch(b.icmp_signed("==", result, word(-INTERRUPTED)), again, end)
        b.position_at_end(end)
        b.ret(result)
    return emit


def _transfer(name, block, body):
    @operation(f"{name}_{block}", "i" + BLOCKS[block].operand + "ii", "i")
    def emit(runtime, builder, descriptor, base, at, count):
        """Move bytes between a file and a place. A read gives what there is, and a write ends with the last byte."""
        helper = runtime.helper(name + "_bytes", I64, [ir.IntType(32), POINTER, I64], body(runtime.output))
        number = builder.trunc(runtime.native(builder, descriptor), ir.IntType(32))
        return runtime.integer(builder, builder.call(helper, [
            number, _place(runtime, builder, block, base, at), runtime.native(builder, count)]))


for _block in BLOCKS:
    _transfer("read", _block, _read_bytes)
    _transfer("write", _block, _write_bytes)


@operation("seek", "iii", "i")
def _seek(runtime, builder, descriptor, offset, start):
    """Move the place in a file, from its start (0), the place (1) or its end (2)."""
    output, number = runtime.output, builder.trunc(runtime.native(builder, descriptor), ir.IntType(32))
    return runtime.integer(builder, output.outcome(builder, output.seek(
        builder, number, runtime.native(builder, offset), runtime.native(builder, start))))


# The bits of a floating-point number.

@operation("bits_of_f64", "b")
def _bits_of_double(runtime, builder, value):
    return wide.box(runtime, builder, runtime.raw_word(builder, value, 0))


@operation("f64_of_bits", "b")
def _double_of_bits(runtime, builder, value):
    return runtime.float_box(builder, builder.bitcast(wide.read(runtime, builder, value), DOUBLE))


@operation("bits_of_f32", "b", "i")
def _bits_of_single(runtime, builder, value):
    number = builder.fptrunc(runtime.float_value(builder, value), SINGLE)
    return runtime.integer(builder, builder.zext(builder.bitcast(number, ir.IntType(32)), I64))


@operation("f32_of_bits", "i")
def _single_of_bits(runtime, builder, value):
    number = builder.bitcast(builder.trunc(runtime.native(builder, value), ir.IntType(32)), SINGLE)
    return runtime.float_box(builder, builder.fpext(number, DOUBLE))


# Functions written in C.

def c_function(symbol, parameters, result):
    """The operation that calls a function. The kinds are those of `PASSED`; a result can also be None.

    The arguments after a parameter "..." go the way of C for a function that takes any number of them.
    """
    name = f"c {symbol}({','.join(parameters)}){result or ''}"
    if name in OPERATIONS:
        return name
    fixed = parameters.index("...") if "..." in parameters else None
    given = [PASSED[item] for item in parameters if item != "..."]
    found = None if result is None else PASSED[result]

    def passed(item):
        whole = isinstance(item, Whole) and item.type.width < 32
        return ir.IntType(32) if whole else item.type

    @operation(name, "".join(item.operand for item in given), "i" if found is None else found.result)
    def emit(runtime, builder, *values):
        returns = ir.VoidType() if found is None else passed(found)
        parameters = list(map(passed, given[:fixed]))
        if symbol in stdlib_bindings.PROVIDERS:
            function = stdlib_bindings.declare(runtime.module, symbol)
            if fixed is not None or function.function_type != ir.FunctionType(returns, parameters):
                raise ValueError("incompatible standard library ABI: " + symbol)
        else:
            function = runtime.external(symbol, returns, parameters, var_arg=fixed is not None)
        arguments = []
        for item, value in zip(given, values):
            number = item.machine(runtime, builder, value)
            if passed(item) is not item.type:
                number = (builder.sext if item.signed else builder.zext)(number, passed(item))
            arguments.append(number)
        answer = builder.call(function, arguments)
        if found is None:
            return word(1)
        return found.value(runtime, builder, answer if passed(found) is found.type else builder.trunc(answer, found.type))
    return name


def c_address(symbol):
    """The operation that gives the address of something that C code defines."""
    name = "c &" + symbol
    if name not in OPERATIONS:
        @operation(name, "", "i")
        def emit(runtime, builder):
            place = runtime.module.globals.get(symbol)
            if place is None:
                place = ir.GlobalVariable(runtime.module, I8, symbol)
                place.linkage = "external"
            return Address.value(runtime, builder, place)
    return name
