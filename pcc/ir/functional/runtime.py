"""Values, objects and calls of unknown functions, as helpers in the module.

A value is one word. With its lowest bit set it is an integer. With the two
lowest bits `10` it is a special constant. Otherwise it is a handle of the
managed contract (pcc/ir/managed.py), and never null. So only the words with
both low bits clear are cloned and dropped.

A field takes one payload word and one traced slot of its object. A constant
is stored in the word. A handle is stored in the slot, and the word is zero.
"""
import struct

from pcc.frontends.platform_output import PlatformOutput
from pcc.ir.compat import ir
from pcc.ir.managed import (
    DESCRIPTOR_VERSION, HEADER_BYTES, I1, I8, I32, I64, NULL, POINTER, ManagedRuntime, word,
)

# Tags below zero belong to this layer.
FUNCTION, TEXT, FLOAT, ARRAY, DELAYED, PARTIAL, WIDE = -1, -2, -3, -4, -5, -6, -7
TAG_WORD, FIELDS_WORD, RAW_WORD = HEADER_BYTES, HEADER_BYTES + 8, HEADER_BYTES + 16
FAILURES = {"allocation": b"pcc: out of memory\n\0"}
# States of a delayed value, in its second raw word.
WAITING, RUNNING, READY, FAILED = 0, 1, 2, 3


def integer_word(value):
    return ((value & ((1 << 63) - 1)) << 1 | 1) - (1 << 64 if value & 1 << 62 else 0)


def special_word(kind, payload):
    return payload << 8 | kind << 2 | 2


class FunctionalRuntime(ManagedRuntime):
    def __init__(self, module, prefix, program, registers, raises=False):
        super().__init__(module, prefix, FAILURES)
        self.raises = raises  # Whether a function of the program can return a raised value.
        self.raised = None
        self.program = program
        self.registers = registers
        self.descriptors = {}
        self.texts = {}
        self.output = PlatformOutput(module, prefix + "out", None)

    # Words ---------------------------------------------------------------

    def pointer(self, builder, value):
        return builder.inttoptr(value, POINTER)

    def is_managed(self, builder, value):
        return builder.icmp_unsigned("==", builder.and_(value, word(3)), word(0))

    def integer(self, builder, value):
        """The word of a native signed integer."""
        return builder.or_(builder.shl(value, word(1)), word(1))

    def native(self, builder, value):
        return builder.ashr(value, word(1))

    def when(self, function, builder, condition):
        """Continue in a block that runs only on `condition`; give the other one."""
        inside, outside = function.append_basic_block("when"), function.append_basic_block("otherwise")
        builder.cbranch(condition, inside, outside)
        builder.position_at_end(inside)
        return outside

    def release(self, builder, value):
        """Drop an owned value."""
        def emit(function, b):
            value, = function.args
            constant = self.when(function, b, self.is_managed(b, value))
            self.drop(b, self.pointer(b, value))
            b.ret_void()
            b.position_at_end(constant)
            b.ret_void()
        builder.call(self.helper("release", ir.VoidType(), [I64], emit), [value])

    def copy(self, builder, value):
        """A second owned value."""
        def emit(function, b):
            value, = function.args
            constant = self.when(function, b, self.is_managed(b, value))
            b.ret(b.ptrtoint(self.clone(b, self.pointer(b, value)), I64))
            b.position_at_end(constant)
            b.ret(value)
        return builder.call(self.helper("copy", I64, [I64], emit), [value])

    # Objects -------------------------------------------------------------

    def descriptor_of(self, tag, raw, fields, element=0, element_slots=0):
        """`raw` payload words that hold no value precede the words of `fields`."""
        key = (tag, raw, fields, element, element_slots)
        if key not in self.descriptors:
            shape = ir.ArrayType(I64, RAW_WORD // 8 + 1)
            words = (DESCRIPTOR_VERSION, 8 * (raw + fields), element, 8, fields, element_slots, tag, fields, raw)
            self.descriptors[key] = self.constant(self.prefix + "type_" + str(len(self.descriptors)), shape,
                                                  ir.Constant(shape, [word(item) for item in words]))
        return self.descriptors[key]

    def tag_of(self, builder, value):
        return self.descriptor_word(builder, self.pointer(builder, value), TAG_WORD)

    def words(self, builder, handle):
        return builder.bitcast(self.payload(builder, handle), I64.as_pointer())

    def raw_word(self, builder, value, index):
        return builder.load(builder.gep(self.words(builder, self.pointer(builder, value)), [word(index)]))

    def make(self, builder, tag, values, raw=()):
        """A new object that takes over `values`; `raw` words come first."""
        handle = self.allocate(builder, self.descriptor_of(tag, len(raw), len(values)), word(0))
        if raw:
            payload = self.words(builder, handle)
            for index, value in enumerate(raw):
                builder.store(value, builder.gep(payload, [word(index)]))
        for index, value in enumerate(values):
            self.initialize(builder, handle, word(len(raw) + index), word(index), value)
        return builder.ptrtoint(handle, I64)

    def initialize(self, builder, handle, position, slot, value):
        """Store into a field that is still zero."""
        def emit(function, b):
            handle, position, slot, value = function.args
            constant = self.when(function, b, self.is_managed(b, value))
            child = self.pointer(b, value)
            self.store_reference(b, handle, slot, child)
            self.drop(b, child)
            b.ret_void()
            b.position_at_end(constant)
            b.store(value, b.gep(self.words(b, handle), [position]))
            b.ret_void()
        builder.call(self.helper("initialize", ir.VoidType(), [POINTER, I64, I64, I64], emit),
                     [handle, position, slot, value])

    def assign(self, builder, handle, position, slot, value):
        """Replace a field. The old value is dropped last, by the runtime."""
        def emit(function, b):
            handle, position, slot, value = function.args
            constant = self.when(function, b, self.is_managed(b, value))
            child = self.pointer(b, value)
            b.store(word(0), b.gep(self.words(b, handle), [position]))
            self.store_reference(b, handle, slot, child)
            self.drop(b, child)
            b.ret_void()
            b.position_at_end(constant)
            b.store(value, b.gep(self.words(b, handle), [position]))
            self.store_reference(b, handle, slot, NULL)
            b.ret_void()
        builder.call(self.helper("assign", ir.VoidType(), [POINTER, I64, I64, I64], emit),
                     [handle, position, slot, value])

    def fetch(self, builder, handle, position, slot):
        """An owned copy of a field."""
        def emit(function, b):
            handle, position, slot = function.args
            value = b.load(b.gep(self.words(b, handle), [position]))
            constant = self.when(function, b, b.icmp_unsigned("==", value, word(0)))
            b.ret(b.ptrtoint(self.load_reference(b, handle, slot), I64))
            b.position_at_end(constant)
            b.ret(value)
        return builder.call(self.helper("fetch", I64, [POINTER, I64, I64], emit), [handle, position, slot])

    def field(self, builder, value, index, raw=0):
        return self.fetch(builder, self.pointer(builder, value), word(raw + index), word(index))

    def new_array(self, builder, count, value):
        """`count` elements, each a copy of `value`, which is consumed."""
        def emit(function, b):
            count, value = function.args
            handle = self.allocate(b, self.descriptor_of(ARRAY, 0, 0, 8, 1), count)
            check, body, done = (function.append_basic_block(name) for name in ("check", "fill", "done"))
            entry = b.block
            b.branch(check)
            b.position_at_end(check)
            index = b.phi(I64)
            index.add_incoming(word(0), entry)
            b.cbranch(b.icmp_unsigned("<", index, count), body, done)
            b.position_at_end(body)
            self.initialize(b, handle, index, index, self.copy(b, value))
            index.add_incoming(b.add(index, word(1)), b.block)
            b.branch(check)
            b.position_at_end(done)
            self.release(b, value)
            b.ret(b.ptrtoint(handle, I64))
        return builder.call(self.helper("new_array", I64, [I64, I64], emit), [count, value])

    def length(self, builder, value):
        return self.element_count(builder, self.pointer(builder, value))

    # Bytes ---------------------------------------------------------------

    def new_bytes(self, builder, count):
        return self.allocate(builder, self.descriptor_of(TEXT, 0, 0, 1), count)

    def bytes_data(self, data):
        if data not in self.texts:
            shape = ir.ArrayType(I8, len(data) + 1)
            self.texts[data] = self.constant(self.prefix + "text_" + str(len(self.texts)), shape,
                                             ir.Constant(shape, bytearray(data + b"\0")))
        return self.texts[data].bitcast(POINTER)

    def text(self, builder, data):
        def emit(function, b):
            source, count = function.args
            handle = self.new_bytes(b, count)
            self.move(b, self.payload(b, handle), source, count)
            b.ret(b.ptrtoint(handle, I64))
        return builder.call(self.helper("text", I64, [POINTER, I64], emit), [self.bytes_data(data), word(len(data))])

    def write_text(self, builder, descriptor, value):
        """Borrows the text."""
        handle = self.pointer(builder, value)
        builder.call(self.output.write_helper(), [ir.Constant(I32, descriptor), self.payload(builder, handle),
                                                  self.element_count(builder, handle)])

    def float_box(self, builder, value):
        handle = self.allocate(builder, self.descriptor_of(FLOAT, 1, 0), word(0))
        builder.store(value, builder.bitcast(self.payload(builder, handle), ir.DoubleType().as_pointer()))
        return builder.ptrtoint(handle, I64)

    def float_value(self, builder, value):
        payload = self.payload(builder, self.pointer(builder, value))
        return builder.load(builder.bitcast(payload, ir.DoubleType().as_pointer()))

    def float_constant(self, builder, value):
        bits, = struct.unpack("<q", struct.pack("<d", value))
        return self.float_box(builder, builder.bitcast(word(bits), ir.DoubleType()))

    # Ends ----------------------------------------------------------------

    def leave(self, builder, status):
        """End the process. Output is not buffered, so nothing is lost."""
        def emit(function, b):
            self.output._exit(b, status)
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

    def closure(self, builder, code, arity, captures, delayed):
        pointer = builder.ptrtoint(code, I64)
        return self.make(builder, DELAYED if delayed else FUNCTION, captures,
                         (pointer, word(WAITING if delayed else arity)))

    def enter(self, builder, closure, arguments):
        code = builder.inttoptr(self.raw_word(builder, closure, 0), self.code_type(len(arguments)).as_pointer())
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
            b.cbranch(self.is_managed(b, closure), managed, wrong)
            b.position_at_end(managed)
            tag = self.tag_of(b, closure)
            known, other = function.append_basic_block("function"), function.append_basic_block("other")
            b.cbranch(b.icmp_signed("==", tag, word(FUNCTION)), known, other)
            b.position_at_end(known)
            arity = self.raw_word(b, closure, 1)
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
            b.cbranch(self.is_managed(b, closure), managed, not_callable)
            b.position_at_end(managed)
            b.cbranch(b.icmp_signed("==", self.tag_of(b, closure), word(FUNCTION)), known, not_callable)
            b.position_at_end(known)
            choice = b.switch(self.raw_word(b, closure, 1), too_many)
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
        for test in (lambda: self.is_managed(builder, value),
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
            code = builder.inttoptr(self.raw_word(builder, closure, 0), self.code_type(taken).as_pointer())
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
            settled = self.when(function, b, self.is_managed(b, value))
            finished = self.when(function, b, b.icmp_signed("==", self.tag_of(b, value), word(DELAYED)))
            state = self.raw_word(b, value, 1)
            waiting, running, ready = (function.append_basic_block(name) for name in ("waiting", "running", "ready"))
            choice = b.switch(state, running)
            choice.add_case(word(WAITING), waiting)
            choice.add_case(word(READY), ready)
            b.position_at_end(running)
            self.stop(b, self.program.loop_message, self.program.failure_status)
            b.position_at_end(ready)
            result = self.field(b, value, 0, 2)
            self.release(b, value)
            b.ret(result)
            b.position_at_end(waiting)
            handle = self.pointer(b, value)
            state_at = b.gep(self.words(b, handle), [word(1)])
            b.store(word(RUNNING), state_at)
            code = b.inttoptr(self.raw_word(b, value, 0), self.code_type(0).as_pointer())
            result = b.call(code, [self.copy(b, value)])
            if self.raises:
                failed = function.append_basic_block("failed")
                evaluated = self.when(function, b, b.icmp_unsigned("!=", result, word(0)))
                result = b.call(function, [result])
                fine = self.when(function, b, b.icmp_unsigned("==", result, word(0)))
                b.branch(failed)
                b.position_at_end(evaluated)
                b.branch(failed)
                b.position_at_end(failed)
                error = self.take_raised(b)
                self.settle(b, handle, error, FAILED)
                self.release(b, value)
                self.store_raised(b, error)
                b.ret(word(0))
                again = function.append_basic_block("again")
                choice.add_case(word(FAILED), again)
                b.position_at_end(again)
                self.store_raised(b, self.field(b, value, 0, 2))
                self.release(b, value)
                b.ret(word(0))
                b.position_at_end(fine)
            else:
                result = b.call(function, [result])
            self.settle(b, handle, result, READY)
            self.release(b, value)
            b.ret(result)
            for block in (settled, finished):
                b.position_at_end(block)
                b.ret(value)
        return self.helper("force", I64, [I64], emit)

    def settle(self, builder, handle, result, state):
        """Keep the result in the first field and give the other fields back."""
        def emit(function, b):
            handle, result, state = function.args
            count = self.descriptor_word(b, handle, FIELDS_WORD)
            check, body, done = (function.append_basic_block(name) for name in ("check", "clear", "done"))
            entry = b.block
            b.branch(check)
            b.position_at_end(check)
            index = b.phi(I64)
            index.add_incoming(word(1), entry)
            b.cbranch(b.icmp_signed("<", index, count), body, done)
            b.position_at_end(body)
            self.assign(b, handle, b.add(index, word(2)), index, word(1))
            index.add_incoming(b.add(index, word(1)), b.block)
            b.branch(check)
            b.position_at_end(done)
            b.store(state, b.gep(self.words(b, handle), [word(1)]))
            self.assign(b, handle, word(2), word(0), self.copy(b, result))
            b.ret_void()
        builder.call(self.helper("settle", ir.VoidType(), [POINTER, I64, I64], emit), [handle, result, word(state)])
