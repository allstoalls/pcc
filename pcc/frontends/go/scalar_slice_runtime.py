"""Opt-in Go scalar backing calls to the shared managed envelope.

This does not wire up Go values, mutation, roots, or result lowering. Callers
must consume allocation status and adopt an owning handle before exposing
payload. The default Go compiler and default runtime build never select it.
"""
from pcc.ir.compat import ir
from pcc.driver.cli_program_link import is_program_target
from pcc.support.managed_objects import ManagedContractError, pointer_map
from .managed_objects import MAX_BOUNDED_BYTE_OWNER, scalar_slice_backing_plan


# Existing pcc_shared_managed.h status, not a Go panic or error value.
_OVERFLOW = 2
_BAD_LAYOUT = 3


class ScalarSliceRuntime:
    """One module's immutable runtime-v1 descriptors and exact allocation ABI."""

    def __init__(self, module):
        if not is_program_target(module.triple):
            raise ManagedContractError("no Go slice storage for " + str(module.triple))
        self.module = module
        self.descriptors = {}
        self.first_appends = {}
        self.full_appends = {}
        self.in_capacity_appends = {}
        self.state_appends = {}
        self.byte_copies = {}

    def descriptor(self, element):
        layout = scalar_slice_backing_plan(element).layout
        if element not in self.descriptors:
            refs = pointer_map(layout, pointer_size=8)
            if (refs.element is None or refs.owned or refs.borrowed or refs.update_only
                    or refs.element.owned or refs.element.borrowed or refs.element.update_only):
                raise ManagedContractError("scalar slice descriptor cannot contain reference slots")
            i64 = ir.IntType(64)
            storage = ir.GlobalVariable(self.module, ir.ArrayType(i64, 6),
                                        "__pcc_go_scalar_backing_" + element)
            storage.linkage = "private"
            storage.global_constant = True
            # ABI v1: version, fixed/element payload, alignment, fixed/element refs.
            values = (1, refs.fixed_size, refs.element_stride, refs.alignment, 0, 0)
            storage.initializer = ir.Constant(storage.value_type, [ir.Constant(i64, n) for n in values])
            self.descriptors[element] = storage
        return self.descriptors[element]

    def _matching_function(self, name, signature):
        existing = self.module.globals.get(name)
        if existing is not None and (not isinstance(existing, ir.Function)
                                     or existing.function_type != signature):
            raise ManagedContractError("incompatible shared managed ABI: " + name)
        return existing

    def allocate(self, builder, element, count, output):
        """Emit status = alloc(descriptor, i64 count, handle **out)."""
        pointer = ir.IntType(8).as_pointer()
        i64 = ir.IntType(64)
        if (builder.block.function.module is not self.module or
                count.type != i64 or output.type != pointer.as_pointer()):
            raise ManagedContractError("scalar slice allocation requires its module, i64 count and handle output")
        signature = ir.FunctionType(ir.IntType(32), [pointer, i64, pointer.as_pointer()])
        name = "pcc_rt_managed_alloc"
        existing = self._matching_function(name, signature)
        desc = self.descriptor(element)
        alloc = existing if existing is not None else ir.Function(self.module, signature, name)
        return builder.call(alloc, [builder.bitcast(desc, pointer), count, output])

    def first_append_function(self, element):
        """Nil plus one scalar, returning status and an owning result handle.

        The caller adopts this new handle and uses an offset/length/capacity
        of 0/1/1. Output must not alias a prior live handle or managed payload.
        Failure leaves output untouched. No safepoint follows data-address
        resolution, and the helper never leaks its temporary handle slot.
        """
        layout = scalar_slice_backing_plan(element).layout
        if element in self.first_appends:
            return self.first_appends[element]
        pointer = ir.IntType(8).as_pointer()
        handle_out = pointer.as_pointer()
        i32 = ir.IntType(32)
        i64 = ir.IntType(64)
        word = ir.IntType(8 * layout.element_stride)
        self._matching_function("pcc_rt_managed_alloc", ir.FunctionType(i32, [pointer, i64, handle_out]))
        data_type = ir.FunctionType(pointer, [pointer])
        data_name = "pcc_rt_managed_data"
        data = self._matching_function(data_name, data_type)
        fn = ir.Function(self.module, ir.FunctionType(i32, [word, handle_out]),
                         "__pcc_go_scalar_append_first_" + element)
        fn.linkage = "internal"
        value, output = fn.args
        builder = ir.IRBuilder(fn.append_basic_block("entry"))
        allocate = fn.append_basic_block("scalar_append_allocate")
        invalid = fn.append_basic_block("scalar_append_invalid")
        ready = fn.append_basic_block("scalar_append_ready")
        done = fn.append_basic_block("scalar_append_done")
        builder.cbranch(builder.icmp_unsigned("==", output, ir.Constant(handle_out, None)), invalid, allocate)
        builder.position_at_end(invalid)
        builder.ret(ir.Constant(i32, _BAD_LAYOUT))
        builder.position_at_end(allocate)
        temporary = builder.alloca(pointer)
        status = self.allocate(builder, element, ir.Constant(i64, 1), temporary)
        builder.cbranch(builder.icmp_unsigned("==", status, ir.Constant(i32, 0)), ready, done)
        builder.position_at_end(ready)
        owner = builder.load(temporary)
        if data is None:
            data = ir.Function(self.module, data_type, data_name)
        payload = builder.call(data, [owner])
        builder.store(value, builder.bitcast(payload, word.as_pointer()))
        builder.store(owner, output)
        builder.branch(done)
        builder.position_at_end(done)
        builder.ret(status)
        self.first_appends[element] = fn
        return fn

    def full_append_function(self, element):
        """Grow only a base view whose logical length equals its allocation.

        The caller keeps the source handle alive and passes a separate output
        slot. Success returns a newly owned backing; the old owner and its
        aliases remain unchanged. Logical result length is old count + 1,
        irrespective of spare capacity. No source payload address is held
        across the managed allocation.
        """
        layout = scalar_slice_backing_plan(element).layout
        if element in self.full_appends:
            return self.full_appends[element]
        pointer = ir.IntType(8).as_pointer()
        handle_out = pointer.as_pointer()
        i32 = ir.IntType(32)
        i64 = ir.IntType(64)
        stride = layout.element_stride
        word = ir.IntType(8 * stride)
        self._matching_function("pcc_rt_managed_alloc", ir.FunctionType(i32, [pointer, i64, handle_out]))
        externals = {
            "pcc_rt_managed_descriptor": ir.FunctionType(pointer, [pointer]),
            "pcc_rt_managed_element_count": ir.FunctionType(i64, [pointer]),
            "pcc_rt_managed_data": ir.FunctionType(pointer, [pointer]),
            "memcpy": ir.FunctionType(pointer, [pointer, pointer, i64]),
        }
        bindings = {name: self._matching_function(name, signature) for name, signature in externals.items()}
        for name, signature in externals.items():
            if bindings[name] is None:
                bindings[name] = ir.Function(self.module, signature, name)
        descriptor = self.descriptor(element)
        fn = ir.Function(self.module, ir.FunctionType(i32, [pointer, word, handle_out]),
                         "__pcc_go_scalar_append_full_" + element)
        fn.linkage = "internal"
        source, value, output = fn.args
        builder = ir.IRBuilder(fn.append_basic_block("entry"))
        classify = fn.append_basic_block("scalar_grow_classify")
        count_block = fn.append_basic_block("scalar_grow_count")
        invalid = fn.append_basic_block("scalar_grow_invalid")
        overflow = fn.append_basic_block("scalar_grow_overflow")
        allocate = fn.append_basic_block("scalar_grow_allocate")
        ready = fn.append_basic_block("scalar_grow_ready")
        done = fn.append_basic_block("scalar_grow_done")
        bad = builder.or_(builder.icmp_unsigned("==", source, ir.Constant(pointer, None)),
                          builder.icmp_unsigned("==", output, ir.Constant(handle_out, None)))
        builder.cbranch(bad, invalid, classify)
        builder.position_at_end(classify)
        identity = builder.call(bindings["pcc_rt_managed_descriptor"], [source])
        matches = builder.icmp_unsigned("==", identity, builder.bitcast(descriptor, pointer))
        builder.cbranch(matches, count_block, invalid)
        builder.position_at_end(invalid)
        builder.ret(ir.Constant(i32, _BAD_LAYOUT))
        builder.position_at_end(count_block)
        count = builder.call(bindings["pcc_rt_managed_element_count"], [source])
        # This bounds compiler-side scalar indexing and multiplication. The
        # allocator separately checks descriptor/header alignment overhead.
        maximum = ((1 << 63) - 1) // stride
        builder.cbranch(builder.icmp_unsigned("<", count, ir.Constant(i64, maximum)), allocate, overflow)
        builder.position_at_end(overflow)
        builder.ret(ir.Constant(i32, _OVERFLOW))
        builder.position_at_end(allocate)
        next_length = builder.add(count, ir.Constant(i64, 1))
        can_double = builder.icmp_unsigned("<=", count, ir.Constant(i64, maximum // 2))
        nonempty = builder.icmp_unsigned("!=", count, ir.Constant(i64, 0))
        capacity = builder.select(builder.and_(can_double, nonempty),
                                  builder.mul(count, ir.Constant(i64, 2)), next_length)
        temporary = builder.alloca(pointer)
        status = self.allocate(builder, element, capacity, temporary)
        builder.cbranch(builder.icmp_unsigned("==", status, ir.Constant(i32, 0)), ready, done)
        builder.position_at_end(ready)
        owner = builder.load(temporary)
        payload = builder.call(bindings["pcc_rt_managed_data"], [owner])
        old_payload = builder.call(bindings["pcc_rt_managed_data"], [source])
        size = builder.mul(count, ir.Constant(i64, stride))
        builder.call(bindings["memcpy"], [payload, old_payload, size])
        slot = builder.gep(builder.bitcast(payload, word.as_pointer()), [count])
        builder.store(value, slot)
        builder.store(owner, output)
        builder.branch(done)
        builder.position_at_end(done)
        builder.ret(status)
        self.full_appends[element] = fn
        return fn

    def in_capacity_append_function(self, element):
        """Write a scalar in a zero-offset view without changing its owner.

        The supplied logical length is the first unused element in this view,
        not stored as shared backing metadata. Advance that view's length only
        after success. This helper neither allocates nor grows a full backing.
        """
        layout = scalar_slice_backing_plan(element).layout
        if element in self.in_capacity_appends:
            return self.in_capacity_appends[element]
        pointer = ir.IntType(8).as_pointer()
        i32 = ir.IntType(32)
        i64 = ir.IntType(64)
        word = ir.IntType(8 * layout.element_stride)
        externals = {
            "pcc_rt_managed_descriptor": ir.FunctionType(pointer, [pointer]),
            "pcc_rt_managed_element_count": ir.FunctionType(i64, [pointer]),
            "pcc_rt_managed_data": ir.FunctionType(pointer, [pointer]),
        }
        bindings = {name: self._matching_function(name, signature) for name, signature in externals.items()}
        for name, signature in externals.items():
            if bindings[name] is None:
                bindings[name] = ir.Function(self.module, signature, name)
        descriptor = self.descriptor(element)
        fn = ir.Function(self.module, ir.FunctionType(i32, [pointer, i64, word]),
                         "__pcc_go_scalar_append_in_capacity_" + element)
        fn.linkage = "internal"
        owner, length, value = fn.args
        builder = ir.IRBuilder(fn.append_basic_block("entry"))
        classify = fn.append_basic_block("scalar_in_capacity_classify")
        bounds = fn.append_basic_block("scalar_in_capacity_bounds")
        invalid = fn.append_basic_block("scalar_in_capacity_invalid")
        write = fn.append_basic_block("scalar_in_capacity_write")
        builder.cbranch(builder.icmp_unsigned("==", owner, ir.Constant(pointer, None)), invalid, classify)
        builder.position_at_end(classify)
        identity = builder.call(bindings["pcc_rt_managed_descriptor"], [owner])
        matches = builder.icmp_unsigned("==", identity, builder.bitcast(descriptor, pointer))
        builder.cbranch(matches, bounds, invalid)
        builder.position_at_end(bounds)
        capacity = builder.call(bindings["pcc_rt_managed_element_count"], [owner])
        builder.cbranch(builder.icmp_unsigned("<", length, capacity), write, invalid)
        builder.position_at_end(invalid)
        builder.ret(ir.Constant(i32, _BAD_LAYOUT))
        builder.position_at_end(write)
        payload = builder.call(bindings["pcc_rt_managed_data"], [owner])
        slot = builder.gep(builder.bitcast(payload, word.as_pointer()), [length])
        builder.store(value, slot)
        builder.ret(ir.Constant(i32, 0))
        self.in_capacity_appends[element] = fn
        return fn

    def append_owned_state_function(self, element):
        """Append to a caller-owned, zero-offset (handle, length) state.

        The two distinct metadata slots are not managed payload. A live
        non-nil slot owns one handle; an empty nil state has length zero.
        A failed transition leaves both slots and every live handle intact.
        On replacement, aliases must have their own acquired handles.
        """
        layout = scalar_slice_backing_plan(element).layout
        if element in self.state_appends:
            return self.state_appends[element]
        pointer = ir.IntType(8).as_pointer()
        i32, i64 = ir.IntType(32), ir.IntType(64)
        handle_out, length_out = pointer.as_pointer(), i64.as_pointer()
        word = ir.IntType(8 * layout.element_stride)
        drop_name = "pcc_rt_managed_drop"
        drop_type = ir.FunctionType(ir.VoidType(), [pointer])
        drop = self._matching_function(drop_name, drop_type)
        first = self.first_append_function(element)
        full = self.full_append_function(element)
        within = self.in_capacity_append_function(element)
        if drop is None:
            drop = ir.Function(self.module, drop_type, drop_name)
        count = self.module.globals["pcc_rt_managed_element_count"]
        fn = ir.Function(self.module, ir.FunctionType(i32, [handle_out, length_out, word]),
                         "__pcc_go_scalar_append_owned_" + element)
        fn.linkage = "internal"
        owner_slot, length_slot, value = fn.args
        builder = ir.IRBuilder(fn.append_basic_block("entry"))
        inspect = fn.append_basic_block("scalar_state_inspect")
        nil = fn.append_basic_block("scalar_state_nil")
        capped = fn.append_basic_block("scalar_state_capped")
        valid_capacity = fn.append_basic_block("scalar_state_valid_capacity")
        initial = fn.append_basic_block("scalar_state_initial")
        growth = fn.append_basic_block("scalar_state_growth")
        exchange = fn.append_basic_block("scalar_state_exchange")
        publish = fn.append_basic_block("scalar_state_publish")
        replacement_done = fn.append_basic_block("scalar_state_replacement_done")
        reuse = fn.append_basic_block("scalar_state_reuse")
        reusing = fn.append_basic_block("scalar_state_reusing")
        reuse_done = fn.append_basic_block("scalar_state_reuse_done")
        invalid = fn.append_basic_block("scalar_state_invalid")
        overlapping = builder.icmp_unsigned("==", owner_slot, builder.bitcast(length_slot, handle_out))
        missing = builder.or_(builder.icmp_unsigned("==", owner_slot, ir.Constant(handle_out, None)),
                              builder.icmp_unsigned("==", length_slot, ir.Constant(length_out, None)))
        builder.cbranch(builder.or_(overlapping, missing), invalid, inspect)
        builder.position_at_end(inspect)
        old = builder.load(owner_slot)
        length = builder.load(length_slot)
        temporary = builder.alloca(pointer)
        builder.cbranch(builder.icmp_unsigned("==", old, ir.Constant(pointer, None)), nil, capped)
        builder.position_at_end(nil)
        builder.cbranch(builder.icmp_unsigned("==", length, ir.Constant(i64, 0)), initial, invalid)
        builder.position_at_end(capped)
        capacity = builder.call(count, [old])
        builder.cbranch(builder.icmp_unsigned(">", length, capacity), invalid, valid_capacity)
        builder.position_at_end(valid_capacity)
        builder.cbranch(builder.icmp_unsigned("==", length, capacity), growth, reuse)
        builder.position_at_end(initial)
        initial_status = builder.call(first, [value, temporary])
        builder.branch(exchange)
        builder.position_at_end(growth)
        growth_status = builder.call(full, [old, value, temporary])
        builder.branch(exchange)
        builder.position_at_end(exchange)
        replacement_status = builder.phi(i32)
        replacement_status.add_incoming(initial_status, initial)
        replacement_status.add_incoming(growth_status, growth)
        builder.cbranch(builder.icmp_unsigned("==", replacement_status, ir.Constant(i32, 0)),
                        publish, replacement_done)
        builder.position_at_end(publish)
        builder.store(builder.load(temporary), owner_slot)
        builder.store(builder.add(length, ir.Constant(i64, 1)), length_slot)
        builder.call(drop, [old])
        builder.branch(replacement_done)
        builder.position_at_end(replacement_done)
        builder.ret(replacement_status)
        builder.position_at_end(reuse)
        reuse_status = builder.call(within, [old, length, value])
        builder.cbranch(builder.icmp_unsigned("==", reuse_status, ir.Constant(i32, 0)), reusing, reuse_done)
        builder.position_at_end(reusing)
        builder.store(builder.add(length, ir.Constant(i64, 1)), length_slot)
        builder.branch(reuse_done)
        builder.position_at_end(reuse_done)
        builder.ret(reuse_status)
        builder.position_at_end(invalid)
        builder.ret(ir.Constant(i32, _BAD_LAYOUT))
        self.state_appends[element] = fn
        return fn

    def copy_stack_bytes_function(self, maximum):
        """Copy a proved live stack byte view into a new owning result.

        The caller must keep the original stack view live and at least length
        bytes long. Success exposes only the new owner, never a derived stack
        pointer. An empty copy may use a null input; it does not call memcpy.
        """
        if type(maximum) is not int or not 0 <= maximum <= MAX_BOUNDED_BYTE_OWNER:
            raise ManagedContractError("invalid bounded stack byte capacity")
        if maximum in self.byte_copies:
            return self.byte_copies[maximum]
        pointer = ir.IntType(8).as_pointer()
        i32, i64 = ir.IntType(32), ir.IntType(64)
        handle_out = pointer.as_pointer()
        self._matching_function("pcc_rt_managed_alloc", ir.FunctionType(i32, [pointer, i64, handle_out]))
        definitions = {
            "pcc_rt_managed_data": ir.FunctionType(pointer, [pointer]),
            "memcpy": ir.FunctionType(pointer, [pointer, pointer, i64]),
        }
        bindings = {name: self._matching_function(name, signature) for name, signature in definitions.items()}
        for name, signature in definitions.items():
            if bindings[name] is None:
                bindings[name] = ir.Function(self.module, signature, name)
        fn = ir.Function(self.module, ir.FunctionType(i32, [pointer, i64, handle_out]),
                         "__pcc_go_copy_stack_bytes_" + str(maximum))
        fn.linkage = "internal"
        source, length, output = fn.args
        builder = ir.IRBuilder(fn.append_basic_block("entry"))
        invalid = fn.append_basic_block("byte_copy_invalid")
        allocate = fn.append_basic_block("byte_copy_allocate")
        ready = fn.append_basic_block("byte_copy_ready")
        copy = fn.append_basic_block("byte_copy_nonempty")
        publish = fn.append_basic_block("byte_copy_publish")
        done = fn.append_basic_block("byte_copy_done")
        zero = ir.Constant(i64, 0)
        nonempty = builder.icmp_unsigned("!=", length, zero)
        missing_source = builder.and_(nonempty, builder.icmp_unsigned("==", source, ir.Constant(pointer, None)))
        missing_output = builder.icmp_unsigned("==", output, ir.Constant(handle_out, None))
        exceeds = builder.icmp_unsigned(">", length, ir.Constant(i64, maximum))
        builder.cbranch(builder.or_(exceeds, builder.or_(missing_source, missing_output)), invalid, allocate)
        builder.position_at_end(invalid)
        builder.ret(ir.Constant(i32, _BAD_LAYOUT))
        builder.position_at_end(allocate)
        temporary = builder.alloca(pointer)
        status = self.allocate(builder, "uint8", length, temporary)
        builder.cbranch(builder.icmp_unsigned("==", status, ir.Constant(i32, 0)), ready, done)
        builder.position_at_end(ready)
        owner = builder.load(temporary)
        builder.cbranch(nonempty, copy, publish)
        builder.position_at_end(copy)
        data = builder.call(bindings["pcc_rt_managed_data"], [owner])
        builder.call(bindings["memcpy"], [data, source, length])
        builder.branch(publish)
        builder.position_at_end(publish)
        builder.store(owner, output)
        builder.branch(done)
        builder.position_at_end(done)
        builder.ret(status)
        self.byte_copies[maximum] = fn
        return fn


def compile_scalar_first_append_entry(units, *, function_name, target_triple):
    """Lower a checked complete producer through the explicit foreign entry.

    The generated symbol uses the Go linkage encoder, while its temporary
    ingress ABI is the shared result handle (status, out handle), not a Go
    slice return ABI. Regular package lowering does not call this function.
    """
    from .diagnostics import UnsupportedGo
    from .lowering import function_symbol
    from .packages import parse_package
    from .slice_proof import closed_scalar_first_append

    program = parse_package(units, require_main=False)
    proof = closed_scalar_first_append(program, function_name)
    if proof is None:
        token = (program.functions[0].token if len(program.functions) == 1 else program.token)
        raise UnsupportedGo(token, "go.unsupported.slice-storage",
                            "closed scalar first append requires a nil slice local and one scalar builtin append")
    module = ir.Module(name="go_scalar_slice_entry")
    module.triple = target_triple
    helper = ScalarSliceRuntime(module).first_append_function(proof.element)
    symbol = function_symbol(proof.token.text)
    fn = ir.Function(module, helper.function_type, symbol)
    builder = ir.IRBuilder(fn.append_basic_block("entry"))
    builder.ret(builder.call(helper, list(fn.args)))
    return module, symbol


def compile_scalar_append_loop_entry(units, *, function_name, target_triple):
    """Opt-in foreign status/owner/length result for one proved Go loop."""
    from .diagnostics import UnsupportedGo
    from .lowering import function_symbol
    from .packages import parse_package
    from .slice_proof import closed_scalar_append_loop

    program = parse_package(units, require_main=False)
    proof = closed_scalar_append_loop(program, function_name)
    if proof is None:
        token = (program.functions[0].token if len(program.functions) == 1 else program.token)
        raise UnsupportedGo(token, "go.unsupported.slice-storage",
                            "scalar append loop requires a zero-origin uint32 loop and sole nil slice owner")

    module = ir.Module(name="go_scalar_append_loop")
    module.triple = target_triple
    runtime = ScalarSliceRuntime(module)
    append = runtime.append_owned_state_function("uintptr")
    drop = module.globals["pcc_rt_managed_drop"]
    pointer = ir.IntType(8).as_pointer()
    i32, i64 = ir.IntType(32), ir.IntType(64)
    handle_out, length_out = pointer.as_pointer(), i64.as_pointer()
    symbol = function_symbol(proof.token.text)
    fn = ir.Function(module, ir.FunctionType(i32, [i32, handle_out, length_out]), symbol)
    count, owner_out, size_out = fn.args
    builder = ir.IRBuilder(fn.append_basic_block("entry"))
    init = fn.append_basic_block("scalar_loop_init")
    header = fn.append_basic_block("scalar_loop_header")
    body = fn.append_basic_block("scalar_loop_append")
    next_index = fn.append_basic_block("scalar_loop_next")
    failed = fn.append_basic_block("scalar_loop_failed")
    publish = fn.append_basic_block("scalar_loop_publish")
    invalid = fn.append_basic_block("scalar_loop_invalid")
    overlap = builder.icmp_unsigned("==", owner_out, builder.bitcast(size_out, handle_out))
    missing = builder.or_(builder.icmp_unsigned("==", owner_out, ir.Constant(handle_out, None)),
                          builder.icmp_unsigned("==", size_out, ir.Constant(length_out, None)))
    builder.cbranch(builder.or_(overlap, missing), invalid, init)
    builder.position_at_end(init)
    owner = builder.alloca(pointer)
    size = builder.alloca(i64)
    builder.store(ir.Constant(pointer, None), owner)
    builder.store(ir.Constant(i64, 0), size)
    builder.branch(header)
    builder.position_at_end(header)
    index = builder.phi(i32)
    index.add_incoming(ir.Constant(i32, 0), init)
    builder.cbranch(builder.icmp_unsigned("<", index, count), body, publish)
    builder.position_at_end(body)
    value = builder.zext(index, i64)
    status = builder.call(append, [owner, size, value])
    builder.cbranch(builder.icmp_unsigned("==", status, ir.Constant(i32, 0)), next_index, failed)
    builder.position_at_end(next_index)
    index.add_incoming(builder.add(index, ir.Constant(i32, 1)), next_index)
    builder.branch(header)
    builder.position_at_end(failed)
    builder.call(drop, [builder.load(owner)])
    builder.ret(status)
    builder.position_at_end(publish)
    builder.store(builder.load(owner), owner_out)
    builder.store(builder.load(size), size_out)
    builder.ret(ir.Constant(i32, 0))
    builder.position_at_end(invalid)
    builder.ret(ir.Constant(i32, _BAD_LAYOUT))
    return module, symbol


def compile_bounded_byte_string_entry(units, *, function_name, local, target_triple):
    """Compile a checked bounded source producer to a foreign owning result.

    The normal Go ABI is unchanged. The explicit return is status plus two
    caller-owned out slots (fresh managed handle and byte length). No borrowed
    frame address can be returned. Failure leaves both output slots unchanged.
    """
    from .diagnostics import UnsupportedGo
    from .lowering import function_symbol
    from .managed_objects import FixedByteExtent, byte_backing_plan
    from .packages import parse_package
    from .sema import Analyzer, validate_value_types
    from .slice_lowering import allocate_fixed_byte_span, append_fixed_byte_words
    from .slice_proof import BoundedByteCallerRequest, closed_bounded_byte_string_entry
    from .types import SliceType

    program = parse_package(units, require_main=False)
    request = BoundedByteCallerRequest(function_name, local)
    proof = closed_bounded_byte_string_entry(program, request)
    def gap():
        raise UnsupportedGo(program.token, "go.unsupported.slice-storage",
                            "bounded byte string entry requires a closed scalar source producer")
    if proof is None:
        gap()
    analyzer = Analyzer(program, require_main=False, source_only=True,
                        bounded_byte_callers=(request,))
    analyzer.analyze()
    analyzer.generics.materialize()
    validate_value_types(program, source_only=True)
    analyzer.generics.validate_abstract([program], source_only=True)

    fn, helper, span = proof.function, proof.helper, proof.span
    typed = fn.bounded_byte_proof
    if (analyzer.functions.get(function_name) is not fn
            or analyzer.functions.get(helper.token.text) is not helper
            or helper.byte_append_summary != proof.summary or typed is None
            or typed.allocation is not span.allocation
            or typed.capacity != span.capacity or typed.append_lengths != span.append_lengths
            or typed.views or typed.string_copies != 1
            or len(typed.append_calls) != len(span.append_calls)
            or any(a is not b for a, b in zip(typed.append_calls, span.append_calls))
            or len(typed.copy_returns) != 1 or typed.copy_returns[0] is not span.copy_returns[0]
            or span.allocation.kind != "bounded_byte_make" or span.allocation.type != SliceType("uint8")
            or len(fn.parameters) != len(fn.params)
            or any(parameter.type != "uint32" for parameter in fn.parameters)):
        gap()
    owner_symbols = [symbol for symbol in fn.locals if symbol.token.text == local]
    if len(owner_symbols) != 1 or owner_symbols[0].type != SliceType("uint8"):
        gap()
    owner = owner_symbols[0]
    returned = span.copy_returns[0]
    result = returned.bounded_string_result
    if (returned.kind != "bounded_byte_string_copy" or returned.type != "string"
            or len(returned.args) != 1 or returned.args[0].symbol is not owner
            or result is None or result.maximum != span.capacity
            or result.destination.backing != "managed" or result.destination.offset != 0):
        gap()
    for call, row in zip(span.append_calls, proof.argument_rows):
        if (call.kind != "bounded_byte_append" or call.symbol is not helper
                or call.type != SliceType("uint8") or call.args[0].symbol is not owner
                or len(call.args) != len(row) + 1
                or any(arg.type != "uint32" or arg.symbol is not fn.parameters[index]
                       for arg, index in zip(call.args[1:], row))):
            gap()

    module = ir.Module(name="go_bounded_byte_string_entry")
    module.triple = target_triple
    runtime = ScalarSliceRuntime(module)
    copy = runtime.copy_stack_bytes_function(span.capacity)
    pointer = ir.IntType(8).as_pointer()
    i32, i64 = ir.IntType(32), ir.IntType(64)
    handle_out, length_out = pointer.as_pointer(), i64.as_pointer()
    symbol = function_symbol(fn.token.text)
    entry = ir.Function(module, ir.FunctionType(i32, [i32] * len(fn.params) + [handle_out, length_out]), symbol)
    builder = ir.IRBuilder(entry.append_basic_block("entry"))
    slots = allocate_fixed_byte_span(builder, FixedByteExtent(0, span.capacity, byte_backing_plan()))
    scratch = builder.alloca(pointer)
    owner_out, size_out = entry.args[-2:]
    invalid = entry.append_basic_block("byte_string_invalid")
    work = entry.append_basic_block("byte_string_work")
    publish = entry.append_basic_block("byte_string_publish")
    failed = entry.append_basic_block("byte_string_failed")
    # Compare unsigned magnitudes rather than adding 8 to arbitrary addresses
    # (which could wrap). Both machine-word output spans must be disjoint.
    a, b = builder.ptrtoint(owner_out, i64), builder.ptrtoint(size_out, i64)
    distance = builder.select(builder.icmp_unsigned("<", a, b), builder.sub(b, a), builder.sub(a, b))
    overlap = builder.icmp_unsigned("<", distance, ir.Constant(i64, 8))
    missing = builder.or_(builder.icmp_unsigned("==", owner_out, ir.Constant(handle_out, None)),
                          builder.icmp_unsigned("==", size_out, ir.Constant(length_out, None)))
    builder.cbranch(builder.or_(overlap, missing), invalid, work)
    builder.position_at_end(invalid)
    builder.ret(ir.Constant(i32, _BAD_LAYOUT))
    builder.position_at_end(work)
    for row, length in zip(proof.argument_rows, span.append_lengths):
        slots = append_fixed_byte_words(builder, slots, proof.summary, [entry.args[index] for index in row])
        if slots.extent.length != length:
            gap()
    count = ir.Constant(i64, slots.extent.length)
    source = builder.bitcast(slots.storage, pointer)
    status = builder.call(copy, [source, count, scratch])
    builder.cbranch(builder.icmp_unsigned("==", status, ir.Constant(i32, 0)), publish, failed)
    builder.position_at_end(failed)
    builder.ret(status)
    builder.position_at_end(publish)
    builder.store(builder.load(scratch), owner_out)
    builder.store(count, size_out)
    builder.ret(status)
    return module, symbol
