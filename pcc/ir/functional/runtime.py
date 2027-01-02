"""Values, objects and calls of unknown functions, as helpers in the module.

A value is one word. With its lowest bit set it is an integer. With the two
lowest bits `10` it is a special constant. Otherwise it is the address of an
object (pcc/ir/objects.py), and never null. So only the words with both low
bits clear are counted. A field is a slot of its object and holds a value.

The descriptor of a closure holds its code and the number of its parameters,
so the object has only the captured values. A delayed value changes its
descriptor: while it runs it shows no slots, because its code has taken them,
and then it shows one, for the result.
"""
import struct

from pcc.frontends.platform_output import PlatformOutput
from pcc.ir.compat import ir
from pcc.ir.managed import I8, I32, I64, POINTER, word
from pcc.ir.objects import COUNT, DESCRIPTOR, ELEMENTS, FIRST, OWN, TAG, CountedObjects

# Tags below zero belong to this layer. The last four are the states of a delayed value.
FUNCTION, TEXT, FLOAT, ARRAY, PARTIAL, WIDE = -1, -2, -3, -4, -6, -7
DELAYED, RUNNING, READY, FAILED = -8, -9, -10, -11
CODE, ARITY = OWN, OWN + 1  # Words of the descriptor of a function.
STATES = OWN + 1            # Of a delayed value: the address of its next three descriptors.
STATE_WORDS = OWN
FAILURES = {"allocation": b"pcc: out of memory\n\0"}


def integer_word(value):
    return ((value & ((1 << 63) - 1)) << 1 | 1) - (1 << 64 if value & 1 << 62 else 0)


def special_word(kind, payload):
    return payload << 8 | kind << 2 | 2


class FunctionalRuntime(CountedObjects):
    def __init__(self, module, prefix, program, registers, raises=False):
        super().__init__(module, prefix, FAILURES)
        self.raises = raises  # Whether a function of the program can return a raised value.
        self.raised = None
        self.program = program
        self.registers = registers
        self.texts = {}
        self.shared = {}  # constants that every use shares
        self.states = {}
        self.output = PlatformOutput(module, prefix + "out", None)

    # Words ---------------------------------------------------------------

    def integer(self, builder, value):
        """The word of a native signed integer."""
        return builder.or_(builder.shl(value, word(1)), word(1))

    def native(self, builder, value):
        return builder.ashr(value, word(1))

    # Objects -------------------------------------------------------------

    def tag_of(self, builder, value):
        return self.described(builder, value, TAG)

    def raw_word(self, builder, value, index):
        return self.read(builder, value, FIRST + index)

    def make(self, builder, tag, values, raw=()):
        """A new object that takes over `values`; `raw` words come first."""
        made = self.fixed(builder, tag, len(raw), len(values))
        for index, value in enumerate((*raw, *values)):
            self.write(builder, made, FIRST + index, value)
        return made

    def assign(self, builder, target, index, value):
        """Replace a field, given its number among all words. The old value is released last."""
        place = self.place(builder, target, builder.add(index, word(FIRST)))
        old = builder.load(place)
        builder.store(value, place)
        self.release(builder, old)

    def fetch(self, builder, target, index):
        """An owned copy of a field, given its number among all words."""
        value = self.read(builder, target, FIRST + index if isinstance(index, int) else builder.add(index, word(FIRST)))
        self.retain(builder, value)
        return value

    def field(self, builder, value, index, raw=0):
        return self.fetch(builder, value, raw + index)

    def replace_fields(self, builder, target, at, count, source, start=None):
        """Assign a checked range of slots. Both inputs stay borrowed throughout.

        A copy retains the old source field before replacing a destination.
        A fill retains its single value once for each new owner. Neither forces
        a delayed value or moves reference slots through a byte pointer.
        """
        copy = start is not None

        def emit(function, b):
            dst, offset, size, src = function.args[:4]
            if copy:
                first = function.args[4]
                backward = b.and_(b.icmp_unsigned("==", dst, src), b.icmp_unsigned(">", offset, first))
            check, body, done = (function.append_basic_block(name) for name in ("check", "assign", "done"))
            entry = b.block
            b.branch(check)
            b.position_at_end(check)
            i = b.phi(I64)
            i.add_incoming(word(0), entry)
            b.cbranch(b.icmp_signed("<", i, size), body, done)
            b.position_at_end(body)
            if copy:
                k = b.select(backward, b.sub(b.sub(size, word(1)), i), i)
                item = self.fetch(b, src, b.add(first, k))
            else:
                k, item = i, src
                self.retain(b, item)
            self.assign(b, dst, b.add(offset, k), item)
            i.add_incoming(b.add(i, word(1)), b.block)
            b.branch(check)
            b.position_at_end(done)
            b.ret(word(1))

        args = [target, at, count, source]
        if copy:
            args.append(start)
        name = "copy_fields" if copy else "fill_fields"
        return builder.call(self.helper(name, I64, [I64] * len(args), emit), args)

    def new_array(self, builder, count, value):
        """`count` elements, each a copy of `value`, which is consumed."""
        def emit(function, b):
            count, value = function.args
            made = self.obtain(b, self.describe(b, ARRAY, 0, 0, 8, 1), count)
            check, body, done = (function.append_basic_block(name) for name in ("check", "fill", "done"))
            entry = b.block
            b.branch(check)
            b.position_at_end(check)
            index = b.phi(I64)
            index.add_incoming(word(0), entry)
            b.cbranch(b.icmp_unsigned("<", index, count), body, done)
            b.position_at_end(body)
            self.retain(b, value)
            self.write(b, made, b.add(index, word(FIRST)), value)
            index.add_incoming(b.add(index, word(1)), b.block)
            b.branch(check)
            b.position_at_end(done)
            self.release(b, value)
            b.ret(made)
        return builder.call(self.helper("new_array", I64, [I64, I64], emit), [count, value])

    def length(self, builder, value):
        return self.read(builder, value, ELEMENTS)

    # Bytes ---------------------------------------------------------------

    def new_bytes(self, builder, count):
        return self.obtain(builder, self.describe(builder, TEXT, 0, 0, 1), count)

    def payload(self, builder, value):
        """The address of the first byte after the header."""
        return builder.inttoptr(builder.add(value, word(8 * FIRST)), POINTER)

    def bytes_data(self, data):
        if data not in self.texts:
            shape = ir.ArrayType(I8, len(data) + 1)
            self.texts[data] = self.constant(self.prefix + "text_" + str(len(self.texts)), shape,
                                             ir.Constant(shape, bytearray(data + b"\0")))
        return self.texts[data].bitcast(POINTER)

    def text(self, builder, data):
        """A constant text."""
        if ("text", data) not in self.shared:
            self.shared["text", data] = self.constant_object(
                self.descriptor(TEXT, 0, 0, 1), elements=len(data), data=data + b"\0")
        return self.shared_value(builder, "text", data)

    def shared_value(self, builder, *key):
        value = builder.ptrtoint(self.shared[key], I64)
        self.retain(builder, value)
        return value

    def write_text(self, builder, descriptor, value):
        """Borrows the text."""
        builder.call(self.output.write_helper(), [ir.Constant(I32, descriptor), self.payload(builder, value),
                                                  self.length(builder, value)])

    def float_box(self, builder, value):
        made = self.fixed(builder, FLOAT, 1, 0)
        builder.store(value, builder.bitcast(self.payload(builder, made), ir.DoubleType().as_pointer()))
        return made

    def float_value(self, builder, value):
        return builder.load(builder.bitcast(self.payload(builder, value), ir.DoubleType().as_pointer()))

    def float_constant(self, builder, value):
        bits, = struct.unpack("<q", struct.pack("<d", value))
        if ("float", bits) not in self.shared:
            self.shared["float", bits] = self.constant_object(self.descriptor(FLOAT, 1, 0), (bits,))
        return self.shared_value(builder, "float", bits)

    # Ends ----------------------------------------------------------------

    def leave(self, builder, status):
        """End the process. Output is not buffered, so nothing is lost."""
        def emit(function, b):
            self.output.exit(b, status)
        builder.call(self.helper("exit_" + str(status), ir.VoidType(), [], emit), [])
        builder.unreachable()

    def stop(self, builder, message, status):
        builder.call(self.output.write_helper(), [ir.Constant(I32, 2), self.bytes_data(message), word(len(message))])
        self.leave(builder, status)

    # Raised values -------------------------------------------------------

    def raised_storage(self):
        """The value on its way to a handler. Only one thread runs a program of this layer."""
        if self.raised is None:
            self.raised = self.constant(self.prefix + "raised", I64, word(1), writable=True)
        return self.raised

    def store_raised(self, builder, value):
        builder.store(value, self.raised_storage())

    def take_raised(self, builder):
        value = builder.load(self.raised_storage())
        builder.store(word(1), self.raised_storage())
        return value

    def pass_raised(self, function, builder, result, *owned):
        """Return at once when `result` is a raised value, after dropping what is owned."""
        if self.raises:
            outside = self.when(function, builder, builder.icmp_unsigned("==", result, word(0)))
            for value in owned:
                self.release(builder, value)
            builder.ret(word(0))
            builder.position_at_end(outside)
        return result

    # Functions -----------------------------------------------------------

    def code_type(self, count):
        """A closure's code takes the closure and `count` arguments, and owns all of them."""
        return ir.FunctionType(I64, [I64] * (count + 1))

    def closure(self, builder, code, arity, captures):
        if not captures:
            if ("function", code.name) not in self.shared:
                self.shared["function", code.name] = self.constant_object(
                    self.descriptor(FUNCTION, 0, 0, own=(code, arity)))
            return self.shared_value(builder, "function", code.name)
        descriptor = self.descriptor(FUNCTION, 0, len(captures), own=(code, arity))
        return self.filled(builder, descriptor, captures)

    def delayed(self, builder, code, captures):
        """A value that `code` computes from the captured ones, which it takes out of the object."""
        captures = captures or [word(1)]  # The first field takes the result.
        size = len(captures)
        if size not in self.states:
            prefix = 8 * (FIRST + size)
            self.states[size] = self.static("states_" + str(size), (
                *self.description(RUNNING, prefix, 0, 0), *self.description(READY, prefix, 0, 1),
                *self.description(FAILED, prefix, 0, 1)))
        return self.filled(builder, self.descriptor(DELAYED, 0, size, own=(code, self.states[size])), captures)

    def filled(self, builder, descriptor, values):
        made = self.shaped(builder, descriptor, len(values))
        for index, value in enumerate(values):
            self.write(builder, made, FIRST + index, value)
        return made

    def enter(self, builder, closure, arguments):
        code = builder.inttoptr(self.described(builder, closure, CODE), self.code_type(len(arguments)).as_pointer())
        builder.ret_tail_call(code, [closure, *arguments])

    def apply(self, count, arity=0):
        """Call an unknown function with `count` arguments; everything is consumed.

        With `arity` the last argument holds the rest of that many.
        """
        arity_of_call = arity or count

        def emit(function, b):
            closure, *arguments = function.args
            wrong = function.append_basic_block("not_callable")
            managed = function.append_basic_block("managed")
            b.cbranch(self.is_reference(b, closure), managed, wrong)
            b.position_at_end(managed)
            tag = self.tag_of(b, closure)
            known, other = function.append_basic_block("function"), function.append_basic_block("other")
            b.cbranch(b.icmp_signed("==", tag, word(FUNCTION)), known, other)
            b.position_at_end(known)
            arity = self.described(b, closure, ARITY)
            exact, differs = function.append_basic_block("exact"), function.append_basic_block("differs")
            b.cbranch(b.icmp_signed("==", arity, word(arity_of_call)), exact, differs)
            b.position_at_end(exact)
            self.enter(b, closure, arguments)
            b.position_at_end(differs)
            if self.program.curried:
                self.apply_differently(function, b, closure, arguments, arity)
            else:
                self.collect_rest(function, b, closure, arguments, arity, arity_of_call)
            b.position_at_end(other)
            if self.program.curried:
                partial = function.append_basic_block("partial")
                b.cbranch(b.icmp_signed("==", tag, word(PARTIAL)), partial, wrong)
                b.position_at_end(partial)
                self.apply_partial(function, b, closure, arguments)
            else:
                b.branch(wrong)
            b.position_at_end(wrong)
            self.stop(b, self.program.call_message, self.program.failure_status)
        return self.helper("apply_" + str(arity_of_call), I64, [I64] * (count + 1), emit)

    def collect_rest(self, function, builder, closure, arguments, arity, total):
        """The function takes a list of its last arguments, or the count is wrong."""
        if total > len(arguments):
            *arguments, pack = arguments
            fixed = len(arguments)
            values = [*arguments, *(self.field(builder, pack, index) for index in range(total - fixed))]
            borrowed = pack
        else:
            values, borrowed = arguments, None
        wrong = function.append_basic_block("wrong_count")
        choice = builder.switch(arity, wrong)
        for required in range(min(total, self.registers - 2) + 1):
            block = function.append_basic_block("rest_after_" + str(required))
            choice.add_case(word(-required - 1), block)
            builder.position_at_end(block)
            result = self.empty_list()
            for value in reversed(values[required:]):
                result = self.make(builder, self.program.pair, (value, result))
            if borrowed is not None:
                self.release(builder, borrowed)
            self.enter(builder, closure, (*values[:required], result))
        builder.position_at_end(wrong)
        self.stop(builder, self.program.arity_message, self.program.failure_status)

    def empty_list(self):
        empty = self.program.empty
        return word(integer_word(empty.value) if hasattr(empty, "value") else special_word(empty.kind, empty.payload))

    def spread(self):
        """Call a function with the elements of a list. Consumes both."""
        def emit(function, b):
            closure, rest = function.args
            names = ("managed", "function", "wrong_count", "not_callable", "too_many")
            managed, known, wrong, not_callable, too_many = (function.append_basic_block(name) for name in names)
            b.cbranch(self.is_reference(b, closure), managed, not_callable)
            b.position_at_end(managed)
            b.cbranch(b.icmp_signed("==", self.tag_of(b, closure), word(FUNCTION)), known, not_callable)
            b.position_at_end(known)
            choice = b.switch(self.described(b, closure, ARITY), too_many)
            limit = self.registers - 1
            for arity in (*range(-limit, 0), *range(limit + 1)):
                block = function.append_basic_block("arity")
                choice.add_case(word(arity), block)
                b.position_at_end(block)
                values, left = [], rest
                for _ in range(-arity - 1 if arity < 0 else arity):
                    self.require_pair(function, b, left, wrong)
                    values.append(self.field(b, left, 0))
                    following = self.field(b, left, 1)
                    self.release(b, left)
                    left = following
                if arity < 0:
                    self.enter(b, closure, (*values, left))
                    continue
                finished = function.append_basic_block("finished")
                b.cbranch(b.icmp_unsigned("==", left, self.empty_list()), finished, wrong)
                b.position_at_end(finished)
                self.enter(b, closure, values)
            for block, message in ((wrong, self.program.arity_message), (not_callable, self.program.call_message),
                                   (too_many, b"pcc: a list cannot give so many separate arguments yet\n")):
                b.position_at_end(block)
                self.stop(b, message, self.program.failure_status)
        return self.helper("spread", I64, [I64, I64], emit)

    def require_pair(self, function, builder, value, wrong):
        for test in (lambda: self.is_reference(builder, value),
                     lambda: builder.icmp_signed("==", self.tag_of(builder, value), word(self.program.pair))):
            block = function.append_basic_block("pair")
            builder.cbranch(test(), block, wrong)
            builder.position_at_end(block)

    def apply_differently(self, function, builder, closure, arguments, arity):
        """More arguments than parameters: apply the result. Fewer: keep them."""
        count = len(arguments)
        fewer = function.append_basic_block("fewer")
        choice = builder.switch(arity, fewer)
        for taken in range(1, count):
            block = function.append_basic_block("take_" + str(taken))
            choice.add_case(word(taken), block)
            builder.position_at_end(block)
            code = builder.inttoptr(self.described(builder, closure, CODE), self.code_type(taken).as_pointer())
            result = self.pass_raised(function, builder, builder.call(code, [closure, *arguments[:taken]]),
                                      *arguments[taken:])
            builder.ret_tail_call(self.apply(count - taken), [result, *arguments[taken:]])
        builder.position_at_end(fewer)
        missing = builder.sub(arity, word(count))
        builder.ret(self.make(builder, PARTIAL, (closure, *arguments), (word(count), missing)))

    def apply_partial(self, function, builder, closure, arguments):
        """A partial application holds its function and `held` arguments."""
        count, limit = len(arguments), self.registers - 1
        held, missing = self.raw_word(builder, closure, 0), self.raw_word(builder, closure, 1)
        enough, fewer = function.append_basic_block("enough"), function.append_basic_block("still_fewer")
        builder.cbranch(builder.icmp_signed("<=", missing, word(count)), enough, fewer)
        builder.position_at_end(fewer)
        rest = builder.sub(missing, word(count))
        builder.ret(self.make(builder, PARTIAL, (closure, *arguments), (word(count), rest)))
        builder.position_at_end(enough)
        impossible = function.append_basic_block("impossible")
        choice = builder.switch(held, impossible)
        for size in range(1, limit):
            block = function.append_basic_block("held_" + str(size))
            choice.add_case(word(size), block)
            builder.position_at_end(block)
            values = [self.field(builder, closure, index, 2) for index in range(size + 1)]
            self.release(builder, closure)
            # Only as many new arguments as still fit beside the held ones.
            room = min(count, limit - size)
            if room == count:
                builder.ret_tail_call(self.apply(size + count), [*values, *arguments])
                continue
            result = builder.call(self.apply(size + room), [*values, *arguments[:room]])
            self.pass_raised(function, builder, result, *arguments[room:])
            builder.ret_tail_call(self.apply(count - room), [result, *arguments[room:]])
        builder.position_at_end(impossible)
        builder.unreachable()

    # Delayed values ------------------------------------------------------

    def force(self, builder, value):
        return builder.call(self.force_function(), [value])

    def force_function(self):
        """The value itself, or the result of a delayed one. Consumes its argument."""
        def emit(function, b):
            value, = function.args
            settled = self.when(function, b, self.is_reference(b, value))
            descriptor = self.read(b, value, DESCRIPTOR)
            tag = self.read(b, descriptor, TAG)
            finished = self.when(function, b, b.icmp_signed("<=", tag, word(DELAYED)))
            b.ret_tail_call(self.resume_function(), [value])
            for block in (settled, finished):
                b.position_at_end(block)
                b.ret(value)
        return self.helper("force", I64, [I64], emit)

    def resume_function(self):
        """The result of a delayed value, which is computed at the first call."""
        def emit(function, b):
            value, = function.args
            descriptor = self.read(b, value, DESCRIPTOR)
            tag = self.read(b, descriptor, TAG)
            waiting, running, ready = (function.append_basic_block(name) for name in ("waiting", "running", "ready"))
            choice = b.switch(tag, running)
            choice.add_case(word(READY), ready)
            choice.add_case(word(DELAYED), waiting)
            b.position_at_end(running)
            self.stop(b, self.program.loop_message, self.program.failure_status)
            b.position_at_end(ready)
            result = self.read(b, value, FIRST)
            self.take(b, value, 1, True)
            b.ret(result)
            b.position_at_end(waiting)
            states = self.read(b, descriptor, STATES)
            self.write(b, value, DESCRIPTOR, states)
            code = b.inttoptr(self.read(b, descriptor, CODE), self.code_type(0).as_pointer())
            result = b.call(code, [value])
            if self.raises:
                failed = function.append_basic_block("failed")
                evaluated = self.when(function, b, b.icmp_unsigned("!=", result, word(0)))
                result = b.call(self.force_function(), [result])
                fine = self.when(function, b, b.icmp_unsigned("==", result, word(0)))
                b.branch(failed)
                b.position_at_end(evaluated)
                b.branch(failed)
                b.position_at_end(failed)
                error = self.take_raised(b)
                self.store_raised(b, error)
                self.settle(b, value, error, b.add(states, word(16 * STATE_WORDS)))
                b.ret(word(0))
                again = function.append_basic_block("again")
                choice.add_case(word(FAILED), again)
                b.position_at_end(again)
                error = self.read(b, value, FIRST)
                self.take(b, value, 1, True)
                self.store_raised(b, error)
                b.ret(word(0))
                b.position_at_end(fine)
            else:
                result = b.call(self.force_function(), [result])
            self.settle(b, value, result, b.add(states, word(8 * STATE_WORDS)))
            b.ret(result)
        return self.helper("resume", I64, [I64], emit)

    def settle(self, builder, value, result, state):
        """Keep a copy of the result for the other owners of a delayed value, and release it."""
        def emit(function, b):
            value, result, state = function.args
            count = self.read(b, value, COUNT)
            alone = self.when(function, b, b.icmp_unsigned("!=", count, word(1)))
            self.write(b, value, COUNT, b.sub(count, word(1)))
            self.write(b, value, FIRST, result)
            self.write(b, value, DESCRIPTOR, state)
            self.retain(b, result)
            b.ret_void()
            b.position_at_end(alone)
            self.discard(b, value)
            b.ret_void()
        builder.call(self.helper("settle", ir.VoidType(), [I64, I64, I64], emit), [value, result, state])
