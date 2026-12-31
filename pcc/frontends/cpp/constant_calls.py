"""Constant evaluation of calls of constexpr functions.

N4659 [expr.const]/2, [dcl.constexpr]. A call with known scalar arguments
binds the tokens of the function body again, with each parameter naming its
value. The expressions of the body are then typed and evaluated by the same
rules as any other constant expression. No C declaration comes out of this:
a call that also runs keeps its ordinary definition.

The body may contain blocks, `if`, `static_assert`, type aliases, const scalar
objects and `return`. A member function can call other members of its object,
whose own value is not modeled. A parameter can have an empty class type. An operand or a branch that the evaluation does not
reach is not evaluated. Other statements, parameters and results leave the
call without a modeled value, which a context that requires a constant
reports. So does a call beyond the limits below.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import (
    KNOWN, NOT_CONSTANT, NOT_CONSTEXPR_CALL, POINTER, POINTER_CALL, converted_fact, known, not_constant, operands_fact, unmodeled,
)
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.empty_values import empty_value
from pcc.frontends.cpp.floating_constants import FLOATING
from pcc.frontends.cpp.lowered_unit import bodies_usable, constexpr
from pcc.frontends.cpp.sema import Scope, Symbol, declaration_serial
from pcc.frontends.cpp.types import is_enum_type, pointer_type, unqualified

# [implimits] recommends 512 nested calls. The parser uses the host stack.
MAX_DEPTH = 40
MAX_CALLS = 4096


class ConstantCalls:
    """The evaluation state of one translation unit."""

    def __init__(self):
        self.depth = 0
        self.calls = 0
        # Known results by function and argument values.
        self.results = {}
        # The specializations that only constant expressions have used. Nothing
        # requests their definitions from the instance registry.
        self.used = set()


def suspend(parser):
    """Start a definition that the expression being parsed needs; resume() ends it."""
    saved = parser.constant_skipped, parser.constant_manifest
    parser.constant_skipped = parser.constant_manifest = 0
    return saved


def resume(parser, saved):
    parser.constant_skipped, parser.constant_manifest = saved


class ConstantBody:
    """The definition of a constexpr function that is not a retained template."""

    def __init__(self, tokens, scope, serial, parameters, names=None):
        self.tokens = tuple(tokens)
        self.scope = scope
        self.serial = serial
        self.parameters = tuple(parameters)
        self.names = names  # The template parameters of the class specialization it belongs to.


def bind_body(parser, symbol, scope, parameters, bind):
    """Bind the `{...}` ahead of an ordinary function or an explicit specialization.

    The definition is available to constant expressions after it.
    """
    start, serial = parser.cursor.position, declaration_serial()
    function = bind()
    if symbol.constexpr_function:
        tokens = parser.cursor.tokens[start:parser.cursor.position]
        symbol.constant_body = ConstantBody(tokens, scope, serial, parameters)
    return function


def publish_members(definition):
    """A completed class makes the functions that it defines available."""
    for nested in definition.nested_definitions:
        publish_members(nested)
    for pending in definition.inline_methods:
        publish_member(definition, pending)


def publish_member(definition, pending):
    symbol, instantiation = pending.symbol, getattr(definition.dtype, "instantiation", None)
    if not symbol.constexpr_function or symbol.constant_body is not None:
        return
    serial, names = ((declaration_serial(), None) if instantiation is None
                     else (instantiation.pattern.definition_serial, instantiation.scope))
    symbol.constant_body = ConstantBody(pending.tokens, pending.parameter_scope.parent, serial,
                                        pending.parameter_symbols, names)


def names_object(parser, pointer):
    """Whether this `this` argument names its object without reading a value ([expr.const]/2).

    A pointer variable or a reference has to be read. The implicit `this` is
    constant only in the evaluation of a member function.
    """
    while True:
        if isinstance(pointer, c_ast.Cast):
            pointer = pointer.expr
        elif isinstance(pointer, c_ast.UnaryOp) and pointer.op == "&":
            named = pointer.expr
            while isinstance(named, c_ast.StructRef) and named.type == ".":
                named = named.name
            if isinstance(named, c_ast.ID):
                return True
            if isinstance(named, c_ast.StructRef):
                pointer = named.name
            elif isinstance(named, c_ast.UnaryOp) and named.op == "*":
                pointer = named.expr
            else:
                return False
        else:
            this = parser.this_symbol
            return (isinstance(pointer, c_ast.ID) and this is not None and this.evaluated_object
                    and pointer.name == this.c_name)


def _selected_function(parser, selected):
    """The specialization that a call names: an explicit one replaces the template's."""
    origin = selected.template_origin
    if origin is None:
        return selected
    from pcc.frontends.cpp.explicit_specializations import ExplicitSpecialization
    entry = parser.instance_registry.get((origin, selected.template_arguments))
    if entry is not None and isinstance(entry.context, ExplicitSpecialization):
        return entry.value
    return origin


def _scalar(parser, dtype):
    return (parser.types.arithmetic_operand(dtype) or is_enum_type(dtype) or pointer_type(dtype)
            or unqualified(dtype) == "nullptr")


def _argument_fact(parser, argument, parameter, coord):
    """The value that an argument gives its parameter.

    A copy of an empty object reads nothing. The object has to be named without
    reading a value, or be `T()` itself.
    """
    dtype = unqualified(parameter)
    if _scalar(parser, dtype):
        return converted_fact(parser._constant_fact(argument), dtype, parser.types, coord)
    if unqualified(argument.dtype) is dtype and (
            argument.list_value is not None
            or argument.lvalue and names_object(parser, c_ast.UnaryOp("&", argument.node, coord))):
        return known(dtype, 0, coord)
    return unmodeled(dtype, "an argument of class type has no modeled constant value", coord)


def exclude(parser, selected):
    """Note for the evaluation of the lowered code that [expr.const]/2.2 excludes a call of `selected`."""
    if not constexpr(selected):
        parser.lowered.excluded[selected.c_name] = NOT_CONSTEXPR_CALL


def call_fact(parser, selected, arguments, coord):
    """The fact of a call of `selected` with these converted-to-be arguments."""
    dtype = unqualified(selected.dtype)
    function = _selected_function(parser, selected)
    if not getattr(function, "constexpr_function", False):
        if constexpr(selected):
            return unmodeled(dtype, "this call is not evaluated here", coord)
        if selected.called_through_pointer:
            return not_constant(dtype, POINTER_CALL, coord)
        parser.lowered.excluded[selected.c_name] = NOT_CONSTEXPR_CALL
        return not_constant(dtype, NOT_CONSTEXPR_CALL, coord)
    state = parser.constant_calls
    if parser.constant_skipped or parser.template_function is not None:
        return unmodeled(dtype, "this call is not evaluated here", coord)
    if (selected.variadic or len(arguments) != len(selected.parameters) or not _scalar(parser, dtype)
            or not all(_scalar(parser, parameter) or empty_value(parameter) for parameter in selected.parameters)):
        return unmodeled(dtype, "constexpr function evaluation is not implemented for this signature", coord)
    facts = [_argument_fact(parser, argument, parameter, coord)
             for argument, parameter in zip(arguments, selected.parameters)]
    if any(fact.status not in (KNOWN, FLOATING, POINTER) for fact in facts):
        return operands_fact(dtype, facts, "an argument has no modeled constant value", coord)
    key = None
    if all(fact.status != FLOATING for fact in facts):
        key = (function, selected.template_arguments, tuple([fact.value for fact in facts]))
        known_result = state.results.get(key)
        if known_result is not None:
            return known_result
    if state.depth == 0:
        state.calls = 0
    if state.depth == MAX_DEPTH or state.calls == MAX_CALLS:
        return unmodeled(dtype, "constant evaluation exceeds the implementation limit", coord)
    state.calls += 1
    state.depth += 1
    try:
        result = _evaluate(parser, function, selected, facts, dtype, coord)
    except CppDiagnostic as error:
        result = unmodeled(dtype, "'" + selected.name + "' has no constant value: " + error.message, coord)
    finally:
        state.depth -= 1
    if result.status == NOT_CONSTANT:
        # Its own local objects count as run-time objects here. Where a constant
        # is required, lowered_unit.py decides.
        result = unmodeled(dtype, result.reason, result.coord)
    if key is not None and result.status in (KNOWN, POINTER):
        state.results[key] = result
    return result


def _evaluate(parser, function, selected, facts, dtype, coord):
    from pcc.frontends.cpp.retained_class_templates import enter, leave, parameter_scope
    from pcc.frontends.cpp.retained_templates import bind_type
    if function.template_parameters and function.constant_body is None:
        owner = getattr(function, "class_definition", None)
        if function.retained_body is None or owner is not None and not bodies_usable(owner.dtype):
            return not_constant(dtype, "call to the undefined constexpr function '" + selected.name + "'", coord)
        arguments = selected.template_arguments
        scope = names = parameter_scope(function.definition_scope, function.body_parameters, arguments)
        tokens, serial = function.retained_body, function.definition_serial
        parameters = [None if source is None
                      else (source.name, bind_type(parser, source.dtype, arguments), source.coord)
                      for source in function.parameter_symbols]
    else:
        body = function.constant_body
        if body is None:
            reason = "call to the undefined constexpr function '" + selected.name + "'"
            parser.lowered.excluded[selected.c_name] = reason
            return not_constant(dtype, reason, coord)
        scope, names, tokens, serial = body.scope, body.names, body.tokens, body.serial
        parameters = [None if source is None else (source.name, source.dtype, source.coord)
                      for source in body.parameters]
    saved = enter(parser, tokens, Scope(scope), names, serial)
    try:
        parser.constant_manifest = 1
        parser.temporary_storage = []
        parser.current_function = parser.scope.function_symbol = selected
        if getattr(selected, "class_owner", None) is not None and not selected.method_static:
            from pcc.frontends.cpp.members import object_pointer_type
            parser.member_function = selected
            parser.this_symbol = Symbol("this", "value", coord, dtype=object_pointer_type(selected))
            parser.this_symbol.evaluated_object = True
        for parameter, fact in zip(parameters, facts):
            if parameter is not None:
                name, declared, at = parameter
                symbol = parser.scope.declare(Symbol(name, "value", at, dtype=declared))
                if _scalar(parser, unqualified(declared)):
                    symbol.evaluated_value = fact
        result = _statement(parser, dtype)
        if result is None:
            return not_constant(dtype, "control reaches the end of '" + selected.name + "'", coord)
        return result
    finally:
        leave(parser, saved)


def _block(parser, dtype):
    parser._expect("{")
    parent = parser.scope
    parser.scope = Scope(parent)
    parser.lifetimes.enter()
    try:
        while parser._peek().value != "}":
            result = _statement(parser, dtype)
            if result is not None:
                return result
        parser._expect("}")
    finally:
        parser.lifetimes.leave()
        parser.scope = parent
    return None


def _statement(parser, dtype):
    """Evaluate one statement. A result is the fact of the call; None goes on after it."""
    token = parser._peek()
    if token.value == "{":
        return _block(parser, dtype)
    if parser._accept(";"):
        return None
    if token.value == "static_assert":
        from pcc.frontends.cpp.static_asserts import parse
        parse(parser)
        return None
    if token.value in ("using", "typedef"):
        parser._alias()
        return None
    if token.value == "return":
        return _return(parser, dtype)
    if token.value == "if":
        return _if(parser, dtype)
    if token.value == "constexpr" or token.value == "const" and parser._is_declaration():
        return _constant_object(parser, dtype, token.coord)
    raise CppDiagnostic("cpp.unsupported.constant-evaluation",
                        "constant evaluation of this statement is not implemented", token.coord)


def _constant_object(parser, dtype, coord):
    """A const object. Its initialization belongs to the evaluation even if nothing reads it."""
    names = parser.scope.names
    before = set(names)
    parser._statement()
    for name in names:
        if name not in before:
            fact = parser._symbol_constant_fact(names[name], coord)
            if fact.status != KNOWN:
                return operands_fact(dtype, [fact], fact.reason, coord)
    return None


def _return(parser, dtype):
    from pcc.frontends.cpp.conditional_expressions import expression_sequence
    coord = parser.cursor.take().coord
    expression = expression_sequence(parser)
    parser._expect(";")
    from pcc.frontends.cpp.conversion_functions import converted
    expression = converted(parser, expression, unqualified(dtype), coord)
    parser._require_value(expression)
    parser._convert(expression, dtype, coord)
    return converted_fact(parser._constant_fact(expression), dtype, parser.types, coord)


def _if(parser, dtype):
    from pcc.frontends.cpp.retained_templates import skip_statement
    coord = parser.cursor.take().coord
    parser._accept("constexpr")
    parser._expect("(")
    condition = parser._expression()
    parser._expect(")")
    from pcc.frontends.cpp.conversion_functions import converted
    condition = converted(parser, condition, "bool", coord, direct=True)
    parser._convert(condition, "bool", coord, contextual=True)
    fact = converted_fact(parser._constant_fact(condition), "bool", parser.types, coord)
    if fact.status != KNOWN:
        return operands_fact(dtype, [fact], fact.reason, coord)
    if fact.value:
        result = _substatement(parser, dtype)
        if result is not None:
            return result
        if parser._accept("else"):
            skip_statement(parser)
        return None
    skip_statement(parser)
    return _substatement(parser, dtype) if parser._accept("else") else None


def _substatement(parser, dtype):
    parent = parser.scope
    parser.scope = Scope(parent)
    try:
        return _statement(parser, dtype)
    finally:
        parser.scope = parent


def reached(condition, value):
    """Whether evaluation goes on to the operand that `condition == value` selects."""
    fact = condition.constant_fact
    return fact is not None and fact.status == KNOWN and bool(fact.value) == value


def returns_list_ahead(parser):
    """Whether `f(`, with a constexpr function template `f`, starts the initializer of a static class object."""
    if parser._peek().kind != "ID" and parser._peek().value not in (":", "::"):
        return False
    with parser.cursor.tentative():
        symbol = parser.scope.resolve_name(parser._name())
        return (symbol is not None and symbol.kind == "function" and parser._peek().value == "("
                and any([candidate.constexpr_function and candidate.retained_body is not None
                         for candidate in symbol.overloads]))


def returned_list(parser):
    """The `C{...}` that a call of a constexpr function template returns.

    The body must be one return statement that names no parameter of the
    function. The call instantiates no function.
    """
    from pcc.frontends.cpp.array_references import argument_types
    from pcc.frontends.cpp.member_template_calls import select
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.retained_class_templates import enter, leave, parameter_scope
    from pcc.frontends.cpp.sema import resolve_overload
    from pcc.frontends.cpp.types import PointerType
    name = parser._name()
    group = parser.scope.resolve_name(name)
    parser._expect("(")
    parser.unevaluated_depth += 1
    try:
        arguments = [parser._decay_array(argument) for argument in parser._call_arguments()]
    finally:
        parser.unevaluated_depth -= 1
    if getattr(group, "class_owner", None) is not None:
        selected = select(parser, group, Expression(None, PointerType(group.class_owner)), arguments, name.coord)
        parser.scope.check_member_access(selected, name.coord)
    else:
        selected = resolve_overload(group, argument_types(arguments), parser.types, name.coord,
                                    [argument.null_pointer for argument in arguments],
                                    [argument.lvalue or argument.assignment_result for argument in arguments])
    origin = selected.template_origin
    tokens = [] if origin is None or not origin.constexpr_function else [token.value for token in origin.retained_body]
    named = [] if origin is None else [symbol.name for symbol in origin.parameter_symbols if symbol is not None]
    if (tokens[1:2] != ["return"] or tokens.count(";") != 1 or tokens[-2] != ";"
            or getattr(selected, "class_owner", None) is not None and not selected.method_static
            or any([token in named for token in tokens])):
        raise CppDiagnostic("cpp.unsupported.constant-evaluation",
                            "a constant class object from this call is not implemented", name.coord)
    scope = parameter_scope(origin.definition_scope, origin.body_parameters, selected.template_arguments)
    previous = parser.retained_parameters
    saved = enter(parser, origin.retained_body[2:-1], scope, previous if previous is not None else scope,
                  origin.definition_serial)
    try:
        expression = parser._expression()
        parser._expect(";")
        if unqualified(expression.dtype) is not unqualified(selected.dtype):
            raise CppDiagnostic("cpp.unsupported.constant-evaluation",
                                "a conversion of the returned value is not implemented", name.coord)
        return expression
    except CppDiagnostic as error:
        raise CppDiagnostic(error.code, error.message + " (while evaluating " + selected.name + " at "
                            + str(name.coord) + ")", error.coord)
    finally:
        leave(parser, saved)
