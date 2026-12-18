"""The placeholder type `auto` ([dcl.spec.auto]).

`[const] auto name = expression;` is implemented for block-scope objects and
for `static constexpr` data members. The deduced type is the type of a
by-value parameter that the initializer would initialize ([temp.deduct.call]):
arrays and functions decay, and top-level cv-qualifiers are dropped.

The initializer is parsed twice: first unevaluated, for its type alone, and
then as the initializer of an ordinary declaration of that type. The name is
declared without a type during the first pass, because [dcl.spec.auto]/10
makes its use ill-formed.

`[const] C name = expression;`, where C names a class template, is implemented
for block-scope objects whose initializer is a specialization of C. Its type
is then the deduced one: the copy deduction candidate is at least as
specialized as a candidate from a constructor of C, and is preferred
([over.match.class.deduct]/1, [temp.func.order], [over.match.best]/1.10).

`auto *`, `auto &`, `decltype(auto)`, other initializers, deduced return types
and deduction from constructor arguments stay explicit gaps.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import qualify_const, unqualified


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
    position = parser.cursor.position
    tokens = parser.cursor.tokens
    if tokens[position].kind != "ID" or tokens[position + 1].value != "=" or tokens[position + 2].value == "{":
        unsupported(token.coord, "a placeholder type requires 'auto name = expression' here")
    dtype = _of_initializer(parser)
    return qualify_const(dtype) if constant else dtype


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
        dtype = _initializer_type(parser, parser._expression(), name.coord)
        if parser._peek().value != ";":
            unsupported(parser._peek().coord, "several declarators of a placeholder type are not implemented")
    finally:
        parser.unevaluated_depth -= 1
        parser.scope = parent
        parser.cursor.position = position
    return dtype


def _initializer_type(parser, expression, coord):
    from pcc.frontends.cpp.function_pointers import decay, overloaded
    if overloaded(expression):
        raise CppDiagnostic("cpp.invalid-placeholder", "a set of overloaded functions has no type to deduce", coord)
    expression = parser._decay_array(decay(parser, expression))
    dtype = unqualified(expression.dtype)
    if dtype == "void":
        raise CppDiagnostic("cpp.invalid-placeholder", "a placeholder type cannot be void", coord)
    return dtype
