"""Typed C++ switch admission and dispatch, using the existing C AST owner.

N4659 [stmt.switch], [stmt.dcl]/3, [expr.const]. Integral promotions and enum
identity belong to ArithmeticTypes; case constants use the C++ proof owner,
never the C evaluator or token rewriting. Classes and dependent templates
retain explicit dependency diagnostics.

A label can stand in a statement inside the body. The dispatch then enters the
blocks around it, so the rules of a jump apply to each of them.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.bit_fields import promoted
from pcc.frontends.cpp.constants import KNOWN, NOT_CONSTANT, converted_fact
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.initializers import check_list_conversion
from pcc.frontends.cpp.sema import Scope
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.types import is_enum_type, unqualified


class SwitchContext:
    def __init__(self, parser, dtype, body_scope):
        self.dtype = dtype
        self.body_scope = body_scope
        self.constexpr_if_depth, self.protected = parser.constexpr_if_depth, list(parser.lifetimes.protected)
        self.values = set()
        self.has_default = False
        self.labels = 0


def parse_switch(parser):
    token = parser._expect("switch")
    if parser.template_function is not None:
        raise CppDiagnostic("cpp.unsupported.switch-templates",
                            "dependent switch/case instantiation is not implemented", token.coord)
    parser._expect("(")
    from pcc.frontends.cpp import condition_declarations
    if not condition_declarations.has_init_statement(parser) and not condition_declarations.declared(parser):
        condition = parser._expression()
        parser._expect(")")
        return _switch(parser, token, condition)
    with condition_declarations.Block(parser) as block:
        condition_declarations.init_statement(parser, block)
        condition = (condition_declarations.declare(parser, block) if condition_declarations.declared(parser)
                     else parser._expression())
        parser._expect(")")
        return block.statement(_switch(parser, token, condition), token.coord)


def _switch(parser, token, condition):
    """The rest of a switch statement after its condition."""
    from pcc.frontends.cpp.conversion_functions import constant_operand
    condition = constant_operand(parser, condition, token.coord)
    parser._require_value(condition, allow_class=True)
    condition = promoted(parser, condition, token.coord)
    dtype = unqualified(condition.dtype)
    if is_class_type(dtype):
        raise CppDiagnostic("cpp.unsupported.switch-class-conversion",
                            "switch class conditions require conversion-function lookup", token.coord)
    if is_enum_type(dtype) and dtype.scoped:
        if not dtype.complete:
            raise CppDiagnostic("cpp.incomplete-enum", "switch requires a complete enum type", token.coord)
    elif parser.types.integral_operand(dtype):
        dtype = parser.types.promote(dtype)
    else:
        raise CppDiagnostic("cpp.switch-condition-type", "switch requires an integral or enumeration condition", token.coord)
    from pcc.frontends.cpp.class_temporaries import end_value
    condition_node = end_value(parser, parser._convert(condition, dtype, token.coord), dtype, token.coord)
    parent = parser.scope
    body_scope = Scope(parent)
    context = SwitchContext(parser, dtype, body_scope)
    parser.scope = body_scope
    parser.switch_contexts.append(context)
    parser.lifetimes.push_control("switch")
    parser.lifetimes.enter()
    try:
        body = (parser._block(new_scope=False) if parser._peek().value == "{"
                else parser._statement())
        cleanup = parser.lifetimes.current_cleanup(token.coord)
        if isinstance(body, list):
            body = c_ast.Compound(body + cleanup, token.coord)
        elif cleanup:
            body = c_ast.Compound([body] + cleanup, token.coord)
    finally:
        parser.lifetimes.leave()
        parser.lifetimes.pop_control()
        parser.switch_contexts.pop()
        parser.scope = parent
    if not context.labels:
        # Every original statement was parsed/type-checked. Without any label,
        # dispatch cannot enter the body; only the condition is evaluated.
        body = c_ast.Compound([], token.coord)
    return c_ast.Switch(condition_node, body, token.coord)


def parse_case(parser):
    token = parser.cursor.take()
    if not parser.switch_contexts:
        raise CppDiagnostic("cpp.case-outside-switch", "case/default requires an enclosing switch", token.coord)
    context = parser.switch_contexts[-1]
    if parser.constexpr_if_depth != context.constexpr_if_depth:
        raise CppDiagnostic("cpp.constexpr-if-case-label",  # [stmt.if]/2
                            "a label in a constexpr if substatement belongs to a switch around it", token.coord)
    if parser.lifetimes.protected != context.protected:
        raise CppDiagnostic("cpp.jump-into-try", "case dispatch enters a try block or a handler", token.coord)
    # Dispatch enters the label from outside the automatic bindings of the body and of each block around the label.
    # Do not invent a new scope per label to evade [stmt.dcl]/3.
    from pcc.frontends.cpp.jumps import passable
    bindings, scope = [], parser.scope
    while scope is not context.body_scope.parent:
        bindings += [symbol for symbol in scope.names.values() if symbol.kind == "value" and symbol.owner is scope]
        scope = scope.parent
    for symbol in bindings:
        passes = passable(parser, symbol, token.coord)
        if passes is False:
            raise CppDiagnostic("cpp.switch-jump-initialization",
                                "case dispatch bypasses initialization of '" + symbol.name + "'", token.coord)
        if passes is None:
            raise CppDiagnostic("cpp.unsupported.switch-class-lifetime",
                                "case entry requires proven trivial default construction and destruction", token.coord)
    if token.value == "default":
        if context.has_default:
            raise CppDiagnostic("cpp.duplicate-default", "switch has more than one default label", token.coord)
        context.has_default = True
        expression = None
    else:
        from pcc.frontends.cpp.lowered_unit import constant_argument
        expression = constant_argument(parser, parser._expression, token.coord)
        source = unqualified(expression.dtype)
        if not (parser.types.integral_operand(source) or is_enum_type(source)):
            raise CppDiagnostic("cpp.case-type", "case requires an integral or enumeration constant", token.coord)
        fact = parser._constant_fact(expression)
        if fact.status == NOT_CONSTANT:
            raise CppDiagnostic("cpp.case-constant-expression", "case is not a constant expression: " + fact.reason, token.coord)
        if fact.status != KNOWN:
            raise CppDiagnostic("cpp.unsupported.case-constant-evaluation", "case constant semantics are not modeled", token.coord)
        check_list_conversion(expression, context.dtype, parser.types, token.coord)
        fact = converted_fact(fact, context.dtype, parser.types, token.coord)
        if fact.status != KNOWN:
            raise CppDiagnostic("cpp.unsupported.case-constant-evaluation", "case converted constant is not modeled", token.coord)
        if fact.value in context.values:
            raise CppDiagnostic("cpp.duplicate-case", "duplicate converted case value", token.coord)
        context.values.add(fact.value)
        # Only after typed C++ proof and representability checks do we project
        # the known value; C's looser case evaluator does not decide validity.
        expression = parser._enum_constant_expression(context.dtype, fact.value, token.coord).node
    parser._expect(":")
    context.labels += 1
    if parser._peek().value == "}":
        raise CppDiagnostic("cpp.case-statement-required", "C++17 labels require a following statement", token.coord)
    statement = parser._statement()
    statement = c_ast.EmptyStatement(token.coord) if statement is None else statement
    statements = statement if isinstance(statement, list) else [statement]
    return (c_ast.Default(statements, token.coord) if expression is None
            else c_ast.Case(expression, statements, token.coord))
