"""Explicit foreign owner/length ABI for proved exclusive Go []uintptr groups.

Use native managed backing, never a stack pointer or borrowed Go slice header.
The ordinary package ABI is unchanged. This is a qualified component path,
not a full Go runtime, package build, or upstream testing-closure admission.
"""
from hashlib import sha256

from pcc.ir.compat import ir
from .branches import walk
from .diagnostics import UnsupportedGo
from .lowering import Lowerer, ir_type
from .packages import parse_package
from .scalar_slice_runtime import ScalarSliceRuntime, _BAD_LAYOUT, _OVERFLOW
from .sema import Analyzer, validate_value_types
from .slice_proof import scalar_slice_owner_group
from .types import Results, SliceType, is_integer, integer_signed


_POINTER = ir.IntType(8).as_pointer()
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_SLICE = SliceType("uintptr")
_DATA_CACHE_SHA256 = "bbd50f64070d9497f062de27710a17d1aead867054d7dd9143bf063cdcd4fbea"


def _gap(token, detail):
    raise UnsupportedGo(token, "go.unsupported.slice-storage", detail)


def _no_init(analyzer):
    """These entries have no program-initialization owner: never drop an init."""
    if analyzer.init_functions:
        _gap(analyzer.init_functions[0].token,
             "scalar slice entries do not run package init functions")


def _scalar(dtype):
    return dtype in ("void", "bool") or is_integer(dtype)


class _ScalarGroupLowerer(Lowerer):
    """Reuse the ordinary typed scalar/control lowering, with a separate ABI.

    A proved owner is one private (owning handle, logical length) pair. The
    sole result publishes that pair to disjoint foreign out slots, or forwards
    exactly one child call. No ordinary slice value can reach base lowering.
    """

    def __init__(self, program, target, name, entry, proofs, native):
        super().__init__(program, target, name)
        self.entry = entry
        self.proofs = proofs
        self.native = native
        self.runtime = ScalarSliceRuntime(self.module)
        # The source-bound byte result is allocated by its own native object,
        # so this consumer needs only read/data/drop, never the uintptr grow path.
        if any(binding.result_carrier for binding in native.values()):
            self.append = None
            ir.Function(self.module, ir.FunctionType(ir.VoidType(), [_POINTER]), "pcc_rt_managed_drop")
            ir.Function(self.module, ir.FunctionType(_POINTER, [_POINTER]), "pcc_rt_managed_data")
            ir.Function(self.module, ir.FunctionType(_I64, [_POINTER]), "pcc_rt_managed_element_count")
        else:
            self.append = self.runtime.append_owned_state_function("uintptr")
        self.drop = self.module.globals["pcc_rt_managed_drop"]

    def lower(self):
        for source in self.program.functions:
            params = [ir_type(dtype) for _, dtype in source.params]
            if source.scalar_slice_owner_proof is not None:
                params += [_POINTER.as_pointer(), _I64.as_pointer()]
                result = _I32
            else:
                result = ir_type(source.result)
            function = ir.Function(self.module, ir.FunctionType(result, params), source.abi_symbol)
            self.functions[source.abi_symbol] = function
            if source is not self.entry and source.token.text not in self.native:
                function.linkage = "internal"
        for source in self.program.functions:
            if source.library_binding is not None:
                from .standard_library import emit_body
                emit_body(self.functions[source.abi_symbol], source.library_binding)
                continue
            if source.declaration_only:
                if source.token.text not in self.native:
                    _gap(source.token, "unproved scalar helper native declaration")
                continue
            self.lower_body(source)
        return self.module

    def lower_body(self, source):
        self.function = self.functions[source.abi_symbol]
        self.builder = ir.IRBuilder(self.function.append_basic_block("entry"))
        self.labels = {id(statement): self.function.append_basic_block("source_label")
                       for statement in walk(source.body) if statement.kind == "label"}
        self.branch_targets = {}
        self.slots, self.temps, self.saved_values = {}, {}, {}
        self.loops, self.breaks, self.fallthrough = [], [], None
        from .variadics import entry_storage
        self.pack_slots = entry_storage(self, source, ir, ir_type)
        self.source_function = source
        self.proof = source.scalar_slice_owner_proof
        self.consumer = getattr(source, "scalar_slice_consumer_proof", None)
        local_proof = self.proof or self.consumer
        self.slice_type = SliceType(getattr(local_proof, "element", "uintptr"))
        self.owner_symbol = self.owner_slot = self.length_slot = None
        self.visits = [0, 0, 0, 0]
        self.forwarded = []
        for index, expr in enumerate(source.temporaries):
            if isinstance(expr.type, SliceType) and expr.kind not in ("library_array_bytes", "library_string_bytes"):
                _gap(expr.token, "unproved scalar slice temporary")
            if id(expr) not in self.temps:
                self.temps[id(expr)] = self.builder.alloca(ir_type(expr.type), name="array_temp_" + str(index))
        for index, symbol in enumerate(source.locals):
            if isinstance(symbol.type, SliceType):
                if (symbol.type != self.slice_type or local_proof is None or local_proof.owner != symbol.token.text or
                        self.owner_symbol is not None or symbol.parameter):
                    _gap(symbol.token, "unproved scalar slice local")
                self.owner_symbol = symbol
                self.owner_slot = self.builder.alloca(_POINTER, name="slice_owner")
                self.length_slot = self.builder.alloca(_I64, name="slice_length")
                self.builder.store(ir.Constant(_POINTER, None), self.owner_slot)
                self.builder.store(ir.Constant(_I64, 0), self.length_slot)
            else:
                self.slots[symbol] = self.builder.alloca(ir_type(symbol.type), name="local_" + str(index))
        if local_proof is not None and bool(local_proof.owner) != bool(self.owner_symbol):
            _gap(source.token, "proved scalar slice owner did not bind exactly once")
        for symbol, argument in zip(source.parameters, self.function.args):
            self.builder.store(argument, self.slots[symbol])
        self.result_storage = (self.builder.alloca(ir_type(source.result), name="multiple_results")
                               if isinstance(source.result, Results) else None)
        for symbol in source.result_symbols:
            self.builder.store(self.zero(symbol.type), self.slots[symbol])
        if self.proof is not None:
            self.check_output_slots()
        self.statements(source.body)
        if not self.builder.block.is_terminated:
            if source.result == "void":
                if self.consumer is not None:
                    self.retire()
                self.builder.ret_void()
            else:
                self.builder.unreachable()
        if self.proof is not None:
            actual = (*self.visits, tuple(self.forwarded))
            expected = (self.proof.appends, self.proof.length_reads, self.proof.owned_returns,
                        self.proof.nil_returns, self.proof.forwarded_returns)
            if actual != expected:
                _gap(source.token, "lowered scalar slice operations differ from checked source proof")

    def check_output_slots(self):
        b = self.builder
        owner, length = self.function.args[-2:]
        zero = ir.Constant(_I64, 0)
        a, c = b.ptrtoint(owner, _I64), b.ptrtoint(length, _I64)
        distance = b.select(b.icmp_unsigned("<", a, c), b.sub(c, a), b.sub(a, c))
        invalid = b.or_(b.or_(b.icmp_unsigned("==", a, zero), b.icmp_unsigned("==", c, zero)),
                        b.icmp_unsigned("<", distance, ir.Constant(_I64, 8)))
        failed = self.function.append_basic_block("scalar_group_invalid")
        ready = self.function.append_basic_block("scalar_group_ready")
        b.cbranch(invalid, failed, ready)
        b.position_at_end(failed)
        b.ret(ir.Constant(_I32, _BAD_LAYOUT))
        b.position_at_end(ready)

    def current_owner(self, expr):
        return (self.owner_symbol is not None and expr.kind == "name" and
                expr.type == self.slice_type and expr.symbol is self.owner_symbol)

    def retire(self):
        if self.owner_slot is not None:
            self.builder.call(self.drop, [self.builder.load(self.owner_slot)])
            self.builder.store(ir.Constant(_POINTER, None), self.owner_slot)
            self.builder.store(ir.Constant(_I64, 0), self.length_slot)

    def statement(self, statement):
        if self.consumer is not None:
            # The checked AST proof has exactly one acquisition, at entry.
            if (statement.kind == ":=" and len(statement.symbols) == 1
                    and statement.symbols[0] is self.owner_symbol):
                expr = statement.exprs[0]
                if (expr is not self.consumer.acquisition or expr.kind != "call"
                        or expr.symbol.scalar_slice_owner_proof is None or expr.receiver is not None):
                    _gap(expr.token, "consumer acquisition differs from proved managed producer")
                args = self.values(expr.args)
                b = self.builder
                status = b.call(self.functions[expr.symbol.abi_symbol],
                                [*args, self.owner_slot, self.length_slot])
                ready = self.function.append_basic_block("scalar_consumer_acquired")
                failed = self.function.append_basic_block("scalar_consumer_acquire_failed")
                b.cbranch(b.icmp_unsigned("==", status, ir.Constant(_I32, 0)), ready, failed)
                b.position_at_end(failed)
                self.retire()
                if self.consumer.element == "uint8":
                    invalid_length = self.function.append_basic_block("byte_make_invalid_length")
                    other_failure = self.function.append_basic_block("byte_make_other_failure")
                    b.cbranch(b.icmp_unsigned("==", status, ir.Constant(_I32, _OVERFLOW)),
                              invalid_length, other_failure)
                    b.position_at_end(invalid_length)
                    self.builtin_io.text(b"panic: runtime error: makeslice: len out of range\n")
                    self.builtin_io.exit_status(b, 2)
                    b.unreachable()
                    b.position_at_end(other_failure)
                self.builtin_io.text(b"panic: runtime error: managed scalar slice allocation failed\n")
                self.builtin_io.exit_status(b, 2)
                b.unreachable()
                b.position_at_end(ready)
                return
            if statement.kind == "=" and self.consumer.element == "uint8":
                # Only the proof's simple single indexed assignment is admitted.
                # Resolve the managed data address after scalar values are ready.
                if len(statement.targets) != 1 or len(statement.exprs) != 1:
                    _gap(statement.token, "unproved managed byte assignment")
                target = statement.targets[0]
                if (target.kind != "managed_scalar_index" or target.type != "uint8"
                        or len(target.args) != 2 or not self.current_owner(target.args[0])):
                    _gap(statement.token, "unproved managed byte assignment")
                offset = self.expression(target.args[1])
                value = self.expression(statement.exprs[0])
                address = self.checked_index_address(target, offset)
                self.builder.store(value, address)
                return
            if statement.kind == "return":
                # Evaluate values before dropping the exclusive backing.
                # This subset has one unnamed scalar result.
                if len(statement.exprs) != 1:
                    _gap(statement.token, "managed consumer requires one scalar result")
                value = self.expression(statement.exprs[0])
                self.retire()
                self.builder.ret(value)
                return
            return super().statement(statement)
        if self.proof is None:
            return super().statement(statement)
        if statement.kind == "var" and any(s is not None and s.type == _SLICE for s in statement.symbols):
            if (statement.exprs or len(statement.symbols) != 1 or
                    statement.symbols[0] is not self.owner_symbol):
                _gap(statement.token, "unproved scalar slice declaration")
            return  # Entry already owns nil and length zero exactly once.
        if statement.kind == "=" and any(t.type == _SLICE for t in statement.targets):
            if (len(statement.targets) != 1 or not self.current_owner(statement.targets[0]) or
                    len(statement.exprs) != 1):
                _gap(statement.token, "unproved scalar slice assignment")
            expr = statement.exprs[0]
            if (expr.kind != "managed_scalar_append" or expr.type != _SLICE or
                    len(expr.args) != 2 or not self.current_owner(expr.args[0]) or
                    expr.args[1].type != "uintptr"):
                _gap(expr.token, "unproved scalar slice append")
            val = self.expression(expr.args[1])
            b = self.builder
            status = b.call(self.append, [self.owner_slot, self.length_slot, val])
            failed = self.function.append_basic_block("scalar_group_append_failed")
            ready = self.function.append_basic_block("scalar_group_appended")
            b.cbranch(b.icmp_unsigned("==", status, ir.Constant(_I32, 0)), ready, failed)
            b.position_at_end(failed)
            self.retire()
            b.ret(status)
            b.position_at_end(ready)
            self.visits[0] += 1
            return
        if statement.kind == "return":
            if len(statement.exprs) != 1:
                _gap(statement.token, "unproved scalar slice return")
            expr = statement.exprs[0]
            if expr.type != _SLICE:
                _gap(expr.token, "unproved scalar slice result type")
            b = self.builder
            owner_out, length_out = self.function.args[-2:]
            if self.current_owner(expr):
                self.visits[2] += 1
                b.store(b.load(self.owner_slot), owner_out)
                b.store(b.load(self.length_slot), length_out)
            elif expr.kind == "nil":
                self.visits[3] += 1
                self.retire()
                b.store(ir.Constant(_POINTER, None), owner_out)
                b.store(ir.Constant(_I64, 0), length_out)
            elif (expr.kind == "call" and expr.symbol is not None and
                  expr.symbol.scalar_slice_owner_proof is not None and expr.receiver is None and
                  expr.symbol.abi_symbol in self.functions):
                self.forwarded.append(expr.symbol.token.text)
                args = self.values(expr.args)
                self.retire()  # Forward after evaluating any scalar len reads.
                b.ret(b.call(self.functions[expr.symbol.abi_symbol], [*args, owner_out, length_out]))
                return
            else:
                _gap(expr.token, "unproved scalar slice return owner")
            b.ret(ir.Constant(_I32, 0))
            return
        return super().statement(statement)

    def expression(self, expr):
        if expr.kind == "managed_scalar_len":
            if ((self.proof is None and self.consumer is None) or len(expr.args) != 1 or not self.current_owner(expr.args[0])
                    or expr.type != "int"):
                _gap(expr.token, "unproved scalar slice length read")
            self.visits[1] += 1
            return self.builder.load(self.length_slot)
        if expr.kind == "managed_scalar_cap":
            if self.consumer is None or len(expr.args) != 1 or not self.current_owner(expr.args[0]):
                _gap(expr.token, "unproved scalar slice capacity read")
            b = self.builder
            owner = b.load(self.owner_slot)
            nil = self.function.append_basic_block("scalar_consumer_nil_cap")
            live = self.function.append_basic_block("scalar_consumer_live_cap")
            done = self.function.append_basic_block("scalar_consumer_cap_done")
            b.cbranch(b.icmp_unsigned("==", owner, ir.Constant(_POINTER, None)), nil, live)
            b.position_at_end(nil)
            b.branch(done)
            b.position_at_end(live)
            count = b.call(self.module.globals["pcc_rt_managed_element_count"], [owner])
            b.branch(done)
            b.position_at_end(done)
            capacity = b.phi(_I64)
            capacity.add_incoming(ir.Constant(_I64, 0), nil)
            capacity.add_incoming(count, live)
            return capacity
        if expr.kind == "managed_scalar_nil_compare":
            if self.consumer is None or self.consumer.element != "uint8" or not any(
                    self.current_owner(child) for child in expr.args):
                _gap(expr.token, "unproved managed byte nil comparison")
            return self.builder.icmp_unsigned(expr.value, self.builder.load(self.owner_slot),
                                              ir.Constant(_POINTER, None))
        if expr.kind == "managed_scalar_index":
            if self.consumer is None or len(expr.args) != 2 or not self.current_owner(expr.args[0]):
                _gap(expr.token, "unproved scalar slice element read")
            address = self.checked_index_address(expr, self.expression(expr.args[1]))
            return self.builder.load(address)
        if isinstance(expr.type, SliceType) and expr.kind not in ("library_array_bytes", "library_string_bytes"):
            _gap(expr.token, "scalar slice value outside its proved owner operation")
        return super().expression(expr)

    def checked_index_address(self, expr, offset):
        index = expr.args[1]
        b = self.builder
        signed = integer_signed(index.type)
        if offset.type.width < 64:
            offset = (b.sext if signed else b.zext)(offset, _I64)
        length = b.load(self.length_slot)
        ready = self.function.append_basic_block("scalar_consumer_index_ready")
        failed = self.function.append_basic_block("scalar_consumer_index_bad")
        b.cbranch(b.icmp_unsigned("<", offset, length), ready, failed)
        b.position_at_end(failed)
        self.retire()
        self.builtin_io.string_bounds_panic(offset, length, signed=signed, mode="index")
        b.position_at_end(ready)
        owner = b.load(self.owner_slot)
        payload = b.call(self.module.globals["pcc_rt_managed_data"], [owner])
        return b.gep(b.bitcast(payload, ir_type(self.slice_type.element).as_pointer()), [offset])


def _compile(program, function_name, *, target_triple, package_path=None, native=None):
    native = {} if native is None else native
    proof = scalar_slice_owner_group(program)
    if (not proof or function_name not in proof or program.types or program.variables or
            program.imports or program.linknames or any(
                fn.receiver is not None or fn.type_parameters or fn.variadic or
                (fn.declaration_only != (fn.token.text in native)) for fn in program.functions)):
        _gap(program.token, "scalar slice group requires closed exclusive owners and scalar helpers")
    analyzer = Analyzer(program, require_main=False, source_only=True, package_path=package_path,
                        prove_scalar_slice_owners=True, native_functions=native)
    analyzer.analyze()
    _no_init(analyzer)
    analyzer.generics.materialize()
    validate_value_types(program, source_only=True)
    analyzer.generics.validate_abstract([program], source_only=True)
    if set(analyzer.bound_native_functions) != set(native):
        _gap(program.token, "scalar slice group has unbound native declarations")
    for fn in program.functions:
        if (fn.scalar_slice_owner_proof != proof.get(fn.token.text) or
                any(not _scalar(dtype) or dtype == "void" for _, dtype in fn.params) or
                (fn.token.text in proof and fn.result != _SLICE) or
                (fn.token.text not in proof and not (
                    _scalar(fn.result) or isinstance(fn.result, Results) and
                    all(_scalar(dtype) and dtype != "void" for dtype in fn.result.elements)))):
            _gap(fn.token, "scalar slice group has unproved typed helper or result")
    entry = analyzer.functions[function_name]
    lowered = _ScalarGroupLowerer(program, target_triple, function_name, entry, proof, native)
    return lowered.lower(), entry.abi_symbol


def compile_scalar_slice_owner_group_entry(units, *, function_name, target_triple):
    """Compile a complete closed source group to the foreign status/out ABI."""
    program = parse_package(units, require_main=False)
    return _compile(program, function_name, target_triple=target_triple)


def compile_locked_data_cache_entry(data_cache, declarations, assembly, *, target_triple):
    """Exact datacache_x86.go component, with original source-bound CPUID.

    Retain the full original datacache file's four definitions and the actual
    CPUID declaration AST parsed from the pinned original CPU declaration file.
    Other internal/cpu declarations and initialization are NOT admitted here.
    The returned CPUID object must be linked with the managed companion and
    matching ordinary runtime archive; no host tool or synthetic CPU values.
    """
    from pcc.backend.elf_x86_64 import emit_relocatable
    from .native_cpu import emit_locked_cpuid, source_cpuid_binding, CPUID_PACKAGE
    from .source_plan import GoSourcePlanError
    if (any(type(value) is not bytes for value in (data_cache, declarations, assembly))
            or sha256(data_cache).hexdigest() != _DATA_CACHE_SHA256):
        raise GoSourcePlanError("Go original data-cache source identity differs")
    binding = source_cpuid_binding(declarations, assembly, target=target_triple)
    obj = emit_relocatable(emit_locked_cpuid(declarations, assembly, target=target_triple))
    if sha256(obj).hexdigest() != binding.object_sha256:
        raise GoSourcePlanError("Go CPUID companion differs from checked source binding")
    original = parse_package((("src/internal/cpu/datacache_x86.go", data_cache.decode("utf-8")),),
                             require_main=False)
    cpu = parse_package((("src/internal/cpu/cpu_x86.go", declarations.decode("utf-8")),),
                        require_main=False)
    candidates = [fn for fn in cpu.functions if fn.token.text == "cpuid" and fn.declaration_only]
    if len(candidates) != 1:
        raise GoSourcePlanError("Go CPUID source declaration differs")
    original.functions.append(candidates[0])
    module, symbol = _compile(original, "DataCacheSizes", target_triple=target_triple,
                              package_path=CPUID_PACKAGE, native={"cpuid": binding})
    return module, symbol, obj


def _compile_ordinary_consumer(producer, consumer_units, function_name, *, target_triple,
                               producer_path, native, managed_byte_binding=None):
    """Explicit managed-runtime component route; never the bare Go _start.

    The consuming function is ordinary Go scalar ABI. The producer's private
    owner/status ABI is visible only within the module. Each declared input
    source is fully checked, and no unrelated package globals are admitted.
    """
    from .packages import ImportBinding
    from .sema import PREDECLARED
    from .source_plan import runtime_owner
    from .syntax import Program
    from .slice_proof import scalar_slice_consumer
    from .generics import GenericSession

    consumer = parse_package(consumer_units, require_main=False)
    if managed_byte_binding is not None:
        from .slice_proof import NativeByteSliceOwnerProof
        proof = {"MakeNoZero": NativeByteSliceOwnerProof(managed_byte_binding)}
        slice_type = SliceType("uint8")
    else:
        proof = scalar_slice_owner_group(producer)
        slice_type = _SLICE
    if (not proof or not isinstance(producer_path, str) or not producer_path
            or runtime_owner(producer_path) or producer.token.text == "main"
            or producer.types or producer.variables or producer.imports or producer.linknames or consumer.types or consumer.variables
            or consumer.constants or consumer.linknames or len(consumer.functions) != 1
            or len(consumer.imports) != 1
            or any(fn.receiver is not None or fn.type_parameters or fn.variadic
                   or (fn.declaration_only != (fn.token.text in native))
                   for fn in producer.functions)):
        _gap(producer.token, "managed ordinary component requires closed producer and consumer source")
    entry = consumer.functions[0]
    imported = consumer.imports[0]
    if (entry.token.text != function_name or entry.token.text == "_"
            or scalar_slice_consumer(entry, element=slice_type.element) is None
            or imported.path != producer_path or imported.alias in ("_", ".")
            or entry.token.text in proof):
        _gap(entry.token, "managed ordinary consumer requires a qualified direct owner acquisition")
    generics = GenericSession()
    owner = Analyzer(producer, require_main=False, package_path=producer_path,
                     managed_scalar_execution=True, native_functions=native, generics=generics,
                     managed_byte_binding=managed_byte_binding)
    owner.analyze()
    _no_init(owner)
    alias = imported.alias or producer.token.text
    if alias in PREDECLARED:
        _gap(imported.token, "managed ordinary import shadows a predeclared name")
    checker = Analyzer(consumer, require_main=False, managed_scalar_execution=True, generics=generics,
                       managed_byte_consumer=managed_byte_binding is not None, imports={imported.token.filename: {
                           alias: ImportBinding(imported.token, alias, owner),
                       }})
    checker.analyze()
    _no_init(checker)
    if set(owner.bound_native_functions) != set(native):
        _gap(producer.token, "unbound managed producer native declaration")
    generics.materialize()
    for program in (producer, consumer):
        validate_value_types(program, managed_scalar_execution=True)
    generics.validate_abstract([producer, consumer])
    for fn in producer.functions:
        if (fn.scalar_slice_owner_proof != proof.get(fn.token.text)
                or fn.scalar_slice_consumer_proof is not None
                or any(not _scalar(dtype) or dtype == "void" for _, dtype in fn.params)
                or (fn.token.text in proof and fn.result != slice_type)
                or (fn.token.text not in proof and not (
                    _scalar(fn.result) or isinstance(fn.result, Results) and
                    all(_scalar(dtype) and dtype != "void" for dtype in fn.result.elements)))):
            _gap(fn.token, "unproved managed scalar producer or helper")
    acquisition = entry.scalar_slice_consumer_proof.acquisition
    if (acquisition.type != slice_type or acquisition.symbol is None
            or not any(acquisition.symbol is fn for fn in producer.functions)
            or acquisition.symbol.scalar_slice_owner_proof is None
            or entry.result == "void" or not _scalar(entry.result)
            or any(not _scalar(dtype) or dtype == "void" for _, dtype in entry.params)):
        _gap(entry.token, "managed ordinary caller requires typed scalar result and proved producer")
    linked = Program(consumer.token, [*producer.functions, *consumer.functions], [])
    lowered = _ScalarGroupLowerer(linked, target_triple, function_name, entry, proof, native)
    return lowered.lower(), entry.abi_symbol


def compile_ordinary_scalar_slice_consumer(producer_units, consumer_units, *,
                                            producer_path, function_name, target_triple, native=None,
                                            native_assembly=b"", native_count_assembly=b""):
    """Compile exact ordinary two-package component with explicit managed ABI.

    The optional native result is only the checked original bytealg declaration.
    The whole original package is analyzed separately by source admission; this
    executable component selects that declaration without rewriting its source.
    Link the exact owned native object identified by the binding.
    """
    native = {} if native is None else native
    if native_count_assembly:
        from .byte_count_group import compile_full_byte_count_consumer
        if native_assembly:
            raise ValueError("Count component requires only its exact selected assembly")
        return compile_full_byte_count_consumer(producer_units, consumer_units,
            producer_path=producer_path, function_name=function_name, target=target_triple,
            native=native, assembly=native_count_assembly)
    if native_assembly:
        from .byte_equal import EQUAL_SOURCE
        producer_units = tuple(producer_units)
        if any(name == EQUAL_SOURCE for name, _ in producer_units):
            from .byte_equal_group import compile_full_byte_equal_consumer
            return compile_full_byte_equal_consumer(producer_units, consumer_units,
                producer_path=producer_path, function_name=function_name, target=target_triple,
                native=native, assembly=native_assembly)
    if native_assembly or any(binding.parameter_carrier for binding in native.values()):
        from .byte_compare_group import compile_full_byte_compare_consumer
        return compile_full_byte_compare_consumer(producer_units, consumer_units,
            producer_path=producer_path, function_name=function_name, target=target_triple,
            native=native, assembly=native_assembly)
    managed_byte_binding = None
    if native:
        from .native_bytealg import verify_bytealg_source_binding, locked_bytealg_declaration
        from .syntax import Program
        managed_byte_binding = verify_bytealg_source_binding(producer_units, producer_path, native, target_triple)
        if managed_byte_binding is None or len(producer_units) != 1 or set(native) != {"MakeNoZero"}:
            raise ValueError("ordinary native result requires the locked bytealg component")
        original, declaration = locked_bytealg_declaration(producer_units[0][1].encode(), target=target_triple)
        producer = Program(original.token, [declaration], [])
    else:
        producer = parse_package(producer_units, require_main=False)
    return _compile_ordinary_consumer(producer, consumer_units, function_name,
           target_triple=target_triple, producer_path=producer_path, native=native,
           managed_byte_binding=managed_byte_binding)


def compile_locked_data_cache_consumer(data_cache, declarations, assembly, consumer_units, *,
                                       function_name, target_triple):
    """Actual pinned datacache source and CPUID, with an ordinary Go consumer.

    Requires managed carrier startup plus matching companion/runtime when
    linked; not a full internal/cpu package or ordinary CLI qualification.
    """
    from pcc.backend.elf_x86_64 import emit_relocatable
    from .native_cpu import emit_locked_cpuid, source_cpuid_binding, CPUID_PACKAGE
    from .source_plan import GoSourcePlanError
    if (any(type(value) is not bytes for value in (data_cache, declarations, assembly))
            or sha256(data_cache).hexdigest() != _DATA_CACHE_SHA256):
        raise GoSourcePlanError("Go original data-cache source identity differs")
    binding = source_cpuid_binding(declarations, assembly, target=target_triple)
    obj = emit_relocatable(emit_locked_cpuid(declarations, assembly, target=target_triple))
    if sha256(obj).hexdigest() != binding.object_sha256:
        raise GoSourcePlanError("Go CPUID companion differs from checked source binding")
    producer = parse_package((("src/internal/cpu/datacache_x86.go", data_cache.decode("utf-8")),),
                             require_main=False)
    cpu = parse_package((("src/internal/cpu/cpu_x86.go", declarations.decode("utf-8")),),
                        require_main=False)
    candidates = [fn for fn in cpu.functions if fn.token.text == "cpuid" and fn.declaration_only]
    if len(candidates) != 1:
        raise GoSourcePlanError("Go CPUID source declaration differs")
    producer.functions.append(candidates[0])
    module, symbol = _compile_ordinary_consumer(producer, consumer_units, function_name,
                     target_triple=target_triple,
                     producer_path=CPUID_PACKAGE, native={"cpuid": binding})
    return module, symbol, obj


class ManagedGoProgram:
    """Typed closed Go main with an explicit ordinary managed carrier ABI."""

    def __init__(self, module, target):
        self.module = module
        self.target = target


def compile_ordinary_managed_go_program(units, *, target_triple):
    """Compile the first same-package ordinary managed main, not source-only.

    One exclusive caller consumes a proved direct []uintptr producer in
    the same package. All other functions, including main, have the ordinary
    scalar ABI and cannot access or escape the owner. Imports are confined
    to the compiler's typed libraries, which have no initializers or globals.
    """
    from .lowering import GO_MAIN_SYMBOL
    from .packages import _analyze_packages, linked_program
    from .slice_proof import scalar_slice_consumer
    from .standard_library import PACKAGES

    program = parse_package(units, require_main=True)
    proof = scalar_slice_owner_group(program, library_imports=PACKAGES)
    if (not proof or any(item.path not in PACKAGES for item in program.imports) or program.types or program.variables
            or program.linknames or any(fn.receiver is not None or fn.type_parameters
                or fn.variadic or fn.declaration_only for fn in program.functions)):
        _gap(program.token, "managed Go program requires a closed same-package producer and caller")
    observed = [fn for fn in program.functions if fn.token.text not in proof
                and scalar_slice_consumer(fn) is not None]
    if len(observed) != 1 or observed[0].token.text == "main":
        _gap(program.token, "managed Go program requires one scalar consumer helper")
    observed_fn = observed[0]
    if observed_fn.body[0].exprs[0].qualifier is not None:
        _gap(observed_fn.token, "managed Go program requires a direct same-package acquisition")
    _, analyzed, order, _ = _analyze_packages({"main": units}, main_package="main",
                                             target_triple=target_triple, managed_main=program)
    for dependency in analyzed.values():
        _no_init(dependency)
    checker = analyzed["main"]
    for fn in program.functions:
        if (fn.scalar_slice_owner_proof != proof.get(fn.token.text)
                or any(not _scalar(dtype) or dtype == "void" for _, dtype in fn.params)
                or (fn.token.text in proof and fn.result != _SLICE)
                or (fn.token.text not in proof and not (
                    _scalar(fn.result) or isinstance(fn.result, Results)
                    and all(_scalar(dtype) and dtype != "void" for dtype in fn.result.elements)))):
            _gap(fn.token, "unproved managed Go function carrier")
        if fn is not observed_fn and fn.scalar_slice_consumer_proof is not None:
            _gap(fn.token, "managed Go function has an additional owner")
    consumer = observed_fn.scalar_slice_consumer_proof
    if consumer is None:
        _gap(observed_fn.token, "managed Go consumer proof disappeared")
    acquisition = consumer.acquisition
    if (acquisition.type != _SLICE or acquisition.symbol is None
            or not any(acquisition.symbol is fn for fn in program.functions)
            or acquisition.symbol.scalar_slice_owner_proof is None
            or observed_fn.result == "void" or not _scalar(observed_fn.result)):
        _gap(observed_fn.token, "managed Go program requires the actual typed local producer")
    main = checker.functions["main"]
    if main.abi_symbol != GO_MAIN_SYMBOL:
        _gap(main.token, "managed Go main identity differs")
    lowerer = _ScalarGroupLowerer(linked_program(program, order), target_triple, "main", main, proof, {})
    return ManagedGoProgram(lowerer.lower(), target_triple)
