"""The placeholder type `auto` ([dcl.spec.auto]).

`[const] auto` starts the declaration of block-scope objects, and of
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

`[const] C name = expression;`, where C names a class template, is implemented
for block-scope objects whose initializer is a specialization of C. Its type
is then the deduced one: the copy deduction candidate is at least as
specialized as a candidate from a constructor of C, and is preferred
([over.match.class.deduct]/1, [temp.func.order], [over.match.best]/1.10).

`decltype(auto)`, deduced return types, references to arrays and functions,
and deduction from constructor arguments stay explicit gaps.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import ConstType, ReferenceType, pointer_type, qualify_const, unqualified


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.placeholder-types", message, coord)


def ahead(parser):
    """Whether the declaration here starts with `[const] auto`."""
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value == "const":
        index += 1
    return tokens[index].value == "auto"


def deduced_type(parser):
    """Take `[const] auto [const]` and return the type that it stands for."""
    constant = False
    token = None
    while parser._peek().value in ("const", "auto"):
        specifier = parser.cursor.take()
        if specifier.value == "const":
            constant = True
        elif token is not None:
            raise CppDiagnostic("cpp.duplicate-specifier", "duplicate 'auto'", specifier.coord)
        else:
            token = specifier
    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        unsupported(token.coord, "a placeholder type is not implemented in this template definition")
    dtype = _of_declarators(parser, constant, token.coord)
    return qualify_const(dtype) if constant else dtype


def _of_declarators(parser, constant, coord):
    """The type that every declarator here deduces. Nothing is consumed."""
    position, parent = parser.cursor.position, parser.scope
    parser.scope = Scope(parent)
    parser.unevaluated_depth += 1
    depth, parser.placeholder_depth = parser.placeholder_depth, parser.unevaluated_depth
    deduced = None
    try:
        while True:
            operators = []
            while parser._peek().value in ("*", "&", "&&", "const"):
                operators.append(parser.cursor.take().value)
            if parser._peek().kind != "ID":
                unsupported(parser._peek().coord, "a placeholder type requires a named object here")
            name = parser._identifier()
            parser.scope.declare(Symbol(name.value, "placeholder", name.coord))
            expression = _initializer(parser, name.coord)
            dtype = _deduced(parser, operators, expression, constant, name.coord)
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


def _deduced(parser, operators, expression, constant, coord):
    """The type of `auto` in `[const] auto operators name = expression`."""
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
        if constant and not pointers and isinstance(dtype, ConstType):
            dtype = dtype.base
    for operator in reversed(pointers):
        if operator == "const":
            continue
        if not pointer_type(unqualified(dtype)):
            raise CppDiagnostic("cpp.invalid-placeholder", "'auto *' requires a pointer", coord)
        dtype = unqualified(dtype).pointee
    if reference == "&&" and not pointers and not constant and (expression.lvalue or expression.assignment_result):
        return ReferenceType(dtype)
    return dtype


def class_template_ahead(parser):
    """The class template C of a declaration `[const] C name = expression` here, or None."""
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value == "const":
        index += 1
    if (tokens[index].kind != "ID" or tokens[index + 1].kind != "ID" or tokens[index + 2].value != "="
            or tokens[index + 3].value == "{"):
        return None
    symbol = parser.scope.lookup(tokens[index].value)
    return symbol if symbol is not None and symbol.kind == "class-template" else None


def deduced_class_type(parser, template):
    """Take `[const] C` and return the specialization of C that the initializer has."""
    constant = parser._accept("const") is not None
    token = parser.cursor.take()
    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        unsupported(token.coord, "class template argument deduction is not implemented in this template definition")
    dtype = _of_initializer(parser)
    if getattr(dtype, "template_origin", None) is not template:
        unsupported(token.coord, "class template arguments are deduced only from a specialization of '"
                    + template.name + "'")
    return qualify_const(dtype) if constant else dtype


def _of_initializer(parser):
    """The type of the initializer in `name = expression` here, which is not consumed."""
    position = parser.cursor.position
    name = parser._identifier()
    parser._expect("=")
    parent = parser.scope
    parser.scope = Scope(parent)
    parser.scope.declare(Symbol(name.value, "placeholder", name.coord))
    parser.unevaluated_depth += 1
    try:
        dtype = initializer_type(parser, parser._expression(), name.coord)
        if parser._peek().value != ";":
            unsupported(parser._peek().coord, "several declarators of a placeholder type are not implemented")
    finally:
        parser.unevaluated_depth -= 1
        parser.scope = parent
        parser.cursor.position = position
    return dtype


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
