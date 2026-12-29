"""Checked object-lane programs to PCC public IR.

Scalar expressions and structured control flow come from SourceLowerer. This
owner adds references, objects, dispatch, strings and class initialization.

Every reference is a handle. A local owns its handle; a parameter, `this`, a
final static field and a literal are borrowed; every other reference result is
owned by the expression that uses it and dropped after that use. An operand
borrowed from a local is retained first when a later operand assigns the local.

Java uses the neutral return-address-mark walker. A compilation with a
Java handler tracks expression owners in initialized entry slots and emits
landings in ordinary Java frames; a no-handler compilation retains the pass
route to the terminal report. Foreign-entry thunks remain unmarked.
"""
from collections import deque

from pcc.backend.self_backend_target_match import is_wasm64_triple
from pcc.backend.self_backend_unwind import SITE
from pcc.ir.compat import ir

from .artifact import JavaCompilation, method_body_symbol, method_symbol
from .floating_semantics import converted_constant
from .integer_semantics import emit_binary
from .managed_objects import PRIMITIVE_SIZES
from .source_exception_lowering import CatchFrame, InitializerBoundary, contains_handler
from .source_floating_text import constant_text
from .source_lowering import OPERATIONS, SourceLowerer
from .source_native_arrays import NativeArrayLowering
from .source_object_project import method_key
from .source_object_runtime import (
    COMPONENT_WORD, I1, I32, I64, NULL, ObjectRuntime, POINTER, TABLE_WORD, TYPE_WORD, class_name, text_units, word,
)
from .source_object_types import OBJECT, STRING, BOX_NAMES, erased, is_array, is_class, is_reference
from .source_syntax import SourceField
from .source_types import FLOATING, ArrayType, ClassType


TRAPS = "java/lang/PccRuntime"
# Below this extent a constant initializer is a few plain stores.
MINIMUM_DATA_COMPONENTS = 8


def ungroup(node):
    while node.kind == "group":
        node = node.children[0]
    return node


def assigned_locals(node):
    """Every local written inside one expression or statement."""
    if node.kind == "lambda":
        return
    if node.kind == "mutation" and ungroup(node.children[0]).kind == "local":
        yield ungroup(node.children[0]).symbol
    for child in node.children:
        yield from assigned_locals(child)


def borrowed_local(node):
    """The local whose handle an unowned value of this expression denotes."""
    node = ungroup(node)
    if node.kind == "cast_reference":
        return borrowed_local(node.children[0])
    if node.kind == "mutation":
        return borrowed_local(node.children[0])
    return node.symbol if node.kind == "local" else None


class ObjectLowerer(SourceLowerer):
    def __init__(self, program, project, target, assertions=False):
        self.assertions = assertions
        self.program = program
        self.project = project
        self.module = ir.Module(name="java_" + program.name.encode("utf-8").hex())
        self.module.triple = target
        self.i32 = I32
        self.functions = {}
        self.control_blocks = {}
        self.arrays = NativeArrayLowering(self)
        self.runtime = ObjectRuntime(self)
        self.pending = deque()
        self.initializers = {}   # class -> guard function
        self.instance_steps = {}  # class -> function running instance initializers
        self.static_slots = {}
        self.lambdas = {}
        self.element = None
        self.catch_frame = None
        self.catch_enabled = any(contains_handler(method.body) for program in project.user_programs
                                 for method in (*program.methods, *program.constructors) if method.body is not None)
        self.initializer_boundary = InitializerBoundary() if self.catch_enabled else None

    # Emission worklist ---------------------------------------------------

    def lower(self, entry):
        for program in self.project.user_programs:
            for method in (*program.methods, *program.constructors):
                if method.body is not None:
                    self.function_of(method)
            if self.needs_initialization(program):
                self.guard(program)
        while True:
            while self.pending:
                emit, item, function = self.pending.popleft()
                emit(item, function)
            self.runtime.bind_entries()
            if not self.pending:
                break
        if self.initializer_boundary is not None:
            self.initializer_boundary.verify(self)
        self.runtime.finish()
        return JavaCompilation(self.module, self.program.name, entry,
                               tuple((method.token.text, method.descriptor) for method in self.program.methods),
                               tuple(self.functions), managed_runtime=True)

    def lane(self, dtype):
        return POINTER if is_reference(dtype) else self.abi_type(dtype)

    def function_of(self, method):
        """The function of a method body; its lowering is queued on first use."""
        key = method_key(method)
        if key not in self.functions:
            receiver = [] if "static" in method.modifiers else [POINTER]
            signature = ir.FunctionType(self.lane(method.result), [
                *receiver, *(self.lane(dtype) for dtype in method.parameter_types)])
            foreign_entry = not self.project.is_library(self.project.program_of(method.owner))
            symbol = method_body_symbol(*key) if foreign_entry else method_symbol(*key)
            function = ir.Function(self.module, signature, symbol)
            function.linkage = "internal"
            self.functions[key] = function
            self.pending.append((self.lower_method, method, function))
            if foreign_entry:
                self.export_boundary(key, signature, function)
        return self.functions[key]

    def export_boundary(self, key, signature, body):
        """Keep the public ABI, but never carry a Java handle into foreign EH.

        C++ can call a Java symbol from a marked handler region. The public
        thunk makes one explicitly unmarked, non-tail call to the private
        body, so a Java walk stops before it can enter that foreign frame.
        The site intrinsic also excludes this frame from the backend's tail
        call planner. Internal Java calls and vtables only name `body`.
        No parameter or result ownership changes at this boundary.
        """
        function = ir.Function(self.module, signature, method_symbol(*key))
        b = ir.IRBuilder(function.append_basic_block("foreign_entry"))
        site = self.runtime.external(SITE, ir.VoidType(), [I32])
        b.call(site, [ir.Constant(I32, -1)])
        result = b.call(body, list(function.args), tail=False)
        if signature.return_type == ir.VoidType():
            b.ret_void()
        else:
            b.ret(result)

    def library(self, owner, name, signature):
        for method in self.project.members(self.project.program_of(owner)).methods[name]:
            if method_key(method)[2] == signature:
                return self.function_of(method)
        raise AssertionError("missing owned method " + owner + "." + name + signature)

    # Frames --------------------------------------------------------------

    def begin(self, method, function, result="void", *, initializer=False):
        self.function, self.method, self.result_type = function, method, result
        # Frame slots live in the entry block, which falls into the body last.
        self.entry = ir.IRBuilder(function.append_basic_block("entry"))
        self.start = function.append_basic_block("start")
        self.builder = ir.IRBuilder(self.start)
        self.control_blocks = {}
        self.slots, self.borrowed, self.owned_slots = {}, {}, []
        self.this_handle = None
        self.null_trap = self.division_trap = None
        self.catch_frame = CatchFrame(self) if self.catch_enabled and not initializer else None

    def current_catch_frame(self):
        frame = self.catch_frame
        return frame if frame is not None and frame.function is self.function else None

    def acquire_pending(self, value):
        frame = self.current_catch_frame()
        return frame.acquire(value) if frame is not None else value

    def move_pending(self, value, *, required=False):
        frame = self.current_catch_frame()
        return frame.move(value, required=required) if frame is not None else value

    def entry_slot(self, dtype, initial=None):
        slot = self.entry.alloca(dtype)
        if initial is not None:
            self.entry.store(initial, slot)
        return slot

    def end(self):
        """Return from a void body that completes normally and seal the frame."""
        if not self.builder.block.is_terminated:
            self.leave()
            self.builder.ret_void()
        frame = self.current_catch_frame()
        if frame is not None:
            frame.finish()
        self.entry.branch(self.start)

    def owned_slot(self):
        slot = self.entry_slot(POINTER, NULL)
        self.owned_slots.append(slot)
        return slot

    def prepare_locals(self, method):
        for binding in method.locals:
            if binding in self.borrowed:
                continue
            if is_reference(binding.dtype):
                self.slots[binding] = self.owned_slot()
            else:
                self.slots[binding] = self.entry_slot(self.scalar_type(binding.dtype))

    def lower_method(self, method, function):
        if "native" in method.modifiers:
            self.runtime.intrinsic(method, function, ir.IRBuilder(function.append_basic_block("entry")))
            return
        self.project.analysis.check_method(method)
        self.begin(method, function, method.result)
        arguments = list(function.args)
        if "static" not in method.modifiers:
            self.this_handle = arguments.pop(0)
        written = set(assigned_locals(method.body))
        parameters = list(zip(arguments, method.locals))
        self.borrowed = {binding: argument for argument, binding in parameters
                         if is_reference(binding.dtype) and binding not in written}
        self.prepare_locals(method)
        for argument, binding in parameters:
            if not is_reference(binding.dtype):
                self.builder.store(self.from_abi(argument, binding.dtype), self.slots[binding])
            elif binding in written:
                owner = self.acquire_pending(self.runtime.clone(self.builder, argument))
                self.builder.store(owner, self.slots[binding])
                self.move_pending(owner, required=True)
        plan = self.lambdas.get(method.owner)
        if plan is not None:
            self.load_captures(plan)
        elif "static" in method.modifiers and self.needs_initialization(self.project.program_of(method.owner)):
            self.language_call(self.guard(self.project.program_of(method.owner)), [])
        self.statement(method.body)
        assert self.builder.block.is_terminated or method.result == "void", "source sema admitted a missing return"
        self.end()

    def leave(self):
        """Retire every handle the frame owns, before a return."""
        for slot in self.owned_slots:
            self.runtime.drop(self.builder, self.builder.load(slot))

    def pass_call(self, function, arguments, builder=None):
        """A Java call in a frame with no in-process owning cleanup."""
        b = self.builder if builder is None else builder
        site = self.runtime.external(SITE, ir.VoidType(), [I32])
        b.call(site, [ir.Constant(I32, 0)])
        return b.call(function, arguments)

    def language_call(self, function, arguments, builder=None):
        frame = self.current_catch_frame()
        if self.initializer_boundary is not None:
            handler = frame.active if frame is not None else None
            self.initializer_boundary.record(self.function, function, handler, self.method.token)
        if frame is None:
            return self.pass_call(function, arguments, builder)
        return frame.call(function, arguments, self.builder if builder is None else builder)

    def throw_handle(self, value):
        """Transfer one owning handle; a local handler precedes the caller."""
        if self.initializer_boundary is not None:
            self.initializer_boundary.throws.add(self.function)
        b = self.builder
        throwing = self.function.append_basic_block("throw_nonnull")
        null_throw = self.function.append_basic_block("throw_null")
        b.cbranch(b.icmp_unsigned("==", value, NULL), null_throw, throwing)
        b.position_at_end(null_throw)
        self.language_call(self.library(TRAPS, "nullReference", "()V"), [])
        b.unreachable()
        b.position_at_end(throwing)
        current = self.current_catch_frame()
        if current is not None:
            current.raise_nonnull(value)
        else:
            self.resume_throw(value)

    def resume_throw(self, value):
        """After retiring this frame's owners, ask the neutral walker for its caller."""
        b = self.builder
        frame = self.runtime.external("llvm.frameaddress.p0", POINTER, [I32])
        unwind = self.runtime.external("__pcc_unwind", ir.VoidType(), [POINTER, POINTER])
        frame_pointer = b.call(frame, [ir.Constant(I32, 0)])
        b.call(unwind, [value, frame_pointer])
        self.uncaught(b, value)
        if is_wasm64_triple(self.module.triple) and "__pcc_unwind_ended" not in self.module.globals:
            # The engine unwinds there: an exception that no frame may catch ends here (pcc.ir.unwinding).
            ended = ir.Function(self.module, ir.FunctionType(ir.VoidType(), [POINTER]), "__pcc_unwind_ended")
            ended.linkage = "weak"
            self.uncaught(ir.IRBuilder(ended.append_basic_block("entry")), ended.args[0])

    def uncaught(self, b, value):
        """Report the exception as `java` does and end the process."""
        b.call(self.library(TRAPS, "uncaught", "(Ljava/lang/Throwable;)V"), [value])
        b.unreachable()

    def branch_to_trap(self, bad, trap):
        ready = self.function.append_basic_block("checked")
        self.builder.cbranch(bad, trap, ready)
        self.builder.position_at_end(ready)

    def shared_trap(self, name):
        """One block per function for an exception without operands."""
        block = self.function.append_basic_block(name)
        builder = ir.IRBuilder(block)
        self.language_call(self.library(TRAPS, name, "()V"), [], builder)
        builder.unreachable()
        return block

    def trap_if(self, bad, name, signature, arguments):
        block = self.function.append_basic_block(name)
        saved, ready = self.builder.block, self.function.append_basic_block("checked")
        self.builder.cbranch(bad, block, ready)
        self.builder.position_at_end(block)
        self.language_call(self.library(TRAPS, name, signature), arguments())
        self.builder.unreachable()
        self.builder.position_at_end(ready)
        assert saved.is_terminated

    def null_check(self, handle):
        if handle is self.this_handle:
            return
        frame = self.current_catch_frame()
        if frame is None:
            if self.null_trap is None:
                self.null_trap = self.shared_trap("nullReference")
            trap = self.null_trap
        else:
            key = (frame.active, "nullReference")
            if key not in frame.traps:
                frame.traps[key] = self.shared_trap("nullReference")
            trap = frame.traps[key]
        self.branch_to_trap(self.builder.icmp_unsigned("==", handle, NULL), trap)

    # Class initialization ------------------------------------------------

    def default_interfaces(self, program):
        """Superinterfaces with a default method, in JLS 12.4.2 step 7 order."""
        result = []
        for dtype in program.interfaces:
            interface = self.project.program_of(dtype.class_name)
            self.project.resolve_header(interface)
            for item in (*self.default_interfaces(interface), interface):
                if item is interface and not any("default" in method.modifiers for method in item.methods):
                    continue
                if not any(item is other for other in result):
                    result.append(item)
        return result

    def static_steps(self, program):
        """Steps with a run-time effect; constant variables exist beforehand."""
        return [step for step in self.project.analysis.static_plan(program).steps
                if not isinstance(step, SourceField) or self.project.constant_of(step) is None]

    def constant_steps(self, program):
        return all(isinstance(step, SourceField) and isinstance(step.dtype, str)
                   and step.initializer.constant is not None for step in self.static_steps(program))

    def needs_initialization(self, program):
        found = self.project.initialized.get(program.name)
        if found is None:
            self.project.resolve_header(program)
            parents = [] if program.superclass is None else [self.project.program_of(program.superclass.class_name)]
            if not program.is_interface:
                parents.extend(self.default_interfaces(program))
            found = any(self.needs_initialization(item) for item in parents) or not self.constant_steps(program)
            self.project.initialized[program.name] = found
        return found

    def guard(self, program):
        if program.name not in self.initializers:
            function = ir.Function(self.module, ir.FunctionType(ir.VoidType(), []),
                                   method_symbol(program.name, "<clinit>", "()V"))
            function.linkage = "internal"
            self.initializers[program.name] = function
            self.pending.append((self.lower_initializer, program, function))
        return self.initializers[program.name]

    def trigger(self, owner):
        """JLS 12.4.1; the running class and its superclasses already began."""
        program = self.project.program_of(owner)
        if not self.needs_initialization(program):
            return
        current = self.project.program_of(self.method.owner)
        while current.name in self.lambdas:
            current = self.project.program_of(current.enclosing_name)
        while current is not None:
            if current is program:
                return
            current = (self.project.program_of(current.superclass.class_name)
                       if current.superclass is not None else None)
        self.language_call(self.guard(program), [])

    def lower_initializer(self, program, function):
        plan = self.project.analysis.static_plan(program)
        self.begin(plan.method, function, initializer=True)
        self.prepare_locals(plan.method)
        state = self.runtime.constant("__pcc_java_state_" + program.name.encode("utf-8").hex(), I64, word(0),
                                      writable=True)
        state = state.bitcast(POINTER)
        enter = self.runtime.external("pcc_rt_java_class_enter", I32, [POINTER])
        publish = self.runtime.external("pcc_rt_java_class_publish", I32, [POINTER, I32])
        run, other, done, failed = (function.append_basic_block(name) for name in ("run", "other", "done", "failed"))
        status = self.builder.call(enter, [state])
        self.builder.cbranch(self.builder.icmp_signed("==", status, ir.Constant(I32, 1)), run, other)
        self.builder.position_at_end(other)
        self.builder.cbranch(self.builder.icmp_signed("==", status, ir.Constant(I32, 0)), done, failed)
        self.builder.position_at_end(run)
        depth = self.runtime.initialization_depth()
        self.builder.store(self.builder.add(self.builder.load(depth), ir.Constant(I32, 1)), depth)
        if not program.is_interface:
            parents = [] if program.superclass is None else [self.project.program_of(program.superclass.class_name)]
            for parent in (*parents, *self.default_interfaces(program)):
                if self.needs_initialization(parent):
                    self.language_call(self.guard(parent), [])
        self.run_steps(self.static_steps(program))
        self.leave()
        self.builder.store(self.builder.sub(self.builder.load(depth), ir.Constant(I32, 1)), depth)
        completed = self.builder.call(publish, [state, ir.Constant(I32, 1)])
        self.builder.cbranch(self.builder.icmp_signed("==", completed, ir.Constant(I32, 0)), done, failed)
        self.builder.position_at_end(failed)
        self.runtime.fatal(self.builder, "initialization")
        self.builder.position_at_end(done)
        self.builder.ret_void()
        self.entry.branch(self.start)

    def run_steps(self, steps):
        """Field initializers and initializer blocks in textual order (JLS 12.4.2, 12.5)."""
        for step in steps:
            if not isinstance(step, SourceField):
                self.statement(step)
                continue
            if is_reference(step.dtype):
                value, owned = self.value(step.initializer)
            else:
                value, owned = self.coerce(self.expression(step.initializer), step.dtype), False
            if "static" in step.modifiers:
                self.store_static(step, value)
            else:
                self.store_field(self.this_handle, step, value)
            self.release(value, owned)

    def static_slot(self, field):
        key = (field.owner, field.token.text)
        if key not in self.static_slots:
            name = "__pcc_java_static_" + "_".join(part.encode("utf-8").hex() for part in key)
            if is_reference(field.dtype):
                dtype, initial = POINTER, NULL
            else:
                dtype = self.storage_type(field.dtype)
                value = 0
                program = self.project.program_of(field.owner)
                if field.initializer is not None and self.constant_steps(program):
                    self.project.analysis.static_plan(program)
                    value = converted_constant(field.initializer.constant, field.initializer.dtype, field.dtype)
                initial = ir.Constant(dtype, float(value) if field.dtype in FLOATING else int(value))
            self.static_slots[key] = self.runtime.constant(name, dtype, initial, writable=True)
        return self.static_slots[key]

    # Storage -------------------------------------------------------------

    @staticmethod
    def storage_type(dtype):
        if dtype in FLOATING:
            return ir.FloatType() if dtype == "float" else ir.DoubleType()
        return ir.IntType(8 * PRIMITIVE_SIZES[dtype])

    def load_scalar(self, place, dtype):
        value = self.builder.load(self.builder.bitcast(place, self.storage_type(dtype).as_pointer()))
        if dtype == "boolean":
            return self.builder.icmp_unsigned("!=", value, ir.Constant(value.type, 0))
        return self.from_abi(value, dtype)

    def store_scalar(self, place, dtype, value):
        value = self.to_abi(value, dtype)
        if dtype == "boolean":
            value = self.builder.zext(value, ir.IntType(8))
        self.builder.store(value, self.builder.bitcast(place, self.storage_type(dtype).as_pointer()))

    def field_place(self, handle, field):
        """The payload address or traced slot of an instance field."""
        layout = self.runtime.layout(self.project.program_of(field.owner))
        key = (field.owner, field.token.text)
        if is_reference(field.dtype):
            return word(layout.references[key])
        return self.builder.gep(self.runtime.payload(self.builder, handle), [word(layout.scalars[key])])

    def load_field(self, handle, field):
        place = self.field_place(handle, field)
        if is_reference(field.dtype):
            return self.acquire_pending(self.runtime.load_reference(self.builder, handle, place)), True
        return self.load_scalar(place, field.dtype), False

    def store_field(self, handle, field, value):
        place = self.field_place(handle, field)
        if is_reference(field.dtype):
            self.runtime.store_reference(self.builder, handle, place, value)
        else:
            self.store_scalar(place, field.dtype, value)

    def load_static(self, field):
        slot = self.static_slot(field)
        if not is_reference(field.dtype):
            return self.load_scalar(slot, field.dtype), False
        handle = self.builder.load(slot)
        # A final field is stored once: its handle stays valid for the program.
        if "final" in field.modifiers:
            return handle, False
        return self.acquire_pending(self.runtime.clone(self.builder, handle)), True

    def store_static(self, field, value):
        slot = self.static_slot(field)
        if not is_reference(field.dtype):
            self.store_scalar(slot, field.dtype, value)
            return
        self.replace(slot, self.acquire_pending(self.runtime.clone(self.builder, value)))

    def replace(self, slot, handle):
        """Move an owned handle into a slot, retiring the previous one after the store."""
        previous = self.builder.load(slot)
        self.builder.store(handle, slot)
        if handle is not NULL:
            self.move_pending(handle, required=True)
        self.runtime.drop(self.builder, previous)

    def array_index(self, array, index):
        """JLS 15.10.4: null, then bounds; the i64 component number."""
        def emit(function, builder):
            saved = self.function, self.builder, self.null_trap, self.this_handle
            self.function, self.builder, self.null_trap, self.this_handle = function, builder, None, None
            array, index = function.args
            self.null_check(array)
            length = self.builder.trunc(self.runtime.element_count(self.builder, array), I32)
            self.trap_if(self.builder.icmp_unsigned(">=", index, length), "index", "(II)V", lambda: [index, length])
            self.builder.ret(self.builder.sext(index, I64))
            self.function, self.builder, self.null_trap, self.this_handle = saved
        return self.language_call(self.runtime.helper("component", I64, [POINTER, I32], emit), [array, index])

    def load_component(self, array, index, dtype):
        if is_reference(dtype):
            return self.acquire_pending(self.runtime.load_reference(self.builder, array, index)), True
        return self.load_scalar(self.component_place(array, index, dtype), dtype), False

    def component_place(self, array, index, dtype):
        offset = self.builder.mul(index, word(PRIMITIVE_SIZES[dtype]))
        return self.builder.gep(self.runtime.payload(self.builder, array), [offset])

    def store_component(self, array, index, dtype, value):
        if not is_reference(dtype):
            self.store_scalar(self.component_place(array, index, dtype), dtype, value)
            return
        self.store_check(array, value, dtype)
        self.runtime.store_reference(self.builder, array, index, value)

    def store_check(self, array, value, dtype):
        """JLS 15.26.1: the run-time component type may be narrower than `dtype`."""
        dtype = erased(dtype)
        if is_class(dtype) and "final" in self.project.program_of(dtype.class_name).modifiers or isinstance(
                dtype, ArrayType):
            return

        def emit(function, builder):
            saved = self.function, self.builder
            self.function, self.builder = function, builder
            array, value = function.args
            check, done = function.append_basic_block("check"), function.append_basic_block("done")
            builder.cbranch(builder.icmp_unsigned("==", value, NULL), done, check)
            builder.position_at_end(check)
            component = self.runtime.descriptor_word(builder, array, COMPONENT_WORD)
            actual = self.runtime.descriptor_word(builder, value, TYPE_WORD)
            conforms = builder.call(self.runtime.subtype_test(), [actual, component])
            self.trap_if(builder.not_(conforms), "store", "(Ljava/lang/Object;)V", lambda: [value])
            self.builder.branch(done)
            self.builder.position_at_end(done)
            self.builder.ret_void()
            self.function, self.builder = saved
        self.language_call(self.runtime.helper("store_check", ir.VoidType(), [POINTER, POINTER], emit), [array, value])

    # Reference values ----------------------------------------------------

    def release(self, value, owned):
        if owned:
            self.move_pending(value, required=True)
            self.runtime.drop(self.builder, value)

    def discard(self, node):
        if node.dtype == "void" or not is_reference(node.dtype):
            self.expression(node)
        else:
            self.release(*self.value(node))

    def own(self, node):
        value, owned = self.value(node)
        return self.acquire_pending(value if owned else self.runtime.clone(self.builder, value))

    def hold(self, node, later=()):
        """A reference operand that stays valid while `later` operands run."""
        value, owned = self.value(node)
        binding = None if owned else borrowed_local(node)
        if binding is not None and any(binding == other for item in later for other in assigned_locals(item)):
            return self.acquire_pending(self.runtime.clone(self.builder, value)), True
        return value, owned

    def operand(self, node, later=()):
        """(value, owned) of any expression, primitive values never owned."""
        if is_reference(node.dtype):
            return self.hold(node, later)
        return self.expression(node), False

    def string_literal(self, units):
        return self.runtime.string(self.builder, self.runtime.literal(units))

    def value(self, node):
        """(handle, owned) of a reference expression."""
        if node.string_constant is not None and is_reference(node.dtype):
            return self.string_literal(node.string_constant), False
        value, owned = self.value_of(node.kind, node)
        return (self.acquire_pending(value) if owned else value), owned

    def value_of(self, kind, node):
        if kind == "group":
            return self.value_group(node)
        if kind == "null":
            return self.value_null(node)
        if kind == "this":
            return self.value_this(node)
        if kind == "local":
            return self.value_local(node)
        if kind == "element":
            return self.value_element(node)
        if kind == "field":
            return self.value_field(node)
        if kind == "static_field":
            return self.value_static_field(node)
        if kind == "array_access":
            return self.value_array_access(node)
        if kind == "conditional":
            return self.value_conditional(node)
        if kind == "cast_reference":
            return self.value_cast_reference(node)
        if kind == "binary":
            return self.value_binary(node)
        if kind == "mutation":
            return self.value_mutation(node)
        if kind == "convert":
            return self.value_convert(node)
        if kind == "invoke":
            return self.value_invoke(node)
        if kind == "class_new":
            return self.value_class_new(node)
        if kind == "lambda":
            return self.value_lambda(node)
        if kind == "array_new":
            return self.value_array_new(node)
        if kind == "array_initializer":
            return self.value_array_initializer(node)
        raise AssertionError("unlowered reference expression " + kind)

    def value_group(self, node):
        return self.value(node.children[0])

    def value_null(self, node):
        return NULL, False

    def value_this(self, node):
        return self.this_handle, False

    def value_local(self, node):
        if node.symbol in self.borrowed:
            return self.borrowed[node.symbol], False
        return self.builder.load(self.slots[node.symbol]), False

    def value_element(self, node):
        return self.element

    def value_field(self, node):
        receiver, = node.children
        handle, owned = self.value(receiver)
        self.null_check(handle)
        result = self.load_field(handle, node.symbol)
        self.release(handle, owned)
        return result

    def value_static_field(self, node):
        for receiver in node.children:
            self.discard(receiver)
        constant = self.project.constant_of(node.symbol)
        if constant is not None:
            if isinstance(constant, tuple):
                return self.string_literal(constant), False
            return ir.Constant(self.scalar_type(node.dtype),
                               constant if node.dtype in FLOATING else int(constant)), False
        self.trigger(node.symbol.owner)
        return self.load_static(node.symbol)

    def value_array_access(self, node):
        array, index = node.children
        handle, owned = self.hold(array, [index])
        position = self.array_index(handle, self.coerce(self.expression(index), "int"))
        result = self.load_component(handle, position, node.dtype)
        self.release(handle, owned)
        return result

    def value_conditional(self, node):
        condition, *arms = node.children
        selected = self.expression(condition)
        blocks = [self.function.append_basic_block("reference_arm") for _ in arms]
        done = self.function.append_basic_block("reference_done")
        self.builder.cbranch(selected, *blocks)
        incoming = []
        frame = self.current_catch_frame()
        join = frame.slot() if frame is not None else None
        for block, arm in zip(blocks, arms):
            self.builder.position_at_end(block)
            owner = self.own(arm)
            if join is not None:
                frame.move_to_join(owner, join)
            else:
                incoming.append((owner, self.builder.block))
            self.builder.branch(done)
        self.builder.position_at_end(done)
        if join is not None:
            return frame.join(join), True
        result = self.builder.phi(POINTER)
        for value, block in incoming:
            result.add_incoming(value, block)
        return result, True

    def value_cast_reference(self, node):
        operand, = node.children
        value, owned = self.value(operand)
        if node.operation_type == "checked":
            target = erased(node.dtype)
            check, done = self.function.append_basic_block("cast"), self.function.append_basic_block("cast_done")
            self.builder.cbranch(self.builder.icmp_unsigned("==", value, NULL), done, check)
            self.builder.position_at_end(check)
            bad = self.builder.not_(self.runtime.conforms(self.builder, value, target))
            self.trap_if(bad, "cast", "(Ljava/lang/Object;Ljava/lang/String;)V",
                         lambda: [value, self.string_literal(text_units(class_name(target)))])
            self.builder.branch(done)
            self.builder.position_at_end(done)
        return value, owned

    def value_binary(self, node):
        assert node.operation_type == "string"
        left, right = node.children
        first = self.operand(left, [right])
        second = self.operand(right)
        return self.concatenate(self.text(left, *first), self.text(right, *second))

    def concatenate(self, left, right):
        function = self.library(TRAPS, "concat", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;")
        result = self.language_call(function, [left[0], right[0]])
        self.release(*left)
        self.release(*right)
        return self.acquire_pending(result), True

    def text(self, node, value, owned):
        """JLS 5.1.11 string conversion; a null String is handled by concat."""
        if node.string_constant is not None:
            return value, owned
        if node.constant is not None:
            return self.string_literal(constant_text(node)), False
        if node.dtype == STRING:
            return value, owned
        if is_reference(node.dtype):
            result = self.language_call(self.library(TRAPS, "text", "(Ljava/lang/Object;)Ljava/lang/String;"), [value])
            self.release(value, owned)
            return self.acquire_pending(result), True
        dtype = node.dtype if node.dtype in ("boolean", "char", "long") else "int"
        lane = {"boolean": "Z", "char": "C", "int": "I", "long": "J"}[dtype]
        function = self.library(STRING.class_name, "valueOf", "(" + lane + ")Ljava/lang/String;")
        return self.acquire_pending(self.language_call(function, [self.to_abi(value, dtype)])), True

    def value_mutation(self, node):
        return self.mutate(node, True)

    def value_convert(self, node):
        return self.call(node.symbol, None if node.value == "box" else node.children[0],
                         node.children if node.value == "box" else [])

    def value_invoke(self, node):
        arguments = list(node.children)
        receiver = None
        if node.value == "static":
            if len(arguments) > self.argument_count(node.symbol):
                self.discard(arguments.pop(0))
        else:
            receiver = arguments.pop(0)
        return self.call(node.symbol, receiver, arguments)

    @staticmethod
    def argument_count(invocation):
        return len(invocation.method.parameter_types)

    def value_class_new(self, node):
        """JLS 15.9.4: initialization and allocation precede the arguments."""
        program = self.project.program_of(node.dtype.class_name)
        self.trigger(program.name)
        handle = self.acquire_pending(self.runtime.allocate(self.builder, self.runtime.descriptor(ClassType(program.name)), word(1)))
        self.construct(handle, node.symbol.method, node.children)
        return handle, True

    def construct(self, handle, constructor, arguments):
        values = self.evaluate(arguments)
        if constructor.owner != OBJECT.class_name:
            self.language_call(self.function_of(constructor), [
                handle, *self.lanes(constructor.parameter_types, values)])
        for value in values:
            self.release(*value)

    def value_lambda(self, node):
        plan = node.symbol
        program = plan.program
        if program.name not in self.lambdas:
            self.lambdas[program.name] = plan
            captures = [("this", plan.this_type)] if plan.this_type is not None else []
            captures += [("capture" + str(index), outer.dtype) for index, (outer, _) in enumerate(plan.captures)]
            token = node.token
            program.fields = tuple(SourceField(type(token)(name, token.filename, token.line, token.column), dtype,
                                               None, frozenset(("final",)), program.name, index)
                                   for index, (name, dtype) in enumerate(captures))
        handle = self.acquire_pending(self.runtime.allocate(self.builder, self.runtime.descriptor(ClassType(program.name)), word(1)))
        fields = list(program.fields)
        if plan.this_type is not None:
            self.store_field(handle, fields.pop(0), self.this_handle)
        for field, (outer, _) in zip(fields, plan.captures):
            value = (self.borrowed[outer] if outer in self.borrowed else self.builder.load(self.slots[outer]))
            self.store_field(handle, field, value)
        return handle, True

    def load_captures(self, plan):
        """Bind captured values; the lambda object stays rooted by its caller."""
        instance, fields = self.this_handle, list(self.project.program_of(plan.program.name).fields)
        if plan.this_type is not None:
            slot = self.owned_slot()
            handle = self.load_field(instance, fields.pop(0))[0]
            self.builder.store(handle, slot)
            self.move_pending(handle, required=True)
            enclosing = self.builder.load(slot)
        else:
            enclosing = None
        for field, (_, inner) in zip(fields, plan.captures):
            handle = self.load_field(instance, field)[0]
            self.builder.store(handle, self.slots[inner])
            if is_reference(inner.dtype):
                self.move_pending(handle, required=True)
        self.this_handle = enclosing

    # Arrays --------------------------------------------------------------

    def value_array_new(self, node):
        """JLS 15.10.2: every dimension, then the negative checks, then storage."""
        sizes = [self.coerce(self.expression(child), "int") for child in node.children]
        for size, child in zip(sizes, node.children):
            if child.constant is None or child.constant < 0:
                self.trap_if(self.builder.icmp_signed("<", size, ir.Constant(I32, 0)), "negativeSize", "(I)V",
                             lambda: [size])
        return self.nested_array(erased(node.dtype), sizes), True

    def nested_array(self, dtype, sizes):
        """The array of the first extent, holding arrays of the remaining ones."""
        size, *rest = sizes
        count = self.builder.sext(size, I64)
        array = self.acquire_pending(self.runtime.allocate(self.builder, self.runtime.descriptor(dtype), count))
        if rest:
            index = self.entry_slot(I64)
            check, body, done = (self.function.append_basic_block(name) for name in ("rows", "row", "rows_done"))
            self.builder.store(word(0), index)
            self.builder.branch(check)
            self.builder.position_at_end(check)
            self.builder.cbranch(self.builder.icmp_signed("<", self.builder.load(index), count), body, done)
            self.builder.position_at_end(body)
            row = self.nested_array(dtype.component, rest)
            current = self.builder.load(index)
            self.runtime.store_reference(self.builder, array, current, row)
            self.release(row, True)
            self.builder.store(self.builder.add(current, word(1)), index)
            self.builder.branch(check)
            self.builder.position_at_end(done)
        return array

    def value_array_initializer(self, node):
        dtype = erased(node.dtype)
        array = self.acquire_pending(self.runtime.allocate(self.builder, self.runtime.descriptor(dtype), word(len(node.children))))
        if is_reference(dtype.component):
            for index, child in enumerate(node.children):
                value, owned = self.value(child)
                self.runtime.store_reference(self.builder, array, word(index), value)
                self.release(value, owned)
            return array, True
        component = dtype.component
        width = PRIMITIVE_SIZES[component]
        if (len(node.children) >= MINIMUM_DATA_COMPONENTS and component not in FLOATING
                and all(child.constant is not None for child in node.children)):
            values = [converted_constant(child.constant, child.dtype, component) & (1 << 8 * width) - 1
                      if component != "boolean" else child.constant for child in node.children]
            data = self.runtime.primitive_data(component, values)
            self.runtime.move(self.builder, self.runtime.payload(self.builder, array), data.bitcast(POINTER),
                              word(width * len(values)))
            return array, True
        for index, child in enumerate(node.children):
            value = self.coerce(self.expression(child), component)
            self.store_scalar(self.component_place(array, word(index), component), component, value)
        return array, True

    # Invocation ----------------------------------------------------------

    def evaluate(self, nodes):
        """Operands left to right, each valid until the call."""
        return [self.operand(node, nodes[index + 1:]) for index, node in enumerate(nodes)]

    def lanes(self, types, values):
        return [value if is_reference(dtype) else self.to_abi(value, dtype)
                for dtype, (value, _) in zip(types, values)]

    def call(self, invocation, receiver, arguments):
        """JLS 15.12.4: receiver, arguments, null check, then the selected body."""
        method = invocation.method
        target = self.hold(receiver, arguments) if receiver is not None else None
        values = self.evaluate(arguments)
        lanes = self.lanes(method.parameter_types, values)
        if target is not None:
            self.null_check(target[0])
            lanes.insert(0, target[0])
        function = self.dispatch(invocation, receiver, lanes)
        result = self.language_call(function, lanes)
        for value in values:
            self.release(*value)
        if target is not None:
            self.release(*target)
        if method.result == "void":
            return None, False
        if is_reference(method.result):
            return self.acquire_pending(result), True
        return self.from_abi(result, method.result), False

    def dispatch(self, invocation, receiver, lanes):
        method = invocation.method
        if invocation.mode != "virtual":
            return self.function_of(method)
        owner = self.project.program_of(method.owner)
        dtype = erased(receiver.dtype)
        static = self.project.program_of(dtype.class_name) if is_class(dtype) else self.project.program_of("java/lang/Object")
        if "final" in static.modifiers or is_array(dtype):
            return self.function_of(self.project.implementation(static, method))
        if "final" in method.modifiers or "final" in owner.modifiers:
            return self.function_of(method)
        table = self.runtime.descriptor_word(self.builder, lanes[0], TABLE_WORD, POINTER)
        selector = self.runtime.selector(method)
        place = self.builder.gep(table, [word(8 * selector)])
        code = self.builder.load(self.builder.bitcast(place, POINTER.as_pointer()))
        signature = ir.FunctionType(self.lane(method.result), [
            POINTER, *(self.lane(dtype) for dtype in method.parameter_types)])
        function = self.builder.bitcast(code, signature.as_pointer())
        if self.initializer_boundary is not None:
            return self.initializer_boundary.virtual(function, selector)
        return function

    # Assignment ----------------------------------------------------------

    def mutate(self, node, used):
        """JLS 15.26/15.14.2/15.15; (value, owned) of the assignment expression."""
        target = ungroup(node.children[0])
        rhs = node.children[1:]
        compound = node.value != "="
        load, store, release = self.place(target, rhs, compound)
        dtype = target.dtype
        if not compound:
            value, owned = (self.value(rhs[0]) if is_reference(dtype)
                            else (self.coerce(self.expression(rhs[0]), dtype), False))
            result = store(value, owned, used)
            release()
            return result
        old, old_owned = load()
        if is_reference(dtype) and not old_owned and (node.value.startswith("post") or any(
                target.symbol == item for child in rhs for item in assigned_locals(child))):
            old, old_owned = self.acquire_pending(self.runtime.clone(self.builder, old)), True
        if node.operation_type == "string":
            right = self.operand(rhs[0])
            value, owned = self.concatenate(self.text(target, old, old_owned), self.text(rhs[0], *right))
            old_owned = False
        else:
            primitive = dtype if isinstance(dtype, str) else self.project.unboxed(dtype)
            before = old if isinstance(dtype, str) else self.unbox(old, primitive)
            value, owned = self.compute(node, before, primitive, rhs), False
            if not isinstance(dtype, str):
                value, owned = self.box(value, primitive), True
        if node.value.startswith("post"):
            self.release(*store(value, owned, False))
            release()
            if used or not old_owned:
                return old, old_owned
            self.release(old, old_owned)
            return old, False
        result = store(value, owned, used)
        self.release(old, old_owned)
        release()
        return result

    def compute(self, node, old, primitive, rhs):
        """The converted result of a compound assignment or increment."""
        lane = node.operation_type
        left = self.coerce(old, lane)
        if rhs:
            operator, right = node.value[:-1], self.expression(rhs[0])
            constant = rhs[0].constant
        else:
            operator, right, constant = node.value[-1], ir.Constant(left.type, 1), 1
        return self.coerce(self.arithmetic(operator, lane, left, right, constant), primitive)

    def arithmetic(self, operator, lane, left, right, constant):
        if operator not in ("<<", ">>", ">>>"):
            right = self.coerce(right, lane)
        if lane in FLOATING:
            return getattr(self.builder, {"+": "fadd", "-": "fsub", "*": "fmul", "/": "fdiv"}[operator])(left, right)
        if operator not in ("/", "%"):
            return emit_binary(self.builder, OPERATIONS[operator], left, right)
        zero, one = ir.Constant(left.type, 0), ir.Constant(left.type, 1)
        if constant is None or constant == 0:
            frame = self.current_catch_frame()
            if frame is None:
                if self.division_trap is None:
                    self.division_trap = self.shared_trap("division")
                trap = self.division_trap
            else:
                key = (frame.active, "division")
                if key not in frame.traps:
                    frame.traps[key] = self.shared_trap("division")
                trap = frame.traps[key]
            self.branch_to_trap(self.builder.icmp_signed("==", right, zero), trap)
        if constant is not None and constant not in (0, -1):
            return getattr(self.builder, OPERATIONS[operator])(left, right)
        # MIN / -1 overflows: divide by one instead and negate, or give zero.
        negative = self.builder.icmp_signed("==", right, ir.Constant(left.type, -1))
        safe = self.builder.select(negative, one, right)
        result = getattr(self.builder, OPERATIONS[operator])(left, safe)
        other = self.builder.sub(zero, left) if operator == "/" else zero
        return self.builder.select(negative, other, result)

    def unbox(self, handle, primitive):
        self.null_check(handle)
        lane = {"boolean": "Z", "byte": "B", "short": "S", "char": "C", "int": "I", "long": "J"}[primitive]
        function = self.library(BOX_NAMES[primitive], primitive + "Value", "()" + lane)
        return self.from_abi(self.language_call(function, [handle]), primitive)

    def box(self, value, primitive):
        lane = {"boolean": "Z", "byte": "B", "short": "S", "char": "C", "int": "I", "long": "J"}[primitive]
        function = self.library(BOX_NAMES[primitive], "valueOf", "(" + lane + ")L" + BOX_NAMES[primitive] + ";")
        return self.acquire_pending(self.language_call(function, [self.to_abi(value, primitive)]))

    def stored(self, put):
        """A store that copies: the value itself remains the expression's result."""
        def store(value, owned, used):
            put(value)
            if used:
                return value, owned
            self.release(value, owned)
            return value, False
        return store

    def place(self, target, rhs, compound):
        """(load, store, release) of an assignment target evaluated once."""
        if target.kind == "local":
            return self.place_local(target, rhs, compound)
        if target.kind == "static_field":
            return self.place_static_field(target, rhs, compound)
        if target.kind == "field":
            return self.place_field(target, rhs, compound)
        if target.kind == "array_access":
            return self.place_array_access(target, rhs, compound)
        raise AssertionError("unlowered assignment target " + target.kind)

    def place_local(self, target, rhs, compound):
        slot = self.slots[target.symbol]

        def store(value, owned, used):
            if not is_reference(target.dtype):
                self.builder.store(value, slot)
                return value, False
            handle = value if owned else self.acquire_pending(self.runtime.clone(self.builder, value))
            self.replace(slot, handle)
            return handle, False
        return lambda: (self.builder.load(slot), False), store, lambda: None

    def place_static_field(self, target, rhs, compound):
        for receiver in target.children:
            self.discard(receiver)
        field = target.symbol

        def load():
            self.trigger(field.owner)
            return self.load_static(field)

        def put(value):
            if not compound:
                self.trigger(field.owner)
            self.store_static(field, value)
        return load, self.stored(put), lambda: None

    def place_field(self, target, rhs, compound):
        handle, owned = self.hold(target.children[0], rhs)
        field = target.symbol

        def load():
            self.null_check(handle)
            return self.load_field(handle, field)

        def put(value):
            if not compound:
                self.null_check(handle)
            self.store_field(handle, field, value)
        return load, self.stored(put), lambda: self.release(handle, owned)

    def place_array_access(self, target, rhs, compound):
        array, index = target.children
        handle, owned = self.hold(array, [index, *rhs])
        number = self.coerce(self.expression(index), "int")
        position = [self.array_index(handle, number)] if compound else []

        def put(value):
            if not position:
                position.append(self.array_index(handle, number))
            self.store_component(handle, position[0], target.dtype, value)
        return (lambda: self.load_component(handle, position[0], target.dtype), self.stored(put),
                lambda: self.release(handle, owned))

    # Scalar expressions --------------------------------------------------

    def expression(self, node):
        kind = node.kind
        if node.constant is not None or kind in ("group", "conditional", "cast", "unary"):
            return super().expression(node)
        if kind == "local":
            return self.builder.load(self.slots[node.symbol])
        if kind == "array_length":
            handle, owned = self.value(node.children[0])
            self.null_check(handle)
            length = self.builder.trunc(self.runtime.element_count(self.builder, handle), I32)
            self.release(handle, owned)
            return length
        if kind == "instanceof":
            return self.instance_test(node)
        if kind == "binary":
            if node.operation_type == "reference":
                return self.identity(node)
            if node.value in ("/", "%"):
                left, right = node.children
                first = self.coerce(self.expression(left), node.operation_type)
                return self.arithmetic(node.value, node.operation_type, first, self.expression(right), right.constant)
            return super().expression(node)
        if kind in ("field", "static_field", "array_access", "mutation", "invoke", "convert", "element"):
            return self.value_of(kind, node)[0]
        raise AssertionError("unlowered object source expression " + kind)

    def identity(self, node):
        left, right = node.children
        first, first_owned = self.hold(left, [right])
        second, second_owned = self.value(right)
        if "null" in (left.dtype, right.dtype):
            result = self.builder.icmp_unsigned("==", first, second)
        else:
            equal = self.runtime.external("pcc_rt_managed_identity_equal", I32, [POINTER, POINTER])
            result = self.builder.icmp_signed("!=", self.builder.call(equal, [first, second]), ir.Constant(I32, 0))
        self.release(first, first_owned)
        self.release(second, second_owned)
        return result if node.value == "==" else self.builder.not_(result)

    def instance_test(self, node):
        value, owned = self.value(node.children[0])
        origin = self.builder.block
        check, done = self.function.append_basic_block("instance"), self.function.append_basic_block("instance_done")
        self.builder.cbranch(self.builder.icmp_unsigned("==", value, NULL), done, check)
        self.builder.position_at_end(check)
        conforms = self.runtime.conforms(self.builder, value, node.value)
        checked = matched = self.builder.block
        if node.pattern is not None:
            store = self.function.append_basic_block("pattern_match")
            self.builder.cbranch(conforms, store, done)
            self.builder.position_at_end(store)
            self.replace(self.slots[node.pattern.symbol], self.acquire_pending(self.runtime.clone(self.builder, value)))
            matched = self.builder.block
        self.builder.branch(done)
        self.builder.position_at_end(done)
        result = self.builder.phi(I1)
        result.add_incoming(ir.Constant(I1, 0), origin)
        result.add_incoming(conforms, matched)
        if matched is not checked:
            result.add_incoming(ir.Constant(I1, 0), checked)
        self.release(value, owned)
        return result

    # Statements ----------------------------------------------------------

    def try_statement(self, node):
        frame = self.current_catch_frame()
        if frame is None:
            raise AssertionError("checked try has no Java exception frame")
        body, *catches = node.children
        outer = frame.active
        dispatch = self.function.append_basic_block("catch_dispatch")
        done = self.function.append_basic_block("try_done")
        frame.active = dispatch
        try:
            self.statement(body)
        finally:
            frame.active = outer
        if not self.builder.block.is_terminated:
            self.builder.branch(done)
        self.builder.position_at_end(dispatch)
        value = self.builder.load(frame.exception)
        for clause in catches:
            parameter, handler = clause.children
            selected = self.function.append_basic_block("catch_selected")
            next_clause = self.function.append_basic_block("catch_next")
            conforms = self.runtime.conforms(self.builder, value, parameter.dtype)
            self.builder.cbranch(conforms, selected, next_clause)
            self.builder.position_at_end(selected)
            frame.bind(value, self.slots[parameter.symbol])
            self.statement(handler)
            if not self.builder.block.is_terminated:
                self.builder.branch(done)
            self.builder.position_at_end(next_clause)
        self.builder.branch(frame.target())
        self.builder.position_at_end(done)
        if not node.completes:
            self.builder.unreachable()

    def statement(self, node):
        kind = node.kind
        if kind == "try":
            self.try_statement(node)
        elif kind == "var":
            if node.children and is_reference(node.symbol.dtype):
                self.replace(self.slots[node.symbol], self.own(node.children[0]))
            elif node.children:
                self.builder.store(self.coerce(self.expression(node.children[0]), node.symbol.dtype),
                                   self.slots[node.symbol])
        elif kind == "expression":
            child, = node.children
            if child.kind == "mutation":
                self.mutate(child, False)
            else:
                self.discard(child)
        elif kind == "return":
            self.return_value(node)
        elif kind == "throw":
            self.throw_handle(self.own(node.children[0]))
        elif kind == "assert":
            if self.assertions:
                condition, failure = node.children
                failed = self.function.append_basic_block("assert_failed")
                done = self.function.append_basic_block("assert_done")
                self.builder.cbranch(self.expression(condition), done, failed)
                self.builder.position_at_end(failed)
                self.statement(failure)
                self.builder.position_at_end(done)
        elif kind == "constructor_call":
            self.construct(self.this_handle, node.symbol.method, node.children)
            program = self.project.program_of(self.method.owner)
            if node.value == "super":
                self.run_instance_initializers(program)
        elif kind == "enhanced_for":
            (self.array_loop if node.symbol is None else self.iterator_loop)(node)
        else:
            super().statement(node)

    def return_value(self, node):
        value = None
        if node.children and is_reference(self.result_type):
            child = ungroup(node.children[0])
            slot = self.slots.get(child.symbol) if child.kind == "local" else None
            if slot is not None and child.symbol not in self.borrowed and child.string_constant is None:
                # The frame ends here, so its own handle becomes the result.
                value = self.builder.load(slot)
                self.builder.store(NULL, slot)
            else:
                value = self.own(child)
                self.move_pending(value, required=True)
        elif node.children:
            value = self.to_abi(self.expression(node.children[0]), self.result_type)
        self.leave()
        if value is None:
            self.builder.ret_void()
        else:
            self.builder.ret(value)

    def run_instance_initializers(self, program):
        """JLS 12.5 step 4, shared by every constructor that invokes super(...)."""
        plan = self.project.analysis.instance_plan(program)
        if not plan.steps:
            return
        if program.name not in self.instance_steps:
            function = ir.Function(self.module, ir.FunctionType(ir.VoidType(), [POINTER]),
                                   method_symbol(program.name, "<fields>", "()V"))
            function.linkage = "internal"
            self.instance_steps[program.name] = function
            self.pending.append((self.lower_instance_initializers, program, function))
        self.language_call(self.instance_steps[program.name], [self.this_handle])

    def lower_instance_initializers(self, program, function):
        plan = self.project.analysis.instance_plan(program)
        self.begin(plan.method, function)
        self.prepare_locals(plan.method)
        self.this_handle, = function.args
        self.run_steps(plan.steps)
        self.end()

    def bind_element(self, node, element):
        """Convert one element and assign the loop variable (JLS 14.14.2)."""
        variable = node.children[0]
        self.element = element
        slot = self.slots[variable.symbol]
        if is_reference(variable.symbol.dtype):
            self.replace(slot, self.own(node.value))
        else:
            self.builder.store(self.coerce(self.expression(node.value), variable.symbol.dtype), slot)

    def loop(self, node, check, advance):
        """The body of an enhanced for between its test and update."""
        done = self.function.append_basic_block("for_done")
        body, update = self.function.append_basic_block("for_body"), self.function.append_basic_block("for_update")
        test = self.function.append_basic_block("for_check")
        self.builder.branch(test)
        self.builder.position_at_end(test)
        self.builder.cbranch(check(), body, done)
        self.builder.position_at_end(body)
        self.bind_element(node, advance())
        self.control_blocks[id(node)] = (update, done)
        self.statement(node.children[2])
        del self.control_blocks[id(node)]
        if not self.builder.block.is_terminated:
            self.builder.branch(update)
        self.builder.position_at_end(update)
        self.builder.branch(test)
        self.builder.position_at_end(done)

    def array_loop(self, node):
        array, index = self.owned_slot(), self.entry_slot(I64)
        self.replace(array, self.own(node.children[1]))
        self.null_check(self.builder.load(array))
        length = self.runtime.element_count(self.builder, self.builder.load(array))
        self.builder.store(word(0), index)
        component = node.children[1].dtype.component

        def advance():
            current = self.builder.load(index)
            self.builder.store(self.builder.add(current, word(1)), index)
            return self.load_component(self.builder.load(array), current, component)
        self.loop(node, lambda: self.builder.icmp_signed("<", self.builder.load(index), length), advance)
        self.replace(array, NULL)

    def iterator_loop(self, node):
        iterator = self.owned_slot()
        start, has_next, following = node.symbol
        self.replace(iterator, self.call(start, node.children[1], [])[0])

        def step(invocation):
            handle = self.builder.load(iterator)
            self.null_check(handle)
            code = self.dispatch(invocation, IteratorOperand(invocation), [handle])
            return self.language_call(code, [handle])
        self.loop(node, lambda: step(has_next), lambda: (self.acquire_pending(step(following)), True))
        self.replace(iterator, NULL)


class IteratorOperand:
    """The hidden iterator variable, typed by its interface."""

    def __init__(self, invocation):
        self.dtype = ClassType(invocation.method.owner)
