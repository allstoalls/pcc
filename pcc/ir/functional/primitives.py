"""Operations on values that need no function of the program.

Operand kinds: `i` is a known integer, `v` is consumed, `b` is borrowed: the
operation reads it, and it is dropped afterwards when nothing else needs it.
A result of kind `i` is a known integer; a condition is the integer 0 or 1.
An operation trusts its operands. A language that checks types at run time
tests them first, with `is_integer` and `has_tag`.
"""
from pcc.ir import stdlib_bindings
from pcc.ir.compat import ir
from pcc.ir.managed import I1, I8, I32, I64, word
from pcc.ir.objects import FIRST, SLOTS

from .runtime import FLOAT, FUNCTION, PARTIAL, TEXT, special_word

ARGUMENTS = 1 << 17  # Bytes of program arguments that are read on Linux.
CONDITIONS = {}
OPERATIONS = {}


def operation(name, operands, result="v", *, table=OPERATIONS):
    def add(function):
        table[name] = (operands, result, function)
        return function
    return add


def condition(name, operands):
    return operation(name, operands, "i", table=CONDITIONS)


def _compare(name, symbol, unsigned=False):
    @condition(name, "ii")
    def emit(runtime, builder, left, right):
        # Both words carry the same low bit, so their order is that of the integers.
        compare = builder.icmp_unsigned if unsigned else builder.icmp_signed
        return compare(symbol, left, right)


for _name, _symbol in (("equal", "=="), ("not_equal", "!="), ("less", "<"), ("less_equal", "<="),
                       ("greater", ">"), ("greater_equal", ">=")):
    _compare(_name, _symbol)
_compare("below", "<", unsigned=True)  # 0 <= left < right for right >= 0.


@condition("same_word", "bb")
def _same_word(runtime, builder, left, right):
    """The same constant. Two objects never compare equal; see `identical`."""
    return builder.icmp_unsigned("==", left, right)


@condition("is_integer", "b")
def _is_integer(runtime, builder, value):
    return builder.trunc(value, I1)


@condition("identical", "bb")
def _identical(runtime, builder, left, right):
    return builder.icmp_unsigned("==", left, right)


def has_tag(runtime, builder, value, tag):
    def emit(function, b):
        value, tag = function.args
        constant = runtime.when(function, b, runtime.is_reference(b, value))
        b.ret(b.zext(b.icmp_signed("==", runtime.tag_of(b, value), tag), I64))
        b.position_at_end(constant)
        b.ret(word(0))
    result = builder.call(runtime.helper("has_tag", I64, [I64, I64], emit), [value, tag])
    return builder.icmp_unsigned("!=", result, word(0))


for _name, _tag in (("is_text", TEXT), ("is_float", FLOAT), ("is_array", -4)):
    def _add(name, tag):
        @condition(name, "b")
        def emit(runtime, builder, value):
            return has_tag(runtime, builder, value, word(tag))
    _add(_name, _tag)


@condition("has_tag", "bi")
def _has_tag(runtime, builder, value, tag):
    """Whether the value is an object with the tag, which is a constant of the program."""
    return has_tag(runtime, builder, value, runtime.native(builder, tag))


@condition("is_function", "b")
def _is_function(runtime, builder, value):
    return builder.or_(has_tag(runtime, builder, value, word(FUNCTION)),
                       has_tag(runtime, builder, value, word(PARTIAL)))


# Integers. A result wraps to 63 bits, like OCaml's int.

@operation("add", "ii", "i")
def _add_integers(runtime, builder, left, right):
    return builder.sub(builder.add(left, right), word(1))


@operation("subtract", "ii", "i")
def _subtract(runtime, builder, left, right):
    return builder.add(builder.sub(left, right), word(1))


@operation("multiply", "ii", "i")
def _multiply(runtime, builder, left, right):
    return builder.add(builder.mul(builder.sub(left, word(1)), runtime.native(builder, right)), word(1))


@operation("quotient", "ii", "i")
def _quotient(runtime, builder, left, right):
    """Rounded toward zero. The divisor must not be zero; -2**62 / -1 wraps."""
    return runtime.integer(builder, builder.sdiv(runtime.native(builder, left), runtime.native(builder, right)))


@operation("remainder", "ii", "i")
def _remainder(runtime, builder, left, right):
    return runtime.integer(builder, builder.srem(runtime.native(builder, left), runtime.native(builder, right)))


@operation("bit_and", "ii", "i")
def _bit_and(runtime, builder, left, right):
    return builder.and_(left, right)


@operation("bit_or", "ii", "i")
def _bit_or(runtime, builder, left, right):
    return builder.or_(left, right)


@operation("bit_xor", "ii", "i")
def _bit_xor(runtime, builder, left, right):
    return builder.or_(builder.xor(left, right), word(1))


@operation("shift_left", "ii", "i")
def _shift_left(runtime, builder, left, right):
    """The count must be from 0 to 63."""
    return builder.or_(builder.shl(builder.sub(left, word(1)), runtime.native(builder, right)), word(1))


@operation("shift_right", "ii", "i")
def _shift_right(runtime, builder, left, right):
    return builder.or_(builder.ashr(left, runtime.native(builder, right)), word(1))


@operation("shift_right_logical", "ii", "i")
def _shift_right_logical(runtime, builder, left, right):
    """Of the 63-bit pattern."""
    return builder.or_(builder.lshr(left, runtime.native(builder, right)), word(1))


def _overflows(name, combine):
    @condition(name, "ii")
    def emit(runtime, builder, left, right):
        """Whether the exact result needs more than 63 bits."""
        return combine(runtime, builder, left, right)


def _sum_overflow(runtime, builder, left, right):
    total = builder.add(builder.sub(left, word(1)), right)
    return builder.icmp_signed("<", builder.and_(builder.xor(left, total), builder.xor(right, total)), word(0))


def _difference_overflow(runtime, builder, left, right):
    left, right = builder.sub(left, word(1)), builder.sub(right, word(1))
    total = builder.sub(left, right)
    return builder.icmp_signed("<", builder.and_(builder.xor(left, right), builder.xor(left, total)), word(0))


def _product_overflow(runtime, builder, left, right):
    def emit(function, b):
        left, right = function.args
        # left is doubled, so the machine product overflows exactly when 63 bits do.
        left, right = b.sub(left, word(1)), runtime.native(b, right)
        product = b.mul(left, right)
        zero = runtime.when(function, b, b.icmp_signed("!=", right, word(0)))
        minus = runtime.when(function, b, b.icmp_signed("!=", right, word(-1)))
        b.ret(b.zext(b.icmp_signed("!=", b.sdiv(product, right), left), I64))
        b.position_at_end(minus)
        b.ret(b.zext(b.icmp_signed("==", left, word(-1 << 63)), I64))
        b.position_at_end(zero)
        b.ret(word(0))
    result = builder.call(runtime.helper("product_overflow", I64, [I64, I64], emit), [left, right])
    return builder.icmp_unsigned("!=", result, word(0))


_overflows("sum_overflows", _sum_overflow)
_overflows("difference_overflows", _difference_overflow)
_overflows("product_overflows", _product_overflow)


# Objects.

@operation("tag", "b", "i")
def _tag(runtime, builder, value):
    """The tag of an object. The language must know that it is one."""
    return runtime.integer(builder, runtime.tag_of(builder, value))


@operation("assign_field", "biv", "i")
def _assign_field(runtime, builder, target, index, value):
    slot = runtime.native(builder, index)
    runtime.assign(builder, target, slot, value)
    return word(1)


@operation("field_at", "bi")
def _field_at(runtime, builder, value, index):
    slot = runtime.native(builder, index)
    return runtime.fetch(builder, value, slot)


@operation("field_count", "b", "i")
def _field_count(runtime, builder, value):
    return runtime.integer(builder, runtime.described(builder, value, SLOTS))


@operation("new_array", "iv")
def _new_array(runtime, builder, count, value):
    return runtime.new_array(builder, runtime.native(builder, count), value)


@operation("copy_fields", "bibii", "i")
def _copy_fields(runtime, builder, target, at, source, start, count):
    return runtime.replace_fields(builder, target, runtime.native(builder, at),
                                  runtime.native(builder, count), source, runtime.native(builder, start))


@operation("fill_fields", "biib", "i")
def _fill_fields(runtime, builder, target, at, count, value):
    return runtime.replace_fields(builder, target, runtime.native(builder, at),
                                  runtime.native(builder, count), value)


@operation("length", "b", "i")
def _length(runtime, builder, value):
    """Elements of an array or bytes of a text."""
    return runtime.integer(builder, runtime.length(builder, value))


@operation("find_word", "biib", "i")
def _find_word(runtime, builder, array, end, step, value):
    """The first index of a word among the elements 0, step, 2 * step, ... before `end`, or -1."""
    def emit(function, b):
        array, end, step, value = function.args
        entry = b.block
        check, compare, found, missing = (function.append_basic_block(name) for name in (
            "check", "compare", "found", "missing"))
        b.branch(check)
        b.position_at_end(check)
        index = b.phi(I64)
        index.add_incoming(word(0), entry)
        b.cbranch(b.icmp_signed("<", index, end), compare, missing)
        b.position_at_end(compare)
        following = b.add(index, step)
        index.add_incoming(following, compare)
        b.cbranch(b.icmp_unsigned("==", runtime.read(b, array, b.add(index, word(FIRST))), value), found, check)
        b.position_at_end(found)
        b.ret(index)
        b.position_at_end(missing)
        b.ret(word(-1))
    places = [array, runtime.native(builder, end), runtime.native(builder, step), value]
    return runtime.integer(builder, builder.call(runtime.helper("find_word", I64, [I64] * 4, emit), places))


# Bytes.

@operation("text_byte", "bi", "i")
def _text_byte(runtime, builder, value, index):
    data = runtime.payload(builder, value)
    byte = builder.load(builder.gep(data, [runtime.native(builder, index)]))
    return runtime.integer(builder, builder.zext(byte, I64))


@operation("set_text_byte", "bii", "i")
def _set_text_byte(runtime, builder, value, index, byte):
    data = runtime.payload(builder, value)
    builder.store(builder.trunc(runtime.native(builder, byte), I8),
                  builder.gep(data, [runtime.native(builder, index)]))
    return word(1)


@operation("new_text", "i")
def _new_text(runtime, builder, count):
    """Zero bytes."""
    return runtime.new_bytes(builder, runtime.native(builder, count))


# Output and the end of the process.

@operation("write", "b", "i")
def _write(runtime, builder, value):
    runtime.write_text(builder, 1, value)
    return word(1)


@operation("write_error", "b", "i")
def _write_error(runtime, builder, value):
    runtime.write_text(builder, 2, value)
    return word(1)


def _descriptor(runtime, builder, value):
    return builder.trunc(runtime.native(builder, value), I32)


@operation("read", "ib", "i")
def _read(runtime, builder, descriptor, value):
    """Read from a file into a text. The number of bytes read, 0 at the end, negative after an error."""
    return runtime.integer(builder, runtime.output.read(
        builder, _descriptor(runtime, builder, descriptor), runtime.payload(builder, value),
        runtime.length(builder, value)))


def _open(name, purpose):
    @operation(name, "b", "i")
    def emit(runtime, builder, path):
        """Open a file whose path ends with a zero byte. A descriptor, or the number of an error negated."""
        output = runtime.output
        found = builder.sext(output.open(builder, runtime.payload(builder, path), purpose), I64)
        return runtime.integer(builder, output.outcome(builder, found))


_open("open_input", "input")
_open("open_output", "output")
_open("open_append", "append")
_open("open_update", "update")


@operation("write_to", "ib", "i")
def _write_to(runtime, builder, descriptor, value):
    builder.call(runtime.output.write_helper(), [
        _descriptor(runtime, builder, descriptor), runtime.payload(builder, value), runtime.length(builder, value)])
    return word(1)


def _windows_arguments(runtime, function, b):
    """The bytes of `arguments` from the UTF-16 command line. The start of the runtime has already read it once."""
    output, pointer = runtime.output, I8.as_pointer()
    counter, index, total = b.alloca(I32), b.alloca(I64), b.alloca(I64)
    vector = b.bitcast(b.call(output.external("CommandLineToArgvW", pointer, [pointer, I32.as_pointer()]), [
        b.call(output.external("GetCommandLineW", pointer, []), []), counter]), pointer.as_pointer())
    count = b.sext(b.load(counter), I64)
    length = output.external("strlen", I64, [pointer])

    def each(name, body):
        test, step, done = (function.append_basic_block(name + part) for part in ("_test", "_step", "_done"))
        b.store(word(0), index)
        b.branch(test)
        b.position_at_end(test)
        place = b.load(index)
        b.cbranch(b.icmp_signed("<", place, count), step, done)
        b.position_at_end(step)
        body(b.gep(vector, [place]))
        b.store(b.add(place, word(1)), index)
        b.branch(test)
        b.position_at_end(done)

    def convert(slot):
        item = b.call(output.external("pcc_win_utf8", pointer, [pointer]), [b.load(slot)])
        b.store(item, slot)
        b.store(b.add(b.load(total), b.add(b.call(length, [item]), word(1))), total)

    b.store(word(0), total)
    each("convert", convert)
    text = runtime.new_bytes(b, b.load(total))
    b.store(word(0), total)

    def copy(slot):
        item, at = b.load(slot), b.load(total)
        size = b.add(b.call(length, [item]), word(1))
        runtime.move(b, b.gep(runtime.payload(b, text), [at]), item, size)
        b.call(output.external("free", ir.VoidType(), [pointer]), [item])
        b.store(b.add(at, size), total)

    each("copy", copy)
    b.call(output.external("LocalFree", pointer, [pointer]), [b.bitcast(vector, pointer)])
    return text


@operation("arguments", "")
def _arguments(runtime, builder):
    """The name of the program and its arguments, each with a zero byte after it."""
    def emit(function, b):
        output, double = runtime.output, I8.as_pointer().as_pointer()
        if output.darwin:
            count = b.load(b.call(output.external("_NSGetArgc", I32.as_pointer(), []), []))
            vector = b.load(b.call(output.external("_NSGetArgv", double.as_pointer(), []), []))
            first = b.load(vector)  # The system stores the arguments one after another.
            last = b.load(b.gep(vector, [b.sub(b.sext(count, I64), word(1))]))
            end = b.add(b.ptrtoint(last, I64), b.call(output.external("strlen", I64, [I8.as_pointer()]), [last]))
            size = b.add(b.sub(end, b.ptrtoint(first, I64)), word(1))
            text = runtime.new_bytes(b, size)
            runtime.move(b, runtime.payload(b, text), first, size)
        elif output.windows:
            text = _windows_arguments(runtime, function, b)
        else:
            path = runtime.bytes_data(b"/proc/self/cmdline")
            descriptor = output.open(b, path, "input")
            block = runtime.new_bytes(b, word(ARGUMENTS))
            size = output.read(b, descriptor, runtime.payload(b, block), word(ARGUMENTS))
            size = b.select(b.icmp_signed("<", size, word(0)), word(0), size)
            output.close(b, descriptor)
            text = runtime.new_bytes(b, size)
            runtime.move(b, runtime.payload(b, text), runtime.payload(b, block), size)
            runtime.release(b, block)
        b.ret(text)
    return builder.call(runtime.helper("arguments", I64, [], emit), [])


@operation("close", "i", "i")
def _close(runtime, builder, descriptor):
    runtime.output.close(builder, _descriptor(runtime, builder, descriptor))
    return word(1)


@operation("exit", "i", "i")
def _exit(runtime, builder, status):
    """Never returns. Its result only gives the term a value."""
    def emit(function, b):
        status, = function.args
        runtime.output.exit(b, b.trunc(status, I32))
    builder.call(runtime.helper("exit_with", ir.VoidType(), [I64], emit), [runtime.native(builder, status)])
    return word(1)


@operation("write_integer", "i", "i")
def _write_integer(runtime, builder, value):
    builder.call(runtime.output.integer_helper(),
                 [ir.Constant(I32, 1), runtime.native(builder, value), ir.Constant(I1, 1)])
    return word(1)


# Floating point.

def _float_operation(name, method):
    @operation(name, "bb")
    def emit(runtime, builder, left, right):
        return runtime.float_box(builder, getattr(builder, method)(runtime.float_value(builder, left),
                                                                   runtime.float_value(builder, right)))


for _name, _method in (("float_add", "fadd"), ("float_subtract", "fsub"), ("float_multiply", "fmul"),
                       ("float_divide", "fdiv")):
    _float_operation(_name, _method)


def _float_compare(name, symbol):
    @condition(name, "bb")
    def emit(runtime, builder, left, right):
        return builder.fcmp_ordered(symbol, runtime.float_value(builder, left), runtime.float_value(builder, right))


for _name, _symbol in (("float_equal", "=="), ("float_less", "<"), ("float_less_equal", "<=")):
    _float_compare(_name, _symbol)


@operation("float_of_integer", "i")
def _float_of_integer(runtime, builder, value):
    return runtime.float_box(builder, builder.sitofp(runtime.native(builder, value), ir.DoubleType()))


@operation("integer_of_float", "b", "i")
def _integer_of_float(runtime, builder, value):
    """Toward zero. The value must fit."""
    return runtime.integer(builder, builder.fptosi(runtime.float_value(builder, value), I64))


@operation("float_single", "b")
def _float_single(runtime, builder, value):
    """The nearest number of 32 bits, as a float of 64 bits."""
    single = builder.fptrunc(runtime.float_value(builder, value), ir.FloatType())
    return runtime.float_box(builder, builder.fpext(single, ir.DoubleType()))



LIBRARY = {name: len(stdlib_bindings.provider(name).arguments) for name in (
    "exp", "log", "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh", "asinh", "acosh",
    "atanh", "log1p", "expm1", "cbrt", "log2", "log10", "pow", "atan2", "fmod",
)}


def _float_library(name, count):
    @operation("float_" + name, "b" * count)
    def emit(runtime, builder, *values):
        arguments = [runtime.float_value(builder, item) for item in values]
        return runtime.float_box(builder, stdlib_bindings.call(runtime.module, builder, name, arguments))


def _float_instruction(name, instruction, change=lambda builder, value: value):
    @operation("float_" + name, "b")
    def emit(runtime, builder, value):
        """An instruction of the machine, in a function of its own: its caller may end in a required tail call."""
        double = ir.DoubleType()

        def body(function, b):
            found = stdlib_bindings.unary_instruction(runtime.module, b, instruction, change(b, function.args[0]))
            b.ret(change(b, found))
        helper = runtime.helper("float_" + name, double, [double], body)
        return runtime.float_box(builder, builder.call(helper, [runtime.float_value(builder, value)]))


_float_instruction("sqrt", "sqrt")
_float_instruction("floor", "floor")
_float_instruction("ceil", "floor", lambda builder, value: builder.fneg(value))


for _name, _count in LIBRARY.items():
    _float_library(_name, _count)


@operation("special_payload", "b", "i")
def _special_payload(runtime, builder, value):
    return runtime.integer(builder, builder.lshr(value, word(8)))


@operation("special_kind", "b", "i")
def _special_kind(runtime, builder, value):
    """The kind of a special constant, or -1."""
    special = builder.icmp_unsigned("==", builder.and_(value, word(3)), word(2))
    kind = builder.lshr(builder.and_(value, word(255)), word(2))
    return runtime.integer(builder, builder.select(special, kind, word(-1)))


def _make_special(kind):
    @operation("special_" + str(kind), "i")
    def emit(runtime, builder, payload):
        return builder.or_(builder.shl(runtime.native(builder, payload), word(8)), word(special_word(kind, 0)))


for _kind in range(8):
    _make_special(_kind)
