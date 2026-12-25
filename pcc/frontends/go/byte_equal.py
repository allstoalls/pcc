"""Exact original bytealg.Equal with no escaping/materialized string conversion.

Only the original immediate equality of two conversions over independent
initialized full-byte managed owners is admitted. The canonical prior owned
Compare loop already checks both lengths and reads only their common prefix.
No runtime.memequal, general slice conversion, aliases or raw pointer ABI.
"""
from dataclasses import dataclass
from hashlib import sha256

from .native_bytealg import BYTEALG_PACKAGE
from .native_byte_compare import (COMPARE_SOURCE, source_compare_binding, locked_compare_declaration)
from .source_plan import GoSourcePlanError, TRIPLE
from .syntax import GoParser, SliceSyntax
from .types import SliceType

EQUAL_SOURCE = "src/internal/bytealg/equal_generic.go"
EQUAL_SOURCE_SHA256 = "d6c5c106505c972fab2400024c14e04aa7eee1f972826e3b56787ee09f169247"


@dataclass(frozen=True)
class ByteEqualProof:
    function: object
    equality: object
    compare: object
    original: bytes
    compare_source: bytes
    assembly: bytes
    target: str


def checked_byte_equal(program, original, compare_source, assembly, *, target, compare):
    if (target != TRIPLE or type(original) is not bytes or sha256(original).hexdigest() != EQUAL_SOURCE_SHA256
            or program.token.text != "bytealg"):
        raise GoSourcePlanError("Equal requires the exact original Go bytealg source")
    locked_compare_declaration(compare_source, assembly, target=target)
    expected, _ = source_compare_binding(compare_source, assembly, target=target)
    if compare != expected:
        raise GoSourcePlanError("Equal requires the exact previously owned Compare object")
    names = {item.token.text for item in (*program.types, *program.functions)}
    names.update(token.text for stmt in (*program.constants, *program.variables) for token in stmt.names)
    if "string" in names or any(imp.alias == "string" for imp in program.imports):
        raise GoSourcePlanError("Equal cannot shadow the original built-in conversion")
    found = [fn for fn in program.functions if fn.token.text == "Equal"]
    if len(found) != 1:
        raise GoSourcePlanError("Equal exact original declaration missing")
    fn = found[0]
    if (fn.token.filename != EQUAL_SOURCE or (fn.token.line, fn.token.column) != (14, 6)
            or fn.declaration_only or fn.receiver is not None or fn.type_parameters or fn.variadic
            or fn.result != "bool" or len(fn.params) != 2 or any(token is not None for token in fn.result_names)
            or tuple(t.text for t, _ in fn.params) != ("a", "b")
            or any(not isinstance(dtype, SliceSyntax) or dtype.element != "uint8" for _, dtype in fn.params)
            or len(fn.body) != 1 or any(link.local == "Equal" for link in program.linknames)):
        raise GoSourcePlanError("Equal original ordinary signature or body differs")
    stmt = fn.body[0]
    if stmt.kind != "return" or stmt.label is not None or len(stmt.exprs) != 1:
        raise GoSourcePlanError("Equal original return differs")
    equality = stmt.exprs[0]
    if equality.kind != "binary" or equality.value != "==" or len(equality.args) != 2:
        raise GoSourcePlanError("Equal original immediate string equality differs")
    for operand, name in zip(equality.args, ("a", "b")):
        if (operand.kind != "call" or operand.spread is not None or operand.callee is None
                or operand.callee.kind != "name" or operand.callee.value != "string"
                or len(operand.args) != 1 or operand.args[0].kind != "name" or operand.args[0].value != name):
            raise GoSourcePlanError("Equal original full-byte conversion operands differ")
    return ByteEqualProof(fn, equality, compare, original, compare_source, assembly, target)


def type_byte_equal(analyzer, expr, proof):
    """Check source name bindings and the original conversion result types."""
    if (analyzer.function is not proof.function or expr is not proof.equality
            or analyzer.lexical_binding("string") is not None or "string" in analyzer.functions
            or "string" in analyzer.globals or "string" in analyzer.types or len(expr.args) != 2):
        raise GoSourcePlanError("Equal source conversion no longer resolves to built-in string")
    for index, conversion in enumerate(expr.args):
        operand = conversion.args[0]
        analyzer.expression(operand)
        if (operand.type != SliceType("uint8") or operand.symbol is not analyzer.function.parameters[index]):
            raise GoSourcePlanError("Equal source operand is not its exact full-byte formal")
        conversion.type = "string"
        conversion.kind = "managed_equal_conversion"
    expr.kind, expr.type = "managed_byte_equal", "bool"


def lower_byte_equal(lowerer, expr):
    """Compare returns zero exactly for equal lengths and all equal bytes."""
    from pcc.ir.compat import ir
    proof = lowerer.source_function.managed_byte_equal
    if (proof is None or expr is not proof.equality or len(lowerer.function.args) != 2
            or expr.kind != "managed_byte_equal"):
        raise GoSourcePlanError("Equal requires its exact typed source equality")
    compare = lowerer.functions[proof.compare.symbol]
    result = lowerer.builder.call(compare, list(lowerer.function.args))
    return lowerer.builder.icmp_signed("==", result, ir.Constant(ir.IntType(64), 0))
