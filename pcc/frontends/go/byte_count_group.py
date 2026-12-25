"""One full live initialized byte owner or nil, one byte, scalar Count result."""
from dataclasses import dataclass, field
from pcc.ir.compat import ir
from .byte_compare_group import _ByteCompareLowerer
from .generics import GenericSession
from .lowering import ir_type
from .native_bytealg import BYTEALG_PACKAGE, BYTEALG_SOURCE, locked_bytealg_declaration, verify_bytealg_source_binding
from .native_byte_count import COUNT_SOURCE, locked_count_declarations, verify_count_source_bindings
from .packages import ImportBinding, parse_package
from .scalar_slice_group import _gap, _no_init, _scalar, _POINTER, _I32, _I64
from .sema import Analyzer, PREDECLARED, validate_value_types
from .syntax import Program
from .types import SliceType

_BYTE = SliceType("uint8")


@dataclass(frozen=True)
class ByteCountConsumerProof:
    owners: tuple
    acquisitions: tuple = field(repr=False, compare=False)
    count_call: object = field(repr=False, compare=False)
    element: str = "uint8"


def scalar_byte_count_consumer(function):
    if (function.receiver is not None or function.type_parameters or function.variadic
            or function.declaration_only or not function.body
            or any(token is not None for token in function.result_names)):
        return None
    params = {token.text for token, _ in function.params if token is not None}
    owners, acquisitions = [], []

    def scalar(expr):
        if expr.kind == "name":
            return expr.value in params or expr.value in ("true", "false")
        if expr.kind in ("number", "integer", "bool"):
            return True
        if expr.kind == "unary" and expr.value in ("+", "-", "^", "!"):
            return all(scalar(child) for child in expr.args)
        if expr.kind == "binary" and expr.value in {"+", "-", "*", "&", "|", "^", "&^",
                "==", "!=", "<", "<=", ">", ">=", "&&", "||"}:
            return all(scalar(child) for child in expr.args)
        return False

    def direct_call(expr, count):
        return (expr.kind == "call" and expr.callee is not None and expr.callee.kind == "selector"
                and expr.spread is None and len(expr.args) == count)

    def named(expr, name):
        return expr.kind == "name" and expr.value == name

    first = function.body[0]
    if first.kind == ":=":
        if (len(first.names) != 1 or len(first.exprs) != 1 or first.label is not None
                or first.init is not None or first.post is not None):
            return None
        name, acquire = first.names[0].text, first.exprs[0]
        if (name in params or name in ("_", "nil", "true", "false")
                or not direct_call(acquire, 1) or not scalar(acquire.args[0])):
            return None
        owners.append(name)
        acquisitions.append(acquire)

    def write(stmt):
        if stmt.label is not None or stmt.init is not None or stmt.post is not None:
            return False
        if stmt.kind == "if":
            return (len(stmt.exprs) == 1 and scalar(stmt.exprs[0])
                    and all(write(child) for child in stmt.body + (stmt.otherwise or [])))
        if stmt.kind == "block":
            return all(write(child) for child in stmt.body)
        if stmt.kind != "=" or len(stmt.targets) != 1 or len(stmt.exprs) != 1:
            return False
        target = stmt.targets[0]
        return (target.kind == "index" and len(target.args) == 2
                and any(named(target.args[0], owner) for owner in owners)
                and scalar(target.args[1]) and scalar(stmt.exprs[0]))

    terminal = function.body[-1]
    if (not all(write(stmt) for stmt in function.body[len(owners):-1])
            or terminal.kind != "return" or terminal.label is not None or len(terminal.exprs) != 1):
        return None
    call = terminal.exprs[0]
    if not direct_call(call, 2) or not scalar(call.args[1]):
        return None
    operand = call.args[0]
    if owners:
        if not named(operand, owners[0]):
            return None
    elif not (named(operand, "nil") or operand.kind == "nil"):
        return None
    return ByteCountConsumerProof(tuple(owners), tuple(acquisitions), call)


class _ByteCountLowerer(_ByteCompareLowerer):
    """Reuse existing source-projected acquisition/bounds/retire on one owner."""

    def lower(self):
        for source in self.program.functions:
            if source is self.entry:
                signature = ir.FunctionType(_I64, [ir_type(dtype) for _, dtype in source.params])
            elif source.native_count_binding is not None and source.token.text == "Count":
                signature = ir.FunctionType(_I64, [_POINTER, ir.IntType(8)])
            elif source.scalar_slice_owner_proof is not None:
                signature = ir.FunctionType(_I32, [_I64, _POINTER.as_pointer(), _I64.as_pointer()])
            else:
                _gap(source.token, "unproved full byte Count declaration")
            self.functions[source.abi_symbol] = ir.Function(self.module, signature, source.abi_symbol)
        self.lower_body(self.entry)
        return self.module

    def statement(self, statement):
        if statement.kind == "return" and len(statement.exprs) == 1:
            expr = statement.exprs[0]
            if (expr is not self.consumer.count_call or expr.kind != "call"
                    or expr.symbol.native_count_binding is None or expr.symbol.token.text != "Count"
                    or len(expr.args) != 2):
                _gap(expr.token, "unproved full byte Count result")
            args = [self.owner_operand(expr.args[0]), self.expression(expr.args[1])]
            result = self.builder.call(self.functions[expr.symbol.abi_symbol], args)
            self.retire()
            self.builder.ret(result)
            return
        super().statement(statement)


def compile_full_byte_count_consumer(producer_units, consumer_units, *, producer_path,
                                     function_name, target, native, assembly):
    producer_units = tuple(producer_units)
    if producer_path != BYTEALG_PACKAGE or set(native) != {"MakeNoZero", "Count"} or len(producer_units) != 2:
        raise ValueError("full byte Count requires the two exact original declarations")
    make_binding = verify_bytealg_source_binding(producer_units, producer_path, native, target)
    count_bindings = verify_count_source_bindings(producer_units, producer_path, native, target, assembly,
                                                  names=("Count",))
    originals = dict(producer_units)
    original, make = locked_bytealg_declaration(originals[BYTEALG_SOURCE].encode(), target=target)
    _, count, _ = locked_count_declarations(originals[COUNT_SOURCE].encode(), assembly, target=target)
    producer = Program(original.token, [make, count], [])
    consumer = parse_package(consumer_units, require_main=False)
    if (consumer.types or consumer.variables or consumer.constants or consumer.linknames
            or len(consumer.functions) != 1 or len(consumer.imports) != 1):
        _gap(consumer.token, "full byte Count requires the closed ordinary caller")
    entry, imported = consumer.functions[0], consumer.imports[0]
    if (entry.token.text != function_name or function_name in ("_", "MakeNoZero", "Count")
            or imported.path != producer_path or imported.alias in ("_", ".")
            or scalar_byte_count_consumer(entry) is None):
        _gap(entry.token, "full byte Count requires checked ordinary caller source")
    alias = imported.alias or producer.token.text
    if alias in PREDECLARED:
        _gap(imported.token, "managed Count import shadows a predeclared name")
    generics = GenericSession()
    owner = Analyzer(producer, require_main=False, package_path=producer_path,
                     managed_scalar_execution=True, generics=generics, native_functions=native,
                     managed_byte_binding=make_binding, native_count_bindings=count_bindings)
    owner.analyze()
    _no_init(owner)
    checker = Analyzer(consumer, require_main=False, managed_scalar_execution=True, generics=generics,
                       managed_byte_consumer=True, managed_count_consumer=True,
                       imports={imported.token.filename: {alias: ImportBinding(imported.token, alias, owner)}})
    checker.analyze()
    _no_init(checker)
    if set(owner.bound_native_functions) != set(native):
        _gap(producer.token, "unbound full byte Count native declaration")
    generics.materialize()
    for program in (producer, consumer):
        validate_value_types(program, managed_scalar_execution=True)
    generics.validate_abstract([producer, consumer])
    proof = entry.scalar_slice_consumer_proof
    if (proof is None or proof.count_call.symbol is not count or count.native_count_binding != count_bindings["Count"]
            or entry.result != "int" or any(not _scalar(dtype) or dtype == "void" for _, dtype in entry.params)
            or any(call.symbol is not make or call.type != _BYTE for call in proof.acquisitions)):
        _gap(entry.token, "full byte Count lacks exact typed owner and Count identity")
    linked = Program(consumer.token, [make, count, entry], [])
    lowered = _ByteCountLowerer(linked, target, function_name, entry, {}, native)
    return lowered.lower(), entry.abi_symbol
