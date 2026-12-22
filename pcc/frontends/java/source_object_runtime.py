"""Module data and helper functions of one native object compilation.

An object is one shared managed allocation: primitive fields in its payload,
reference fields in traced slots, superclass fields first. Its descriptor
starts with the six words the shared runtime reads; the words after them are
private to this frontend: run-time type id, array component id, class name and
virtual method table. No object header is added and nothing is registered with
the collector, so every collector that honors the shared contract works.

A Java reference is a handle of that contract; null is the null handle.
Allocation failure stays an explicit fatal boundary, as in the array lane.
"""
from dataclasses import dataclass

from pcc.frontends.platform_output import PlatformOutput
from pcc.ir.compat import ir

from .diagnostics import UnsupportedJava
from .managed_objects import PRIMITIVE_SIZES
from .source_object_project import method_key
from .source_object_types import OBJECT, STRING, erased, is_array, is_class
from .source_types import ArrayType, ClassType, descriptor


I1, I8, I16, I32, I64 = (ir.IntType(width) for width in (1, 8, 16, 32, 64))
POINTER = I8.as_pointer()
NULL = ir.Constant(POINTER, None)
DESCRIPTOR_VERSION = 1
HEADER_BYTES = 48
TYPE_WORD, COMPONENT_WORD, NAME_WORD, TABLE_WORD = (HEADER_BYTES + 8 * index for index in range(4))
NOT_ARRAY, PRIMITIVE_COMPONENT = -1, -2
FAILURES = {
    "allocation": b"pcc: Java allocation failed (OutOfMemoryError requires shared Java exception support)\n\0",
    "initialization": b"pcc: Java class initialization needs a registered carrier thread\n\0",
}


def word(value):
    return ir.Constant(I64, value)


def text_units(text):
    data = text.encode("utf-16-le", "surrogatepass")
    return tuple(data[index] | data[index + 1] << 8 for index in range(0, len(data), 2))


def class_name(dtype):
    """java.lang.Class.getName spelling of an erased type."""
    return (descriptor(dtype) if is_array(dtype) else dtype.class_name).replace("/", ".")


@dataclass(frozen=True)
class Layout:
    scalars: dict      # (owner, name) -> payload byte offset
    references: dict   # (owner, name) -> traced slot
    size: int
    alignment: int


class ObjectRuntime:
    def __init__(self, lowerer):
        self.lowerer = lowerer
        self.project = lowerer.project
        self.module = lowerer.module
        self.helpers = {}
        self.failure_texts = {}
        self.layouts = {}
        self.types = []          # erased types by run-time type id
        self.type_numbers = {}
        self.descriptors = {}    # type descriptor -> (global, erased type)
        self.selectors = []      # virtually called declarations by table index
        self.selector_numbers = {}
        self.entries = {}        # type descriptor -> {selector: function}
        self.dispatched = {}     # type descriptor -> selectors already bound
        self.literals = {}
        self.data = {}
        self.output = PlatformOutput(self.module, "__pcc_java_out", None)
        self.initializing = None

    # Shared runtime calls ------------------------------------------------

    def external(self, name, result, arguments):
        return self.lowerer.arrays.external(name, result, arguments)

    def constant(self, name, dtype, value, *, writable=False):
        storage = ir.GlobalVariable(self.module, dtype, name)
        storage.linkage = "private"
        storage.global_constant = not writable
        storage.initializer = value
        return storage

    def fatal(self, builder, reason):
        if reason not in self.failure_texts:
            text = FAILURES[reason]
            dtype = ir.ArrayType(I8, len(text))
            self.failure_texts[reason] = self.constant("__pcc_java_" + reason + "_failure", dtype,
                                                       ir.Constant(dtype, bytearray(text)))
        fatal = self.external("pcc_debug_fatal_py", ir.VoidType(), [POINTER])
        builder.call(fatal, [builder.bitcast(self.failure_texts[reason], POINTER)])
        builder.unreachable()

    def helper(self, name, result, arguments, emit):
        """An internal function emitted once, on its first use."""
        if name not in self.helpers:
            function = ir.Function(self.module, ir.FunctionType(result, arguments), "__pcc_java_" + name)
            function.linkage = "internal"
            self.helpers[name] = function
            emit(function, ir.IRBuilder(function.append_basic_block("entry")))
        return self.helpers[name]

    def require(self, function, builder, status, reason="allocation"):
        """Continue only when a runtime call returned status zero."""
        failed, ready = function.append_basic_block("failed"), function.append_basic_block("ready")
        builder.cbranch(builder.icmp_unsigned("!=", status, ir.Constant(I32, 0)), failed, ready)
        builder.position_at_end(failed)
        self.fatal(builder, reason)
        builder.position_at_end(ready)

    def owning_call(self, name, runtime, parameters):
        """A helper returning the handle that a runtime call stores."""
        def emit(function, builder):
            slot = builder.alloca(POINTER)
            builder.store(NULL, slot)
            call = self.external(runtime, I32, [*parameters, POINTER.as_pointer()])
            self.require(function, builder, builder.call(call, [*function.args, slot]))
            builder.ret(builder.load(slot))
        return self.helper(name, POINTER, parameters, emit)

    def allocate(self, builder, storage, count):
        function = self.owning_call("allocate", "pcc_rt_managed_alloc", [POINTER, I64])
        return builder.call(function, [builder.bitcast(storage, POINTER), count])

    def clone(self, builder, handle):
        return builder.call(self.owning_call("clone", "pcc_rt_managed_clone", [POINTER]), [handle])

    def load_reference(self, builder, handle, index):
        function = self.owning_call("reference_load", "pcc_rt_managed_ref_load", [POINTER, I64])
        return builder.call(function, [handle, index])

    def store_reference(self, builder, handle, index, value):
        def emit(function, inner):
            call = self.external("pcc_rt_managed_ref_store", I32, [POINTER, I64, POINTER])
            self.require(function, inner, inner.call(call, list(function.args)))
            inner.ret_void()
        function = self.helper("reference_store", ir.VoidType(), [POINTER, I64, POINTER], emit)
        builder.call(function, [handle, index, value])

    def drop(self, builder, handle):
        builder.call(self.external("pcc_rt_managed_drop", ir.VoidType(), [POINTER]), [handle])

    def payload(self, builder, handle):
        return builder.call(self.external("pcc_rt_managed_data", POINTER, [POINTER]), [handle])

    def element_count(self, builder, handle):
        return builder.call(self.external("pcc_rt_managed_element_count", I64, [POINTER]), [handle])

    def descriptor_word(self, builder, handle, offset, dtype=I64):
        storage = builder.call(self.external("pcc_rt_managed_descriptor", POINTER, [POINTER]), [handle])
        return builder.load(builder.bitcast(builder.gep(storage, [word(offset)]), dtype.as_pointer()))

    # Types ---------------------------------------------------------------

    def type_number(self, dtype):
        dtype = erased(dtype)
        key = descriptor(dtype)
        if key not in self.type_numbers:
            self.type_numbers[key] = len(self.types)
            self.types.append(dtype)
        return self.type_numbers[key]

    def layout(self, program):
        found = self.layouts.get(program.name)
        if found is not None:
            return found
        scalars, references, size, alignment = {}, {}, 0, 1
        if program.superclass is not None:
            parent = self.layout(self.project.program_of(program.superclass.class_name))
            scalars, references = dict(parent.scalars), dict(parent.references)
            size, alignment = parent.size, parent.alignment
        for field in program.fields:
            if "static" in field.modifiers:
                continue
            key = (program.name, field.token.text)
            if isinstance(field.dtype, str):
                width = PRIMITIVE_SIZES[field.dtype]
                size = (size + width - 1) // width * width
                scalars[key] = size
                size, alignment = size + width, max(alignment, width)
            else:
                references[key] = len(references)
        found = self.layouts[program.name] = Layout(scalars, references, size, alignment)
        return found

    def descriptor(self, dtype):
        """The descriptor global of an instantiated class or array type."""
        dtype = erased(dtype)
        key = descriptor(dtype)
        if key not in self.descriptors:
            storage = ir.GlobalVariable(self.module, ir.LiteralStructType(
                [ir.ArrayType(I64, 6), I64, I64, POINTER, POINTER]), "__pcc_java_type_" + str(self.type_number(dtype)))
            storage.linkage = "private"
            storage.global_constant = True
            self.descriptors[key] = (storage, dtype)
        return self.descriptors[key][0]

    def descriptor_words(self, dtype):
        if is_array(dtype):
            if isinstance(dtype, ArrayType):
                size = PRIMITIVE_SIZES[dtype.component]
                return (DESCRIPTOR_VERSION, 0, size, size, 0, 0), PRIMITIVE_COMPONENT
            return (DESCRIPTOR_VERSION, 0, 0, 1, 0, 1), self.type_number(dtype.component)
        layout = self.layout(self.project.program_of(dtype.class_name))
        return (DESCRIPTOR_VERSION, layout.size, 0, layout.alignment, len(layout.references), 0), NOT_ARRAY

    def selector(self, method):
        key = method_key(method)
        if key not in self.selector_numbers:
            self.selector_numbers[key] = len(self.selectors)
            self.selectors.append(method)
        return self.selector_numbers[key]

    def bind_entries(self):
        """Select the body of every (instantiated type, selector) pair once."""
        for key, (_, dtype) in list(self.descriptors.items()):
            program = self.project.program_of(OBJECT.class_name if is_array(dtype) else dtype.class_name)
            entries = self.entries.setdefault(key, {})
            for index in range(self.dispatched.get(key, 0), len(self.selectors)):
                method = self.selectors[index]
                if method.owner in self.supertype_names(program):
                    entries[index] = self.lowerer.function_of(self.project.implementation(program, method))
            self.dispatched[key] = len(self.selectors)

    def supertype_names(self, program):
        names = self.data.get(("supertypes", program.name))
        if names is None:
            names = self.data["supertypes", program.name] = frozenset(
                item.class_name for item in self.project.supertypes(ClassType(program.name)))
        return names

    def is_subtype(self, value, target):
        if is_class(value) and is_class(target):
            return target.class_name in self.supertype_names(self.project.program_of(value.class_name))
        return self.project.subtype(value, target)

    def conforms(self, builder, handle, target):
        """Whether a nonnull reference is an instance of `target` (JLS 5.1.6.3)."""
        value = self.descriptor_word(builder, handle, TYPE_WORD)
        return builder.call(self.subtype_test(), [value, word(self.type_number(target))])

    def subtype_test(self):
        if "subtype" not in self.helpers:
            function = ir.Function(self.module, ir.FunctionType(I1, [I64, I64]), "__pcc_java_subtype")
            function.linkage = "internal"
            self.helpers["subtype"] = function
        return self.helpers["subtype"]

    def finish(self):
        """Emit the tables whose extent is known only after every body."""
        for key, (storage, dtype) in list(self.descriptors.items()):
            words, component = self.descriptor_words(dtype)
            entries = self.entries.get(key, {})
            table = NULL
            if entries:
                size = max(entries) + 1
                shape = ir.ArrayType(POINTER, size)
                table = self.constant(storage.name + "_methods", shape, ir.Constant(shape, [
                    entries[index].bitcast(POINTER) if index in entries else NULL
                    for index in range(size)])).bitcast(POINTER)
            name = self.literal(text_units(class_name(dtype)))
            storage.initializer = ir.Constant(storage.value_type, [
                ir.Constant(ir.ArrayType(I64, 6), [word(value) for value in words]),
                word(self.type_number(dtype)), word(component), name.bitcast(POINTER), table])
        function = self.helpers.get("subtype")
        if function is not None:
            count = len(self.types)
            shape = ir.ArrayType(I8, count * count)
            table = self.constant("__pcc_java_subtypes", shape, ir.Constant(shape, bytearray(
                int(self.is_subtype(value, target)) for value in self.types for target in self.types)))
            builder = ir.IRBuilder(function.append_basic_block("entry"))
            index = builder.add(builder.mul(function.args[0], word(count)), function.args[1])
            value = builder.load(builder.gep(builder.bitcast(table, POINTER), [index]))
            builder.ret(builder.icmp_unsigned("!=", value, ir.Constant(I8, 0)))

    # Data and strings ----------------------------------------------------

    def move(self, builder, target, source, size):
        """Overlapping byte copy: whole words, then the rest, in a safe order."""
        def emit(function, b):
            target, source, size = function.args
            words = b.and_(size, word(-8))
            index = b.alloca(I64)
            forward, backward, done = (function.append_basic_block(name) for name in ("forward", "backward", "done"))
            b.cbranch(b.icmp_unsigned("<=", b.ptrtoint(target, I64), b.ptrtoint(source, I64)), forward, backward)

            def loop(width, start, limit, following):
                """Copy units of `width` bytes; a negative step runs down to `limit`."""
                check, body, after = (function.append_basic_block(name) for name in ("check", "copy", "next"))
                b.store(start, index)
                b.branch(check)
                b.position_at_end(check)
                current = b.load(index)
                b.cbranch(b.icmp_signed("<" if following > 0 else ">", current, limit), body, after)
                b.position_at_end(body)
                at = current if following > 0 else b.sub(current, word(width))
                lane = ir.IntType(8 * width).as_pointer()
                b.store(b.load(b.bitcast(b.gep(source, [at]), lane)), b.bitcast(b.gep(target, [at]), lane))
                b.store(b.add(current, word(following)), index)
                b.branch(check)
                b.position_at_end(after)

            b.position_at_end(forward)
            loop(8, word(0), words, 8)
            loop(1, words, size, 1)
            b.branch(done)
            b.position_at_end(backward)
            loop(1, size, words, -1)
            loop(8, words, word(0), -8)
            b.branch(done)
            b.position_at_end(done)
            b.ret_void()
        builder.call(self.helper("move", ir.VoidType(), [POINTER, POINTER, I64], emit), [target, source, size])

    def primitive_data(self, component, values):
        """Constant component storage for a constant array initializer."""
        key = (component, tuple(values))
        if key not in self.data:
            shape = ir.ArrayType(ir.IntType(8 * PRIMITIVE_SIZES[component]), len(values))
            self.data[key] = self.constant("__pcc_java_data_" + str(len(self.data)), shape, ir.Constant(
                shape, [ir.Constant(shape.element, int(value)) for value in values]))
        return self.data[key]

    def literal(self, units):
        """The record of one interned String literal (JLS 3.10.5)."""
        units = tuple(units)
        if units not in self.literals:
            number = str(len(self.literals))
            data = NULL
            if units:
                shape = ir.ArrayType(I16, len(units))
                data = self.constant("__pcc_java_units_" + number, shape, ir.Constant(
                    shape, [ir.Constant(I16, unit) for unit in units])).bitcast(POINTER)
            shape = ir.LiteralStructType([I64, POINTER, POINTER])
            self.literals[units] = self.constant("__pcc_java_literal_" + number, shape, ir.Constant(
                shape, [word(len(units)), data, NULL]), writable=True)
        return self.literals[units]

    def string(self, builder, record):
        """The String object of a literal record; the program keeps its handle."""
        def emit(function, b):
            record, = function.args
            slot = b.bitcast(b.gep(record, [word(16)]), POINTER.as_pointer())
            known, create = function.append_basic_block("known"), function.append_basic_block("create")
            handle = b.load(slot)
            b.cbranch(b.icmp_unsigned("!=", handle, NULL), known, create)
            b.position_at_end(known)
            b.ret(handle)
            b.position_at_end(create)
            count = b.load(b.bitcast(record, I64.as_pointer()))
            units = self.allocate(b, self.descriptor(ArrayType("char")), count)
            data = b.load(b.bitcast(b.gep(record, [word(8)]), POINTER.as_pointer()))
            self.move(b, self.payload(b, units), data, b.shl(count, word(1)))
            text = self.allocate(b, self.descriptor(STRING), word(1))
            value = self.layout(self.project.program_of(STRING.class_name)).references[STRING.class_name, "value"]
            self.store_reference(b, text, word(value), units)
            self.drop(b, units)
            b.store(text, slot)
            b.ret(text)
        return builder.call(self.helper("literal", POINTER, [POINTER], emit), [builder.bitcast(record, POINTER)])

    # Class initialization ------------------------------------------------

    def initialization_depth(self):
        if self.initializing is None:
            self.initializing = self.constant("__pcc_java_initializing", I32, ir.Constant(I32, 0), writable=True)
        return self.initializing

    # Intrinsic bodies ----------------------------------------------------

    def intrinsic(self, method, function, b):
        """The body of one owned `native` method."""
        name, arguments = method.token.text, function.args
        if name in ("hashCode", "identity"):
            # Objects do not move, so the payload address identifies one.
            address = b.lshr(b.ptrtoint(self.payload(b, arguments[0]), I64), word(4))
            b.ret(b.and_(b.trunc(b.mul(address, word(0x9E3779B1)), I32), ir.Constant(I32, 0x7FFFFFFF)))
        elif name == "className":
            record = self.descriptor_word(b, arguments[0], NAME_WORD, POINTER)
            b.ret(self.clone(b, self.string(b, record)))
        elif name == "write":
            b.call(self.output.write_helper(), [arguments[0], self.payload(b, arguments[1]),
                                                b.sext(arguments[2], I64)])
            b.ret_void()
        elif name == "halt":
            if self.output.darwin:
                b.call(self.external("_exit", ir.VoidType(), [I32]), [arguments[0]])
            else:
                b.syscall6(word(self.output.exit_number), b.sext(arguments[0], I64), *([word(0)] * 5))
            b.unreachable()
        elif name == "initializing":
            b.ret(b.icmp_signed("!=", b.load(self.initialization_depth()), ir.Constant(I32, 0)))
        elif name == "arrayLength":
            array = b.icmp_signed("!=", self.descriptor_word(b, arguments[0], COMPONENT_WORD), word(NOT_ARRAY))
            b.ret(b.select(array, b.trunc(self.element_count(b, arguments[0]), I32), ir.Constant(I32, -1)))
        elif name == "sameClass":
            left, right = (self.descriptor_word(b, item, TYPE_WORD) for item in arguments)
            b.ret(b.icmp_signed("==", left, right))
        elif name == "copyBytes":
            source, start, target, to, count = arguments
            width = self.descriptor_word(b, source, 16)
            places = [b.gep(self.payload(b, item), [b.mul(b.sext(index, I64), width)])
                      for item, index in ((target, to), (source, start))]
            self.move(b, *places, b.mul(b.sext(count, I64), width))
            b.ret_void()
        elif name in ("doubleToRawLongBits", "longBitsToDouble", "floatToRawIntBits", "intBitsToFloat"):
            slot = b.alloca(arguments[0].type)
            b.store(arguments[0], slot)
            b.ret(b.load(b.bitcast(slot, function.function_type.return_type.as_pointer())))
        else:
            raise UnsupportedJava("owned intrinsic has no lowering: " + name,
                                  code="java.unsupported.implicit-type-metadata")
