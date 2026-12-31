"""The placeholder type `auto` ([dcl.spec.auto]).

`auto` with its cv-qualifiers starts the declaration of block-scope objects, and of
`static constexpr` data members. Pointer and reference operators may follow
it. The deduced type is the one that a function template would deduce for a
parameter declared that way ([temp.deduct.call]): without a reference, arrays
and functions decay and top-level cv-qualifiers are dropped, and `auto &&`
becomes `T &` for an lvalue. Each declarator of a list must deduce the same
type. `auto x = {...}` declares a std::initializer_list.

The initializers are parsed twice: first unevaluated, for their types alone,
and then as those of an ordinary declaration of that type. A name is
declared without a type while its own initializer is read, because
[dcl.spec.auto]/10 makes its use ill-formed.

deduction_guides.py deduces the arguments of a class template.

`decltype(auto)`, deduced return types, and references to arrays and functions
stay explicit gaps.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import (
    ConstType, ReferenceType, array_type, const_qualified, pointer_type, qualify_const, qualify_volatile, unqualified,
    volatile_qualified,
)

_QUALIFIERS = ("const", "volatile")


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.placeholder-types", message, coord)


def ahead(parser):
    """Whether the declaration here starts with `auto` or a cv-qualified one."""
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value in _QUALIFIERS:
        index += 1
    return tokens[index].value == "auto"


def deduced_type(parser):
    """Take `auto` with the qualifiers around it, and return the type that it stands for."""
    qualifiers = set()
    token = None
    while parser._peek().value in ("auto", *_QUALIFIERS):
        specifier = parser.cursor.take()
        if specifier.value in _QUALIFIERS:
            qualifiers.add(specifier.value)
        elif token is not None:
            raise CppDiagnostic("cpp.duplicate-specifier", "duplicate 'auto'", specifier.coord)
        else:
            token = specifier
    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        unsupported(token.coord, "a placeholder type is not implemented in this template definition")
    dtype = _of_declarators(parser, qualifiers, token.coord)
    dtype = qualify_volatile(dtype) if "volatile" in qualifiers else dtype
    return qualify_const(dtype) if "const" in qualifiers else dtype


def _of_declarators(parser, qualifiers, coord):
    """The type that every declarator here deduces. Nothing is consumed."""
    position, parent = parser.cursor.position, parser.scope
    parser.scope = Scope(parent)
    parser.unevaluated_depth += 1
    depth, parser.placeholder_depth = parser.placeholder_depth, parser.unevaluated_depth
    deduced = None
    try:
        while True:
            operators = []
            while parser._peek().value in ("*", "&", "&&", *_QUALIFIERS):
                operators.append(parser.cursor.take().value)
            if parser._peek().kind != "ID":
                unsupported(parser._peek().coord, "a placeholder type requires a named object here")
            name = parser._identifier()
            parser.scope.declare(Symbol(name.value, "placeholder", name.coord))
            expression = _initializer(parser, name.coord)
            dtype = deduce(parser, operators, expression, qualifiers, name.coord)
            if deduced is not None and deduced != dtype:
                raise CppDiagnostic("cpp.invalid-placeholder",
                                    "the declarators of a placeholder type deduce different types", name.coord)
            deduced = dtype
            if not parser._accept(","):
                break
            parser.scope.names[name.value] = Symbol(
                name.value, "value", name.coord, dtype=expression.dtype if "&" in operators or "&&" in operators
                else initializer_type(parser, expression, name.coord))
        if parser._peek().value != ";" and parser._peek() is not parser.condition_end:
            unsupported(parser._peek().coord, "this initializer of a placeholder type is not implemented")
    finally:
        parser.unevaluated_depth -= 1
        parser.placeholder_depth = depth
        parser.scope = parent
        parser.cursor.position = position
    return deduced


def _initializer(parser, coord):
    """The expression after `=`, or in `(...)` or `{...}`."""
    from pcc.frontends.cpp.braced_lists import deduce_placeholder
    from pcc.frontends.cpp.initializers import ListInitializer, parse_initializer_list
    from pcc.frontends.cpp.parser import Expression
    token = parser.cursor.take()
    if token.value == "=" and parser._peek().value == "{":
        clauses = parse_initializer_list(parser)
        return Expression(c_ast.InitList([], coord), deduce_placeholder(parser, clauses, coord))
    if token.value == "=":
        return parser._expression()
    if token.value == "(":
        expression = parser._expression()
        parser._expect(")")
        return expression
    if token.value == "{":
        parser.cursor.position -= 1
        clauses = parse_initializer_list(parser).clauses
        if len(clauses) != 1 or isinstance(clauses[0], ListInitializer):
            raise CppDiagnostic("cpp.invalid-placeholder", "a list without '=' must have one expression", coord)
        return clauses[0]
    raise CppDiagnostic("cpp.invalid-placeholder", "a placeholder type requires an initializer", coord)


def deduce(parser, operators, expression, qualifiers, coord):
    """The type of `auto` in `qualifiers auto operators name = expression`."""
    reference = operators[-1] if operators and operators[-1] in ("&", "&&") else None
    pointers = operators[:-1] if reference else operators
    if any(operator in ("&", "&&") for operator in pointers):
        raise CppDiagnostic("cpp.invalid-reference-type", "a declarator cannot apply to a reference", coord)
    if reference is None:
        dtype = initializer_type(parser, expression, coord)
    else:
        dtype = expression.dtype
        from pcc.frontends.cpp.function_pointers import overloaded
        if overloaded(expression) or dtype == "void":
            raise CppDiagnostic("cpp.invalid-placeholder", "this initializer has no type to deduce", coord)
        if not pointers:
            dtype = _without(dtype, qualifiers)
    for operator in reversed(pointers):
        if operator in _QUALIFIERS:
            continue
        if not pointer_type(unqualified(dtype)):
            raise CppDiagnostic("cpp.invalid-placeholder", "'auto *' requires a pointer", coord)
        dtype = unqualified(dtype).pointee
    if reference == "&&" and not pointers and not qualifiers and (expression.lvalue or expression.assignment_result):
        return ReferenceType(dtype)
    return dtype


def _without(dtype, qualifiers):
    """[temp.deduct.type]: the type that these qualifiers make `dtype`, as far as it has them."""
    if not qualifiers or array_type(dtype):
        return dtype.base if "const" in qualifiers and isinstance(dtype, ConstType) else dtype
    plain = unqualified(dtype)
    if volatile_qualified(dtype) and "volatile" not in qualifiers:
        plain = qualify_volatile(plain)
    return qualify_const(plain) if const_qualified(dtype) and "const" not in qualifiers else plain


def initializer_type(parser, expression, coord):
    """The type of a by-value parameter that this expression initializes."""
    from pcc.frontends.cpp.function_pointers import decay, overloaded
    if overloaded(expression):
        raise CppDiagnostic("cpp.invalid-placeholder", "a set of overloaded functions has no type to deduce", coord)
    expression = parser._decay_array(decay(parser, expression))
    dtype = unqualified(expression.dtype)
    if dtype == "void":
        raise CppDiagnostic("cpp.invalid-placeholder", "a placeholder type cannot be void", coord)
    return dtype
