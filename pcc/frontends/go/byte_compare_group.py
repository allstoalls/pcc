"""Ordinary typed full-byte Compare consumer on the existing owning carrier.

Only the source-proved straight-line acquisition, scalar store and final
comparison subset is lowered here. Two distinct registered owner cells stay
live across the second acquisition; no slice value or pointer is published.
"""
from pcc.ir.compat import ir
from .generics import GenericSession
from .lowering import Lowerer, ir_type
from .native_bytealg import BYTEALG_PACKAGE, BYTEALG_SOURCE, locked_bytealg_declaration, verify_bytealg_source_binding
from .native_byte_compare import COMPARE_SOURCE, locked_compare_declaration, verify_compare_source_binding
from .packages import ImportBinding, parse_package
from .scalar_slice_group import _ScalarGroupLowerer, _gap, _no_init, _scalar, _POINTER, _I32, _I64
from .scalar_slice_runtime import _OVERFLOW
from .sema import Analyzer, PREDECLARED, validate_value_types
from .slice_proof import scalar_byte_compare_consumer
from .syntax import Program
from .types import SliceType, integer_signed

_BYTE = SliceType("uint8")


class _ByteCompareLowerer(_ScalarGroupLowerer):
    """Use the same managed backing and ordinary scalar lowering as MakeNoZero."""

    def lower(self):
        for source in self.program.functions:
            if source is self.entry:
                signature = ir.FunctionType(_I64, [ir_type(dtype) for _, dtype in source.params])
            elif source.native_byte_compare_binding is not None:
                signature = ir.FunctionType(_I64, [_POINTER, _POINTER])
            elif source.scalar_slice_owner_proof is not None:
                signature = ir.FunctionType(_I32, [_I64, _POINTER.as_pointer(), _I64.as_pointer()])
            else:
                _gap(source.token, "unproved full byte compare declaration")
            self.functions[source.abi_symbol] = ir.Function(self.module, signature, source.abi_symbol)
        self.lower_body(self.entry)
        return self.module

    def lower_body(self, source):
        self.function = self.functions[source.abi_symbol]
        self.builder = ir.IRBuilder(self.function.append_basic_block("entry"))
        self.source_function = source
        self.consumer = source.scalar_slice_consumer_proof
        self.slots, self.temps, self.saved_values = {}, {}, {}
        self.loops, self.breaks, self.fallthrough = [], [], None
        self.labels, self.branch_targets, self.pack_slots = {}, {}, {}
        self.owners = {}
        if source.temporaries or source.pack_sites or source.result_symbols:
            _gap(source.token, "full byte compare has no additional owner temporaries")
        for index, symbol in enumerate(source.locals):
            if symbol.type == _BYTE:
                if (symbol.parameter or symbol.token.text not in self.consumer.owners
                        or any(owner.token.text == symbol.token.text for owner in self.owners)):
                    _gap(symbol.token, "unproved full byte compare owner")
                slot = self.builder.alloca(_POINTER, name="compare_owner_" + str(index))
                length = self.builder.alloca(_I64, name="compare_length_" + str(index))
                self.builder.store(ir.Constant(_POINTER, None), slot)
                self.builder.store(ir.Constant(_I64, 0), length)
                self.owners[symbol] = (slot, length)
            else:
                self.slots[symbol] = self.builder.alloca(ir_type(symbol.type), name="local_" + str(index))
        if tuple(owner.token.text for owner in self.owners) != self.consumer.owners:
            _gap(source.token, "proved compare owners did not bind exactly once")
        for symbol, argument in zip(source.parameters, self.function.args):
            self.builder.store(argument, self.slots[symbol])
        self.statements(source.body)
        if not self.builder.block.is_terminated:
            _gap(source.token, "full byte compare lacks its final scalar result")

    def retire(self):
        # Every slot was initialized before any acquisition. Failed later
        # acquisition leaves its output unchanged; drop(null) is a no-op.
        for slot, length in reversed(tuple(self.owners.values())):
            self.builder.call(self.drop, [self.builder.load(slot)])
            self.builder.store(ir.Constant(_POINTER, None), slot)
            self.builder.store(ir.Constant(_I64, 0), length)

    def acquire(self, symbol, expr):
        slot, length = self.owners[symbol]
        index = self.consumer.owners.index(symbol.token.text)
        if (expr is not self.consumer.acquisitions[index] or expr.kind != "call"
                or expr.symbol.scalar_slice_owner_proof is None or expr.receiver is not None):
            _gap(expr.token, "full byte compare acquisition differs from proof")
        args = self.values(expr.args)
        b = self.builder
        status = b.call(self.functions[expr.symbol.abi_symbol], [*args, slot, length])
        ready = self.function.append_basic_block("compare_acquired")
        failed = self.function.append_basic_block("compare_acquire_failed")
        b.cbranch(b.icmp_unsigned("==", status, ir.Constant(_I32, 0)), ready, failed)
        b.position_at_end(failed)
        self.retire()
        invalid = self.function.append_basic_block("compare_invalid_length")
        other = self.function.append_basic_block("compare_other_failure")
        b.cbranch(b.icmp_unsigned("==", status, ir.Constant(_I32, _OVERFLOW)), invalid, other)
        b.position_at_end(invalid)
        self.builtin_io.text(b"panic: runtime error: makeslice: len out of range\n")
        self.builtin_io.exit_status(b, 2)
        b.unreachable()
        b.position_at_end(other)
        self.builtin_io.text(b"panic: runtime error: managed scalar slice allocation failed\n")
        self.builtin_io.exit_status(b, 2)
        b.unreachable()
        b.position_at_end(ready)

    def owner_operand(self, expr):
        if expr.kind == "nil" and expr.type == _BYTE:
            return ir.Constant(_POINTER, None)
        if expr.kind != "name" or expr.type != _BYTE or expr.symbol not in self.owners:
            _gap(expr.token, "unproved full byte comparison input")
        return self.builder.load(self.owners[expr.symbol][0])

    def store_byte(self, target, value):
        if (target.kind != "managed_scalar_index" or target.type != "uint8" or len(target.args) != 2
                or target.args[0].kind != "name" or target.args[0].symbol not in self.owners):
            _gap(target.token, "unproved full byte comparison store")
        slot, length_slot = self.owners[target.args[0].symbol]
        index = target.args[1]
        offset = self.expression(index)
        byte = self.expression(value)
        b = self.builder
        signed = integer_signed(index.type)
        if offset.type.width < 64:
            offset = (b.sext if signed else b.zext)(offset, _I64)
        length = b.load(length_slot)
        ready = self.function.append_basic_block("compare_store_ready")
        failed = self.function.append_basic_block("compare_store_bad")
        b.cbranch(b.icmp_unsigned("<", offset, length), ready, failed)
        b.position_at_end(failed)
        self.retire()
        self.builtin_io.string_bounds_panic(offset, length, signed=signed, mode="index")
        b.position_at_end(ready)
        owner = b.load(slot)
        payload = b.call(self.module.globals["pcc_rt_managed_data"], [owner])
        b.store(byte, b.gep(payload, [offset]))

    def statement(self, statement):
        if statement.kind == ":=" and len(statement.symbols) == len(statement.exprs) == 1:
            symbol = statement.symbols[0]
            if symbol not in self.owners:
                _gap(statement.token, "unproved compare acquisition")
            self.acquire(symbol, statement.exprs[0])
            return
        if statement.kind == "=" and len(statement.targets) == len(statement.exprs) == 1:
            self.store_byte(statement.targets[0], statement.exprs[0])
            return
        if statement.kind == "return" and len(statement.exprs) == 1:
            expr = statement.exprs[0]
            if (expr is not self.consumer.comparison or expr.kind != "call"
                    or expr.symbol.native_byte_compare_binding is None or len(expr.args) != 2):
                _gap(expr.token, "unproved full byte comparison result")
            args = [self.owner_operand(arg) for arg in expr.args]
            result = self.builder.call(self.functions[expr.symbol.abi_symbol], args)
            self.retire()
            self.builder.ret(result)
            return
        if statement.kind not in ("if", "block"):
            _gap(statement.token, "unproved full byte comparison statement")
        Lowerer.statement(self, statement)

    def expression(self, expr):
        if isinstance(expr.type, SliceType):
            _gap(expr.token, "managed compare slice cannot enter ordinary scalar lowering")
        return Lowerer.expression(self, expr)


def compile_full_byte_compare_consumer(producer_units, consumer_units, *, producer_path,
                                       function_name, target, native, assembly):
    """The ordinary managed component route with two exact original owners."""
    producer_units = tuple(producer_units)
    if producer_path != BYTEALG_PACKAGE or set(native) != {"MakeNoZero", "Compare"} or len(producer_units) != 2:
        raise ValueError("full byte comparison requires the two exact original declarations")
    make_binding = verify_bytealg_source_binding(producer_units, producer_path, native, target)
    compare_binding = verify_compare_source_binding(producer_units, producer_path, native, target, assembly)
    originals = dict(producer_units)
    original, make = locked_bytealg_declaration(originals[BYTEALG_SOURCE].encode(), target=target)
    _, compare = locked_compare_declaration(originals[COMPARE_SOURCE].encode(), assembly, target=target)
    producer = Program(original.token, [make, compare], [])
    consumer = parse_package(consumer_units, require_main=False)
    if (consumer.types or consumer.variables or consumer.constants or consumer.linknames
            or len(consumer.functions) != 1 or len(consumer.imports) != 1):
        _gap(consumer.token, "full byte comparison requires the closed ordinary caller")
    entry, imported = consumer.functions[0], consumer.imports[0]
    if (entry.token.text != function_name or function_name in ("_", "MakeNoZero", "Compare")
            or imported.path != producer_path or imported.alias in ("_", ".")
            or scalar_byte_compare_consumer(entry) is None):
        _gap(entry.token, "full byte comparison requires checked ordinary caller source")
    alias = imported.alias or producer.token.text
    if alias in PREDECLARED:
        _gap(imported.token, "managed compare import shadows a predeclared name")
    generics = GenericSession()
    owner = Analyzer(producer, require_main=False, package_path=producer_path,
                     managed_scalar_execution=True, generics=generics, native_functions=native,
                     managed_byte_binding=make_binding, managed_compare_binding=compare_binding)
    owner.analyze()
    _no_init(owner)
    checker = Analyzer(consumer, require_main=False, managed_scalar_execution=True, generics=generics,
                       managed_byte_consumer=True, managed_compare_consumer=True,
                       imports={imported.token.filename: {alias: ImportBinding(imported.token, alias, owner)}})
    checker.analyze()
    _no_init(checker)
    if set(owner.bound_native_functions) != set(native):
        _gap(producer.token, "unbound full byte compare native declaration")
    generics.materialize()
    for program in (producer, consumer):
        validate_value_types(program, managed_scalar_execution=True)
    generics.validate_abstract([producer, consumer])
    proof = entry.scalar_slice_consumer_proof
    if (proof is None or proof.comparison.symbol is not compare or compare.native_byte_compare_binding != compare_binding
            or entry.result != "int" or any(not _scalar(dtype) or dtype == "void" for _, dtype in entry.params)
            or any(call.symbol is not make or call.type != _BYTE for call in proof.acquisitions)):
        _gap(entry.token, "full byte comparison lacks exact typed owner and comparison identity")
    linked = Program(consumer.token, [make, compare, entry], [])
    lowered = _ByteCompareLowerer(linked, target, function_name, entry, {}, native)
    return lowered.lower(), entry.abi_symbol
