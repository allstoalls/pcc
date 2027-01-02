"""Managed objects that several source languages allocate and share.

An object is one allocation of the shared managed contract
(pcc/runtime/py/py_shared_managed.py): scalar bytes in its payload, references
in slots that the collector traces. Its descriptor starts with six words that
the runtime reads: version, payload bytes, bytes per element, alignment,
slots, slots per element. The words after them belong to the language.

Code holds an object through a handle, a root cell outside the collected heap.
An owned handle is dropped exactly once. So the collector finds every reference
of a frame without a stack map, and memory that a language frees by its own
rules is never scanned.

Java uses these handles. The functional languages count references themselves
(`objects.py`) and share the helpers below. Only what a module calls is emitted.
"""
from pcc.ir.compat import ir


I1, I8, I16, I32, I64 = (ir.IntType(width) for width in (1, 8, 16, 32, 64))
POINTER = I8.as_pointer()
NULL = ir.Constant(POINTER, None)
DESCRIPTOR_VERSION = 1
HEADER_BYTES = 48


def word(value):
    return ir.Constant(I64, value)


class ManagedRuntime:
    """Emits calls of the managed contract and the helpers around them."""

    def __init__(self, module, prefix, failures):
        self.module = module
        self.prefix = prefix        # of every private symbol, one per language
        self.failures = failures    # reason -> C text; "allocation" is required
        self.failure_texts = {}
        self.helpers = {}

    def external(self, name, result, arguments, *, var_arg=False):
        """The declaration of a runtime function, made once in this module."""
        known = self.module.globals.get(name)
        return known if known is not None else ir.Function(self.module, ir.FunctionType(result, arguments, var_arg), name)

    def constant(self, name, dtype, value, *, writable=False):
        storage = ir.GlobalVariable(self.module, dtype, name)
        storage.linkage = "private"
        storage.global_constant = not writable
        storage.initializer = value
        return storage

    def fatal(self, builder, reason):
        if reason not in self.failure_texts:
            text = self.failures[reason]
            dtype = ir.ArrayType(I8, len(text))
            self.failure_texts[reason] = self.constant(self.prefix + reason + "_failure", dtype,
                                                       ir.Constant(dtype, bytearray(text)))
        fatal = self.external("pcc_debug_fatal_py", ir.VoidType(), [POINTER])
        builder.call(fatal, [builder.bitcast(self.failure_texts[reason], POINTER)])
        builder.unreachable()

    def helper(self, name, result, arguments, emit):
        """An internal function emitted once, on its first use."""
        if name not in self.helpers:
            function = ir.Function(self.module, ir.FunctionType(result, arguments), self.prefix + name)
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

    def when(self, function, builder, condition):
        """Continue in a block that runs only on `condition`; give the other one."""
        inside, outside = function.append_basic_block("when"), function.append_basic_block("otherwise")
        builder.cbranch(condition, inside, outside)
        builder.position_at_end(inside)
        return outside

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
