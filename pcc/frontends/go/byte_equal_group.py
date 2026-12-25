"""Actual ordinary source Equal and its checked dual-owner scalar caller."""
from pcc.ir.compat import ir
from .byte_compare_group import _ByteCompareLowerer
from .byte_equal import EQUAL_SOURCE, checked_byte_equal, lower_byte_equal
from .generics import GenericSession
from .lowering import Lowerer, ir_type
from .native_bytealg import BYTEALG_PACKAGE, BYTEALG_SOURCE, locked_bytealg_declaration, verify_bytealg_source_binding
from .native_byte_compare import COMPARE_SOURCE, locked_compare_declaration, verify_compare_source_binding
from .packages import ImportBinding, parse_package
from .scalar_slice_group import _gap, _no_init, _scalar, _POINTER, _I32, _I64
from .sema import Analyzer, PREDECLARED, validate_value_types
from .slice_proof import scalar_byte_compare_consumer
from .syntax import Program, GoParser
from .types import SliceType
from .pointer_flow import validate_pointer_flow

_BYTE = SliceType("uint8")


class _ByteEqualLowerer(_ByteCompareLowerer):
    """Same proven two independent acquisitions and cleanup as Compare."""

    def lower(self):
        for source in self.program.functions:
            if source is self.entry:
                signature = ir.FunctionType(ir_type("bool"), [ir_type(dtype) for _, dtype in source.params])
            elif source.managed_byte_equal is not None:
                signature = ir.FunctionType(ir_type("bool"), [_POINTER, _POINTER])
            elif source.native_byte_compare_binding is not None:
                signature = ir.FunctionType(_I64, [_POINTER, _POINTER])
            elif source.scalar_slice_owner_proof is not None:
                signature = ir.FunctionType(_I32, [_I64, _POINTER.as_pointer(), _I64.as_pointer()])
            else:
                _gap(source.token, "unproved full byte Equal declaration")
            self.functions[source.abi_symbol] = ir.Function(self.module, signature, source.abi_symbol)
        for source in self.program.functions:
            if source.managed_byte_equal is not None:
                self.lower_equal_source(source)
        self.lower_body(self.entry)
        return self.module

    def lower_equal_source(self, source):
        """Lower the actual source return statement, using only the fusion proof."""
        if (source.managed_byte_equal is None or source.temporaries or source.pack_sites
                or source.result_symbols or len(source.parameters) != 2
                or len(source.locals) != 2 or any(local is not formal for local, formal in
                                                 zip(source.locals,source.parameters))):
            _gap(source.token, "unproved original Equal source body")
        self.source_function = source
        self.function = self.functions[source.abi_symbol]
        self.builder = ir.IRBuilder(self.function.append_basic_block("entry"))
        self.saved_values, self.slots, self.temps = {}, {}, {}
        self.statements(source.body)
        if not self.builder.block.is_terminated:
            _gap(source.token, "original Equal must return its typed equality")

    def statement(self, statement):
        if self.source_function.managed_byte_equal is not None:
            if (statement.kind != "return" or len(statement.exprs) != 1
                    or statement.exprs[0] is not self.source_function.managed_byte_equal.equality):
                _gap(statement.token, "unproved original Equal statement")
            Lowerer.statement(self, statement)
            return
        if statement.kind == "return" and len(statement.exprs) == 1:
            expr = statement.exprs[0]
            if (expr is not self.consumer.comparison or expr.kind != "call"
                    or expr.symbol.managed_byte_equal is None or len(expr.args) != 2):
                _gap(expr.token, "unproved full byte Equal result")
            args = [self.owner_operand(arg) for arg in expr.args]
            result = self.builder.call(self.functions[expr.symbol.abi_symbol], args)
            self.retire()
            self.builder.ret(result)
            return
        super().statement(statement)

    def expression(self, expr):
        if self.source_function.managed_byte_equal is not None:
            return lower_byte_equal(self, expr)
        return super().expression(expr)


def compile_full_byte_equal_consumer(producer_units, consumer_units, *, producer_path,
                                     function_name, target, native, assembly):
    producer_units = tuple(producer_units)
    if (producer_path != BYTEALG_PACKAGE or set(native) != {"MakeNoZero", "Compare"}
            or len(producer_units) != 3):
        raise ValueError("Equal requires the three exact original source declarations")
    make_binding = verify_bytealg_source_binding(producer_units, producer_path, native, target)
    compare_binding = verify_compare_source_binding(producer_units, producer_path, native, target, assembly)
    originals = dict(producer_units)
    original, make = locked_bytealg_declaration(originals[BYTEALG_SOURCE].encode(), target=target)
    _, compare = locked_compare_declaration(originals[COMPARE_SOURCE].encode(), assembly, target=target)
    equal_original = GoParser().parse(originals[EQUAL_SOURCE], EQUAL_SOURCE, require_main=False)
    equal_proof = checked_byte_equal(equal_original, originals[EQUAL_SOURCE].encode(),
                    originals[COMPARE_SOURCE].encode(), assembly, target=target, compare=compare_binding)
    equal = equal_proof.function
    producer = Program(original.token, [make, compare, equal], [])
    consumer = parse_package(consumer_units, require_main=False)
    if (consumer.types or consumer.variables or consumer.constants or consumer.linknames
            or len(consumer.functions) != 1 or len(consumer.imports) != 1):
        _gap(consumer.token, "full byte Equal requires the closed ordinary caller")
    entry, imported = consumer.functions[0], consumer.imports[0]
    if (entry.token.text != function_name or function_name in ("_", "MakeNoZero", "Compare", "Equal")
            or imported.path != producer_path or imported.alias in ("_", ".")
            or scalar_byte_compare_consumer(entry) is None):
        _gap(entry.token, "full byte Equal requires checked ordinary caller source")
    alias = imported.alias or producer.token.text
    if alias in PREDECLARED:
        _gap(imported.token, "managed Equal import shadows a predeclared name")
    generics = GenericSession()
    owner = Analyzer(producer, require_main=False, package_path=producer_path,
                     managed_scalar_execution=True, generics=generics, native_functions=native,
                     managed_byte_binding=make_binding, managed_compare_binding=compare_binding,
                     managed_byte_equal=equal_proof)
    owner.analyze()
    _no_init(owner)
    checker = Analyzer(consumer, require_main=False, managed_scalar_execution=True, generics=generics,
                       managed_byte_consumer=True, managed_compare_consumer=True,
                       imports={imported.token.filename: {alias: ImportBinding(imported.token, alias, owner)}})
    checker.analyze()
    _no_init(checker)
    if set(owner.bound_native_functions) != set(native):
        _gap(producer.token, "unbound full byte Equal native dependency")
    generics.materialize()
    for program in (producer, consumer):
        validate_value_types(program, managed_scalar_execution=True)
    generics.validate_abstract([producer, consumer])
    validate_pointer_flow(Program(producer.token, [equal], []))
    proof = entry.scalar_slice_consumer_proof
    if (proof is None or proof.comparison.symbol is not equal or equal.managed_byte_equal is not equal_proof
            or entry.result != "bool" or any(not _scalar(dtype) or dtype == "void" for _, dtype in entry.params)
            or any(call.symbol is not make or call.type != _BYTE for call in proof.acquisitions)):
        _gap(entry.token, "Equal requires actual typed source and independent full byte owners")
    linked = Program(consumer.token, [make, compare, equal, entry], [])
    lowered = _ByteEqualLowerer(linked, target, function_name, entry, {}, native)
    return lowered.lower(), entry.abi_symbol
