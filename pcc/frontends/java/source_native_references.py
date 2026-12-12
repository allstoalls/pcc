"""PCC Java static-call ABI for references on the serialized Linux carrier.

A reference is an opaque managed handle, not a payload or an identity address.
A call borrows its reference arguments until it returns. A reference result is
one owning handle (possibly null); the recipient must adopt or drop it. A
return of a local/parameter clones that root *before* retiring frame locals.
A call returned directly transfers its result without another clone. Only explicitly checked empty same-class source construction is admitted; no
virtual dispatch or erasure is inferred.
"""
from pcc.ir.compat import ir

from .source_types import ArrayType, ClassType, NamedType, widening


def reference(dtype):
    return isinstance(dtype, (ArrayType, ClassType)) or dtype == "null"


def resolve_named(project, program, dtype):
    if not isinstance(dtype, NamedType):
        return dtype
    token = dtype.tokens[0]
    if len(dtype.tokens) != 1:
        token.error("qualified reference declarations require complete implicit-type metadata; "
                    "use an accessible supplied class and a single-type import",
                    code="java.unsupported.implicit-type-metadata")
    target = project.visible_simple_type(program, token.text, token)
    if target is None:
        token.error("reference declaration requires supplied source for " + token.text,
                    code="java.unsupported.source-dependency")
    project.require_class_access(program, target, token)
    # Native source headers reject any generic declaration before this project
    # exists. Every resolved supplied class here is thus provably nongeneric;
    # type arguments on it are a JLS 4.5 source error, not an unimplemented ABI.
    if dtype.arguments or dtype.diamond:
        token.error("non-generic supplied class " + target.name + " cannot take type arguments")
    return ClassType(target.name)


class NativeReferenceLowering:
    def __init__(self, lowerer):
        self.lowerer = lowerer
        self.pointer = ir.IntType(8).as_pointer()
        self.message = None
        self.allocation_message = None
        self.object_descriptors = {}

    def select(self, token):
        self.lowerer.arrays.require_target(token)
        self.lowerer.arrays.used = True

    def external(self, name, result, params):
        return self.lowerer.arrays.external(name, result, params)

    def begin_frame(self):
        self.copy_output = None
        self.allocation_output = None
        self.child_output = None

    def borrowed_copy(self, value):
        """Use one entry alloca per method, never allocate stack slots in a loop.
        Clone returns a NEW owner or null; failed clone never supplies a value.
        The scratch cell is only an out parameter, never a second owning root.
        """
        lower = self.lowerer
        builder = lower.builder
        if self.copy_output is None:
            entry = ir.IRBuilder(lower.function.entry_basic_block)
            entry.position_at_start(lower.function.entry_basic_block)
            self.copy_output = entry.alloca(self.pointer, name="java_root_copy_out")
            # The new instruction was inserted by another builder. Restore the
            # active builder's insertion point before emitting this expression.
            builder.position_at_end(builder.block)
        clone = self.external("pcc_rt_managed_clone", lower.i32,
                              [self.pointer, self.pointer.as_pointer()])
        result = builder.call(clone, [value, self.copy_output])
        ok = lower.function.append_basic_block("java_root_cloned")
        bad = lower.function.append_basic_block("java_root_clone_failed")
        builder.cbranch(builder.icmp_unsigned("==", result, ir.Constant(lower.i32, 0)), ok, bad)
        builder.position_at_end(bad)
        if lower.statics.initializing is not None:
            lower.statics.publish(False)
        if self.message is None:
            text = b"pcc: Java reference root acquisition failed (shared Java exceptions unavailable)\n\0"
            self.message = ir.GlobalVariable(lower.module, ir.ArrayType(ir.IntType(8), len(text)),
                                             "__pcc_java_root_acquisition_failure")
            self.message.linkage = "private"
            self.message.global_constant = True
            self.message.initializer = ir.Constant(self.message.value_type, bytearray(text))
        fatal = self.external("pcc_debug_fatal_py", ir.VoidType(), [self.pointer])
        zero = ir.Constant(lower.i32, 0)
        builder.call(fatal, [builder.gep(self.message, [zero, zero])])
        builder.unreachable()
        builder.position_at_end(ok)
        return builder.load(self.copy_output)

    def construct_empty(self, node):
        """Allocate a fresh root for an exact checked constructor.

        java.lang.Object has no superclass, instance fields or constructor
        actions in this domain. The explicit constructor performs only its proved scalar parameter stores
        (or no actions for the empty shape). The envelope, not a raw address
        or the descriptor, supplies Java object identity.
        """
        lower = self.lowerer
        builder = lower.builder
        owner = lower.statics.initializing
        if owner is None:
            owner = lower.method.owner
        program = next(p for p in lower.programs if p.name == owner)
        from .source_static_constructors import check_static_constructor_declarations, native_constructor_plan, native_constructor_table_plan, check_constructor_array_arguments
        check_static_constructor_declarations(program)
        plan = native_constructor_plan(program, program.constructors[0]) if len(program.constructors) == 1 else None
        if (program.enclosing_name is not None or program.superclass is not None
                or program.interfaces or len(program.constructors) != 1
                or len(node.children) != len(program.constructors[0].parameters)
                or node.symbol is not program.constructors[0]
                or node.dtype != ClassType(owner) or not isinstance(node.value, NamedType)
                or len(node.value.tokens) != 1 or node.value.tokens[0].text != program.simple_name
                or node.value.arguments or node.value.diamond):
            node.token.error("unproven empty constructor binding",
                             code="java.unsupported.constructor-execution")
        if any(not widening(arg.dtype, dtype) for arg, dtype in zip(node.children, program.constructors[0].parameter_types)
               if isinstance(dtype, ClassType)):
            node.token.error("unproven nominal constructor argument binding",
                             code="java.unsupported.constructor-execution")
        check_constructor_array_arguments(plan, node)
        lower.statics.trigger(owner)
        scalar_count = sum(1 for field, _, _ in plan or () if field.dtype == "int")
        reference_count = len(plan or ()) - scalar_count
        if owner not in self.object_descriptors:
            word = ir.IntType(64)
            descriptor = ir.GlobalVariable(lower.module, ir.ArrayType(word, 6),
                                           "__pcc_java_object_descriptor_" + owner.encode().hex())
            descriptor.linkage = "private"
            descriptor.global_constant = True
            descriptor.initializer = ir.Constant(descriptor.value_type, [
                ir.Constant(word, n) for n in (1, 4 * scalar_count, 0, 4 if scalar_count else 1, reference_count, 0)])
            self.object_descriptors[owner] = descriptor
        if self.allocation_output is None:
            entry = ir.IRBuilder(lower.function.entry_basic_block)
            entry.position_at_start(lower.function.entry_basic_block)
            self.allocation_output = entry.alloca(self.pointer, name="java_object_root_out")
            builder.position_at_end(builder.block)
        allocate = self.external("pcc_rt_managed_alloc", lower.i32,
                                 [self.pointer, ir.IntType(64), self.pointer.as_pointer()])
        status = builder.call(allocate, [builder.bitcast(self.object_descriptors[owner], self.pointer),
                                         ir.Constant(ir.IntType(64), 0), self.allocation_output])
        ready = lower.function.append_basic_block("java_object_allocated")
        failed = lower.function.append_basic_block("java_object_allocation_failed")
        builder.cbranch(builder.icmp_unsigned("==", status, ir.Constant(lower.i32, 0)), ready, failed)
        builder.position_at_end(failed)
        if lower.statics.initializing is not None:
            lower.statics.publish(False)
        if self.allocation_message is None:
            text = b"pcc: Java object allocation failed (shared Java exceptions unavailable)\n\0"
            self.allocation_message = ir.GlobalVariable(lower.module, ir.ArrayType(ir.IntType(8), len(text)),
                                                       "__pcc_java_object_allocation_failure")
            self.allocation_message.linkage = "private"
            self.allocation_message.global_constant = True
            self.allocation_message.initializer = ir.Constant(self.allocation_message.value_type, bytearray(text))
        fatal = self.external("pcc_debug_fatal_py", ir.VoidType(), [self.pointer])
        zero = ir.Constant(lower.i32, 0)
        builder.call(fatal, [builder.gep(self.allocation_message, [zero, zero])])
        builder.unreachable()
        builder.position_at_end(ready)
        # Preserve the actual newly registered root before evaluating any
        # user argument (which may itself allocate or reach a safepoint).
        result = builder.load(self.allocation_output)
        if plan is not None:
            arguments, owners = [], []
            for arg, dtype in zip(node.children, program.constructors[0].parameter_types):
                if isinstance(dtype, ClassType):
                    value = self.own(arg)
                    owners.append(value)
                else:
                    value = lower.coerce(lower.expression(arg), "int")
                arguments.append(value)
            # Resolve the payload only after all possible argument callbacks.
            if scalar_count:
                payload = self.external("pcc_rt_managed_data", self.pointer, [self.pointer])
                base = builder.call(payload, [result])
            for field, offset, index in plan:
                if field.dtype == "int":
                    place = builder.gep(base, [ir.Constant(ir.IntType(64), offset)])
                    builder.store(arguments[index], builder.bitcast(place, lower.i32.as_pointer()), align=4)
                elif isinstance(field.dtype, ClassType):
                    store = self.external("pcc_rt_managed_ref_store", lower.i32,
                                          [self.pointer, ir.IntType(64), self.pointer])
                    status = builder.call(store, [result, ir.Constant(ir.IntType(64), offset), arguments[index]])
                    self.child_failure(status, "java_object_reference_store", [*reversed(owners), result])
                else:
                    self.construct_array_field(node, result, offset, arguments[index], owners)
            for handle in reversed(owners):
                self.drop(handle)
            table = native_constructor_table_plan(program, program.constructors[0], plan)
            if table is not None:
                exp_slot, log_slot, size_index, primitive_index = table
                self.construct_table_loops(result, exp_slot, log_slot, arguments[size_index], arguments[primitive_index])
        return result

    def construct_table_loops(self, parent, exp_slot, log_slot, size, primitive):
        """Only after the current parsed AST's exact bounded recurrence proof."""
        lower = self.lowerer
        builder = lower.builder
        i32, i64 = lower.i32, ir.IntType(64)
        zero, one, two = (ir.Constant(i32, n) for n in (0, 1, 2))
        load = self.external("pcc_rt_managed_ref_load", i32,
                             [self.pointer, i64, self.pointer.as_pointer()])
        scratch = self.child_scratch()
        status = builder.call(load, [parent, ir.Constant(i64, exp_slot), scratch])
        self.child_failure(status, "java_gf_exp_load", [parent])
        exp = builder.load(scratch)
        status = builder.call(load, [parent, ir.Constant(i64, log_slot), scratch])
        self.child_failure(status, "java_gf_log_load", [exp, parent])
        log = builder.load(scratch)
        data = self.external("pcc_rt_managed_data", self.pointer, [self.pointer])
        # Both arrays have independent owning roots, and the collector never
        # moves a payload. No safepoints or calls occur inside either loop.
        exp_data = builder.bitcast(builder.call(data, [exp]), i32.as_pointer())
        log_data = builder.bitcast(builder.call(data, [log]), i32.as_pointer())
        limit = builder.sub(size, one)
        origin = builder.block
        exp_test = lower.function.append_basic_block("java_gf_exp_test")
        exp_body = lower.function.append_basic_block("java_gf_exp_body")
        exp_mask = lower.function.append_basic_block("java_gf_exp_mask")
        exp_next = lower.function.append_basic_block("java_gf_exp_next")
        log_test = lower.function.append_basic_block("java_gf_log_test")
        log_body = lower.function.append_basic_block("java_gf_log_body")
        done = lower.function.append_basic_block("java_gf_done")
        builder.branch(exp_test)
        builder.position_at_end(exp_test)
        index = builder.phi(i32)
        x = builder.phi(i32)
        index.add_incoming(zero, origin)
        x.add_incoming(one, origin)
        builder.cbranch(builder.icmp_signed("<", index, size), exp_body, log_test)
        builder.position_at_end(exp_body)
        builder.store(x, builder.gep(exp_data, [builder.sext(index, i64)]), align=4)
        doubled = builder.mul(x, two)
        builder.cbranch(builder.icmp_signed(">=", doubled, size), exp_mask, exp_next)
        builder.position_at_end(exp_mask)
        reduced = builder.and_(builder.xor(doubled, primitive), limit)
        builder.branch(exp_next)
        builder.position_at_end(exp_next)
        value = builder.phi(i32)
        value.add_incoming(doubled, exp_body)
        value.add_incoming(reduced, exp_mask)
        next_index = builder.add(index, one)
        builder.branch(exp_test)
        index.add_incoming(next_index, exp_next)
        x.add_incoming(value, exp_next)
        builder.position_at_end(log_test)
        log_index = builder.phi(i32)
        log_index.add_incoming(zero, exp_test)
        builder.cbranch(builder.icmp_signed("<", log_index, limit), log_body, done)
        builder.position_at_end(log_body)
        slot = builder.load(builder.gep(exp_data, [builder.sext(log_index, i64)]), align=4)
        builder.store(log_index, builder.gep(log_data, [builder.sext(slot, i64)]), align=4)
        new_log_index = builder.add(log_index, one)
        builder.branch(log_test)
        log_index.add_incoming(new_log_index, log_body)
        builder.position_at_end(done)
        self.drop(log)
        self.drop(exp)

    def child_scratch(self):
        lower = self.lowerer
        if self.child_output is None:
            entry = ir.IRBuilder(lower.function.entry_basic_block)
            entry.position_at_start(lower.function.entry_basic_block)
            self.child_output = entry.alloca(self.pointer, name="java_object_child_out")
            lower.builder.position_at_end(lower.builder.block)
        return self.child_output

    def child_failure(self, status, label, owners):
        lower = self.lowerer
        builder = lower.builder
        ready = lower.function.append_basic_block(label + "_ready")
        failed = lower.function.append_basic_block(label + "_failed")
        builder.cbranch(builder.icmp_unsigned("==", status, ir.Constant(lower.i32, 0)), ready, failed)
        builder.position_at_end(failed)
        for owner in owners:
            self.drop(owner)
        if lower.statics.initializing is not None:
            lower.statics.publish(False)
        message = lower.arrays.failure_message()
        fatal = self.external("pcc_debug_fatal_py", ir.VoidType(), [self.pointer])
        zero = ir.Constant(lower.i32, 0)
        builder.call(fatal, [builder.gep(message, [zero, zero])])
        builder.unreachable()
        builder.position_at_end(ready)

    def construct_array_field(self, node, parent, index, length, owners):
        lower = self.lowerer
        builder = lower.builder
        output = self.child_scratch()
        i64 = ir.IntType(64)
        allocate = self.external("pcc_rt_managed_alloc", lower.i32,
                                 [self.pointer, i64, self.pointer.as_pointer()])
        descriptor = builder.bitcast(lower.arrays.descriptor("int"), self.pointer)
        status = builder.call(allocate, [descriptor, builder.sext(length, i64), output])
        self.child_failure(status, "java_object_array_allocation", [*reversed(owners), parent])
        child = builder.load(output)
        store = self.external("pcc_rt_managed_ref_store", lower.i32, [self.pointer, i64, self.pointer])
        status = builder.call(store, [parent, ir.Constant(i64, index), child])
        self.child_failure(status, "java_object_array_store", [child, *reversed(owners), parent])
        # The parent's real traced edge now owns the child. Retire only
        # the temporary root, never smuggle a raw pointer into the payload.
        self.drop(child)

    def read_array_field_length(self, node):
        lower = self.lowerer
        builder = lower.builder
        binding, field = node.symbol
        from .source_native_statics import known_nonnull_nominal
        from .source_static_constructors import native_constructor_plan
        program = next(p for p in lower.programs if p.name == lower.method.owner)
        qualifier, member, suffix = node.value.split(".")
        if len(program.constructors) != 1:
            node.token.error("unproven native array field constructor", code="java.unsupported.constructor-execution")
        # Both nominal references and arrays occupy the descriptor's same
        # traced slot plane. Filtering arrays before assigning indices can
        # load a nominal object rather than the actual array.
        plan = native_constructor_plan(program, program.constructors[0])
        indices = [index for f, index, _ in plan or () if f is field]
        if (suffix != "length" or len(indices) != 1 or field.dtype != ArrayType("int")
                or node.dtype != "int" or field.token.text != member
                or binding.field.token.text != qualifier or binding.field.owner != program.name
                or binding.field.native_storage is not binding or not known_nonnull_nominal(binding)
                or binding.dtype != ClassType(program.name)):
            node.token.error("unproven native array field length", code="java.unsupported.array-storage")
        parent = builder.load(lower.statics.slot(binding))
        output = self.child_scratch()
        i64 = ir.IntType(64)
        load = self.external("pcc_rt_managed_ref_load", lower.i32,
                             [self.pointer, i64, self.pointer.as_pointer()])
        status = builder.call(load, [parent, ir.Constant(i64, indices[0]), output])
        self.child_failure(status, "java_object_array_load", [])
        child = builder.load(output)
        count = self.external("pcc_rt_managed_element_count", i64, [self.pointer])
        length = builder.call(count, [child])
        self.drop(child)
        return builder.trunc(length, lower.i32)

    def read_reference_field(self, node):
        lower = self.lowerer
        builder = lower.builder
        binding, field = node.symbol
        from .source_native_statics import known_nonnull_nominal
        from .source_static_constructors import native_constructor_plan
        program = next(p for p in lower.programs if p.name == lower.method.owner)
        qualifier, member = node.value.split(".")
        if len(program.constructors) != 1:
            node.token.error("unproven native reference field constructor", code="java.unsupported.constructor-execution")
        plan = native_constructor_plan(program, program.constructors[0])
        indices = [index for f, index, _ in plan or () if f is field]
        if (len(indices) != 1 or not isinstance(field.dtype, ClassType)
                or node.dtype != field.dtype or field.token.text != member
                or binding.field.token.text != qualifier or binding.field.owner != program.name
                or binding.field.native_storage is not binding or not known_nonnull_nominal(binding)
                or binding.dtype != ClassType(program.name)):
            node.token.error("unproven native reference field read", code="java.unsupported.instance-methods")
        parent = builder.load(lower.statics.slot(binding))
        output = self.child_scratch()
        i64 = ir.IntType(64)
        load = self.external("pcc_rt_managed_ref_load", lower.i32,
                             [self.pointer, i64, self.pointer.as_pointer()])
        status = builder.call(load, [parent, ir.Constant(i64, indices[0]), output])
        self.child_failure(status, "java_object_reference_load", [])
        # ref_load acquires a separate owner, including the permitted null result.
        return builder.load(output)

    def read_scalar_field(self, node):
        lower = self.lowerer
        builder = lower.builder
        binding, field = node.symbol
        from .source_native_statics import known_nonnull_nominal
        program = next(p for p in lower.programs if p.name == lower.method.owner)
        qualifier, member = node.value.split(".")
        fields = tuple(f for f in program.fields if "static" not in f.modifiers and f.dtype == "int")
        offsets = [4*i for i,f in enumerate(fields) if f is field]
        if (len(offsets) != 1 or field.dtype != "int" or field.token.text != member
                or binding.field.token.text != qualifier or binding.field.owner != program.name
                or binding.field.native_storage is not binding
                or not known_nonnull_nominal(binding)
                or binding.dtype != ClassType(program.name)):
            node.token.error("unproven native scalar field read", code="java.unsupported.instance-methods")
        handle = builder.load(lower.statics.slot(binding))
        payload = self.external("pcc_rt_managed_data", self.pointer, [self.pointer])
        address = builder.gep(builder.call(payload, [handle]), [ir.Constant(ir.IntType(64), offsets[0])])
        return builder.load(builder.bitcast(address, lower.i32.as_pointer()), align=4)

    def drop(self, value):
        drop = self.external("pcc_rt_managed_drop", ir.VoidType(), [self.pointer])
        self.lowerer.builder.call(drop, [value])

    def call(self, node):
        """Left-to-right evaluation, preserving each owning temporary through
        invocation. The callee cannot transfer any of these borrowed roots."""
        lower = self.lowerer
        singleton = [i for i, expression in enumerate(node.children)
                     if expression.kind == "native_singleton_array_argument"]
        initializer = None
        if singleton:
            from .source_native_arrays import checked_singleton_argument
            from .source_types import DECLARED, select_method, widening
            method = node.symbol
            current_method = getattr(lower, "method", None)
            owner = current_method.owner if current_method is not None else None
            program = next((p for p in lower.programs if p.name == owner), None)
            if (singleton != [len(node.children) - 1] or lower.statics.initializing is not None
                    or program is None or not any(candidate is method for candidate in program.methods)
                    or method.owner != owner or "static" not in method.modifiers
                    or node.value != method.token.text or node.token.text != method.token.text
                    or node.dtype != method.result or len(method.parameter_types) != len(node.children)
                    or method.parameter_types[-1] != ArrayType("int")
                    or any(dtype not in DECLARED for dtype in method.parameter_types[:-1])
                    or any(expression.dtype not in DECLARED or not widening(expression.dtype, dtype)
                           for expression, dtype in zip(node.children[:-1], method.parameter_types[:-1]))):
                node.token.error("unproven final native singleton array argument binding",
                                 code="java.unsupported.array-storage")
            initializer = checked_singleton_argument(node.children[-1])
            methods = {(candidate.token.text, candidate.parameter_types):candidate for candidate in program.methods}
            if len(methods) != len(program.methods) or select_method(methods, node) is not method:
                node.token.error("unproven final native singleton array argument overload",
                                 code="java.unsupported.array-storage")
        arguments, temporaries = [], []
        for expression, dtype in zip(node.children, node.symbol.parameter_types):
            if expression.kind == "native_singleton_array_argument":
                # All earlier arguments are scalar and have been evaluated.
                # Scratch is an out cell, not a root: load the independently
                # owned handle only after successful allocation, keep it
                # through the borrowed call, then retire it exactly once.
                slot = self.child_scratch()
                lower.arrays.allocate_initializer(expression.token, dtype, initializer, slot)
                value = lower.builder.load(slot)
                temporaries.append(value)
            elif reference(dtype):
                value, owner = self.value(expression)
                if owner:
                    temporaries.append(value)
            else:
                value = lower.to_abi(lower.expression(expression), dtype)
            arguments.append(value)
        key = (node.symbol.owner, node.symbol.token.text, node.symbol.descriptor)
        result = lower.builder.call(lower.functions[key], arguments)
        for value in reversed(temporaries):
            self.drop(value)
        return result

    def value(self, node):
        """Return (handle, owns) for one evaluated expression."""
        self.select(node.token)
        lower = self.lowerer
        while node.kind == "group":
            node = node.children[0]
        if node.kind == "null":
            return ir.Constant(self.pointer, None), False
        if node.kind == "name":
            return lower.builder.load(lower.statics.slot(node.symbol)), False
        if node.kind == "native_instance_reference":
            return self.read_reference_field(node), True
        if node.kind == "call":
            return self.call(node), True
        if node.kind == "class_new":
            return self.construct_empty(node), True
        if node.kind == "conditional":
            condition, yes, no = node.children
            builder = lower.builder
            value = lower.expression(condition)
            yes_block = lower.function.append_basic_block("java_ref_yes")
            no_block = lower.function.append_basic_block("java_ref_no")
            done = lower.function.append_basic_block("java_ref_join")
            builder.cbranch(value, yes_block, no_block)
            incoming = []
            for block, arm in ((yes_block, yes), (no_block, no)):
                builder.position_at_end(block)
                incoming.append((self.own(arm), builder.block))
                builder.branch(done)
            builder.position_at_end(done)
            result = builder.phi(self.pointer)
            for incoming_value, block in incoming:
                result.add_incoming(incoming_value, block)
            return result, True
        raise AssertionError("unsupported managed reference expression " + node.kind)

    def own(self, node):
        value, owns = self.value(node)
        return value if owns or node.dtype == "null" else self.borrowed_copy(value)

    def identity(self, node):
        lower = self.lowerer
        left, own_left = self.value(node.children[0])
        right, own_right = self.value(node.children[1])
        compare = self.external("pcc_rt_managed_identity_equal", lower.i32, [self.pointer, self.pointer])
        same = lower.builder.call(compare, [left, right])
        if own_right:
            self.drop(right)
        if own_left:
            self.drop(left)
        return lower.builder.icmp_unsigned("!=" if node.value == "==" else "==", same,
                                           ir.Constant(lower.i32, 0))
