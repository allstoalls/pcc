"""Conversion functions to scalar types.

N4659 [class.conv.fct], [over.match.conv], [over.best.ics]/4, [conv]/3-6,
[expr.static.cast]/4 and [over.built]. An implicit conversion of a class value
to a scalar calls the function whose result converts best to that type. A
direct-initialization can also call an `explicit` function for its exact type,
and so can a contextual conversion to bool.

A built-in operator accepts the promoted result of the only function that a
class has. The choice between several depends on the ranking of all built-in
candidates and is diagnosed. An operator function competes with the built-in
operator, whose operand needs the user-defined conversion.

Conversion functions that produce references or classes stay unsupported.
Itanium ABI 5.1.5.3 names a conversion function `cv <type>`.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.exception_specifications import parse_exception_specification
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import (
    PointerType, _mangle_type, array_type, const_qualified, function_type, is_enum_type, pointer_type, unqualified,
    volatile_qualified,
)


def _unsupported(message, coord):
    raise CppDiagnostic("cpp.unsupported.classes", message, coord)


def name_for(dtype):
    """The scope's name of the function. A type that is no name gives its encoding."""
    return "operator " + (dtype if isinstance(dtype, str) else _mangle_type(dtype, []))


def _declarator(parser):
    """The type, the const qualifier and the exception specification after `operator`."""
    coord = parser._expect("operator").coord
    dtype = unqualified(parser._abstract_pointer_type(parser._type(check_lowering=False)))
    if not (parser.types.arithmetic_operand(dtype) or is_enum_type(dtype)
            or pointer_type(dtype) and not function_type(unqualified(dtype).pointee)):
        _unsupported("conversion functions are implemented for arithmetic, enumeration and object pointer types only",
                     coord)
    parser._expect("(")
    if parser._peek().value != ")":
        raise CppDiagnostic("cpp.invalid-conversion-function", "a conversion function has no parameters", coord)
    parser._expect(")")
    const = parser._accept("const") is not None
    return dtype, const, parse_exception_specification(parser) is True, coord


def _declaration(parser, symbol, coord):
    from pcc.frontends.cpp.members import object_pointer_type
    parser.function_projection_names.add(symbol.c_name)
    this = Symbol("this", "value", coord, c_name=parser._local_projection_name("this"),
                  dtype=object_pointer_type(symbol))
    declaration = parser._decl(symbol.c_name, symbol.conversion_type, coord)
    declaration.type = c_ast.FuncDecl(
        c_ast.ParamList([parser._decl(this.c_name, this.dtype, coord)], coord), declaration.type, coord)
    return declaration, this


def parse(parser, definition, explicit, constexpr, inline=False):
    from pcc.frontends.cpp.inline_constructors import collect_body
    from pcc.frontends.cpp.inline_methods import DeferredMethod, own_definition, static_definitions
    from pcc.frontends.cpp.members import declare_member_function

    dtype, const, nonthrowing, coord = _declarator(parser)
    declared_only = parser._peek().value == ";"
    if (parser._peek().value != "{" and not declared_only
            or declared_only and (constexpr or getattr(definition.dtype, "instantiation", None) is not None)):
        _unsupported("this declaration of a conversion function is not implemented", parser._peek().coord)
    if not declared_only and definition.dtype.internal_linkage and not static_definitions(definition.dtype):
        raise CppDiagnostic("cpp.unsupported.class-linkage",
                            "in-class methods of internal-linkage classes require distinct definition ownership", coord)
    symbol = Symbol(name_for(dtype), "function", coord, arity=0, dtype=dtype, parameters=())
    symbol.conversion_type = dtype
    symbol.conversion_explicit = explicit
    symbol.constexpr = symbol.constexpr_function = constexpr
    symbol = declare_member_function(definition, symbol, const)
    symbol.nonthrowing, symbol.explicit_inline = nonthrowing, inline
    from pcc.frontends.cpp.exceptions import declare_nonthrowing
    declare_nonthrowing(parser, symbol)
    definition.conversion_functions.append(symbol)
    if declared_only:
        parser._expect(";")
        return _declaration(parser, symbol, coord)[0]
    own_definition(symbol)
    declaration, this = _declaration(parser, symbol, coord)
    definition.inline_methods.append(DeferredMethod(
        symbol, dtype, Scope(parser.scope), [], declaration, this, collect_body(parser), coord))
    return declaration


def _owner(parser):
    """The class that `C::` before `operator` names, or None."""
    from pcc.frontends.cpp.declarators import QualifiedName, _scope_separator
    cursor = parser.cursor
    global_scope = _scope_separator(cursor) is not None
    parts = []
    while cursor.peek().kind == "ID" and cursor.peek().value != "operator":
        parts.append(cursor.take())
        if _scope_separator(cursor) is None:
            return None
    if not parts or cursor.peek().value != "operator":
        return None
    target = parser.scope.resolve_name(QualifiedName(parts, global_scope, parts[0].coord))
    if target is None or target.kind != "type" or not is_class_type(target.dtype):
        return None
    return unqualified(target.dtype)


def definition_ahead(parser):
    with parser.cursor.tentative():
        return _owner(parser) is not None


def parse_definition(parser, inline=False):
    """`C::operator T() const {...}`, whose type is looked up in the class."""
    from pcc.frontends.cpp.inline_methods import define_outside
    from pcc.frontends.cpp.members import declare_member_function
    from pcc.frontends.cpp.classes import require_complete
    parent, coord = parser.scope, parser._peek().coord
    owner = _owner(parser)
    require_complete(owner, coord)
    enclosing = owner.declaration_scope
    while enclosing is not None and enclosing is not parent:
        enclosing = enclosing.parent
    if enclosing is None:
        raise CppDiagnostic("cpp.member-definition-namespace",
                            "a member definition must be in an enclosing namespace", coord)
    definition = owner.definition
    parser.scope = Scope(definition.scope)
    try:
        dtype, const, nonthrowing, coord = _declarator(parser)
        if parser._peek().value != "{":
            raise CppDiagnostic("cpp.member-definition-required",
                                "an out-of-class member declaration must be a definition", coord)
        symbol = declare_member_function(definition, Symbol(
            name_for(dtype), "function", coord, arity=0, dtype=dtype, parameters=()), const, outside=True)
        if symbol.nonthrowing != nonthrowing:
            raise CppDiagnostic("cpp.conflicting-exception-specification",
                                "the definition has a different exception specification", coord)
        scope = parser.scope
    finally:
        parser.scope = parent
    declaration, this = _declaration(parser, symbol, coord)
    define_outside(parser, symbol, declaration, inline, coord)
    return parser._bind_function_body(symbol, dtype, scope, [], declaration, this, definition, coord)


def _declared(dtype):
    """The conversion functions of a class that no function of a nearer class hides."""
    from pcc.frontends.cpp.inheritance import direct_base
    found, hidden = [], []
    current = unqualified(dtype)
    while current is not None and current.definition is not None:
        functions = current.definition.conversion_functions
        for function in functions:
            if function.name not in hidden:
                found.append(function)
        for function in functions:
            hidden.append(function.name)
        current = direct_base(current)
    return found


def _callable(source):
    """The declared functions that this object can call, each with the rank of its object parameter."""
    if not is_class_type(source) or volatile_qualified(source):
        return []
    constant = const_qualified(source)
    return [(function, int(function.method_const and not constant)) for function in _declared(source)
            if function.method_const or not constant]


def select(source, destination, types, *, direct=False):
    """[over.match.conv]: the best functions for this conversion. More than one are ambiguous."""
    best, best_rank = [], None
    if is_class_type(destination):
        return best
    destination = unqualified(destination)
    for function, object_rank in _callable(source):
        result = function.conversion_type
        rank = types.conversion_rank(result, destination)
        if rank is None or function.conversion_explicit and not (direct and rank == 0):
            continue
        # [over.match.best]/1: the object parameter decides before the conversion of the result.
        rank = 8 * object_rank + 2 * rank + int(pointer_type(result) and destination == "bool")
        if best_rank is None or rank < best_rank:
            best, best_rank = [function], rank
        elif rank == best_rank:
            best.append(function)
    return best


def _known(parser, dtype):
    """Whether the frontend sees each conversion of this class, so that finding none is an error."""
    from pcc.frontends.cpp.references import ordinary_class_result_context
    owner = unqualified(dtype)
    return owner.definition is not None and owner.closure is None and ordinary_class_result_context(parser)


def _call(parser, expression, function, coord):
    from pcc.frontends.cpp.class_result_guards import pending_node
    from pcc.frontends.cpp.class_temporaries import through_object
    from pcc.frontends.cpp.class_values import available, through_temporary
    from pcc.frontends.cpp.empty_values import empty_value
    from pcc.frontends.cpp.members import call_member, single_overload
    if pending_node(expression.node):
        return through_object(parser, expression, coord, lambda held: _call(parser, held, function, coord))
    if expression.xvalue_object is not None:
        expression = expression.xvalue_object
    if not expression.lvalue:
        if not available(parser, expression.dtype) and not empty_value(unqualified(expression.dtype)):
            raise CppDiagnostic("cpp.unsupported.class-conversions",
                                "a conversion of this class temporary is not implemented", coord)
        return through_temporary(parser, expression, coord, lambda held: _call(parser, held, function, coord))
    return call_member(parser, single_overload(function, function, coord),
                       parser._unary_expression("&", expression, coord), [], coord)


def converted(parser, expression, destination, coord, *, direct=False):
    """The scalar that a class value gives on its way to `destination`.

    Another expression, and a class whose conversions are not modeled here,
    stays as it is. The standard conversion to `destination` is left to the caller.
    """
    if (not is_class_type(expression.dtype) or is_class_type(destination) or destination == "void"
            or not _known(parser, expression.dtype)):
        return expression
    functions = select(expression.dtype, destination, parser.types, direct=direct)
    if not functions:
        raise CppDiagnostic("cpp.invalid-conversion", "the class has no conversion function for this type", coord)
    if len(functions) > 1:
        raise CppDiagnostic("cpp.ambiguous-conversion", "several conversion functions convert equally well", coord)
    return _call(parser, expression, functions[0], coord)


def _only(source, types, accepted=None):
    """The function that a built-in operator uses, None, or a diagnosed choice.

    Each result type is the parameter of some built-in candidate. If all of
    them select one function, no other candidate can be better.
    """
    chosen = None
    for function, _rank in _callable(source):
        if function.conversion_explicit or accepted is not None and not accepted(function.conversion_type):
            continue
        best = select(source, function.conversion_type, types)
        if len(best) != 1 or chosen is not None and best[0] is not chosen:
            raise CppDiagnostic("cpp.unsupported.class-operators",
                                "a built-in operator for a class with several conversion functions is not implemented",
                                function.coord)
        chosen = best[0]
    return chosen


def operand(parser, expression, coord, accepted=None):
    """[over.match.oper]/3: the scalar operand that a class value gives a built-in operator.

    An expression without one stays as it is.
    """
    if not is_class_type(expression.dtype) or not _known(parser, expression.dtype):
        return expression
    function = _only(expression.dtype, parser.types, accepted)
    return expression if function is None else _call(parser, expression, function, coord)


def constant_operand(parser, expression, coord):
    """[expr.const]/4: the integral value that a class gives a converted constant expression."""
    return operand(parser, expression, coord,
                   lambda dtype: parser.types.integral(dtype) or is_enum_type(dtype))


def builtin_operand(dtype, types):
    """The parameter type of the built-in candidate for this operand, or None."""
    if array_type(dtype):
        return PointerType(dtype.element)
    dtype = unqualified(dtype)
    if is_class_type(dtype):
        function = _only(dtype, types)
        return None if function is None else builtin_operand(function.conversion_type, types)
    if is_enum_type(dtype) and dtype.scoped or not types.arithmetic_operand(dtype):
        return dtype
    return types.promote(dtype)


def explicit(parser, expression, target, coord):
    """The explicit conversion of a class value to the scalar `target`, or None."""
    from pcc.frontends.cpp.constants import converted_fact
    from pcc.frontends.cpp.parser import Expression
    target = unqualified(target)
    if not is_class_type(expression.dtype) or is_class_type(target) or target == "void":
        return None
    result = converted(parser, expression, target, coord, direct=True)
    if result is expression or unqualified(result.dtype) == target:
        return None if result is expression else result
    return Expression(parser._convert(result, target, coord, force=True), target,
                      constant_fact=converted_fact(parser._constant_fact(result), target, parser.types, coord,
                                                   allow_scoped=True))
