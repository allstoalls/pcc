"""Unevaluated type formation, N4659 [dcl.type.simple]/4.

https://timsong-cpp.github.io/cppwp/n4659/dcl.type.simple#4
Dependent and placeholder types remain explicit capability boundaries. The
result type of a retained function template is parsed for each specialization.
No operand AST is emitted, and no spelling is substituted into source text.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic


def _names_dependent(parser):
    """Whether the operand of the `decltype` at the cursor names a template parameter, or something typed by one.

    A name that lookup does not find here, such as a member after `.`, counts as dependent.
    """
    from pcc.frontends.cpp.retained_templates import attribute_end
    from pcc.frontends.cpp.templates import dependent
    tokens, start = parser.cursor.tokens, parser.cursor.position
    for token in tokens[start + 1:attribute_end(tokens, start)]:
        if token.value == "this":
            return True
        if token.kind != "ID":
            continue
        symbol = parser.scope.lookup(token.value)
        if symbol is None or symbol.kind not in ("value", "type", "function", "enumerator", "namespace") or (
                symbol.kind in ("value", "type") and dependent(symbol.dtype)
                or any([candidate.template_parameters for candidate in symbol.overloads])):
            return True
    return False


def parse_decltype(parser):
    if (parser.parsing_template and parser.template_function is None and not parser.instantiating_template
            and not _names_dependent(parser)):
        parser.parsing_template = False
        try:
            return parse_decltype(parser)
        finally:
            parser.parsing_template = True
    token = parser._expect("decltype")
    parser._expect("(")
    if parser.parsing_template or parser.instantiating_template:
        raise CppDiagnostic("cpp.unsupported.decltype-templates",
                            "dependent decltype and template replay are not implemented", token.coord)
    if parser._peek().value == "auto":
        raise CppDiagnostic("cpp.unsupported.decltype-auto",
                            "decltype(auto) requires placeholder deduction", token.coord)
    from pcc.frontends.cpp.conditional_expressions import expression_sequence
    parser.unevaluated_depth += 1
    try:
        expression = expression_sequence(parser)
        parser._expect(")")
    finally:
        parser.unevaluated_depth -= 1
    return type_of(expression, token.coord)


def type_of(expression, coord):
    """[dcl.type.simple]/4: what `decltype` gives for this expression."""
    if expression.symbol is not None and expression.symbol.kind == "function":
        raise CppDiagnostic("cpp.unsupported.decltype-functions",
                            "function entity decltype requires overload/type formation", coord)
    if expression.decltype_entity is not None:
        return expression.decltype_entity
    if expression.xvalue_object is not None:
        from pcc.frontends.cpp.references import rvalue_reference
        return rvalue_reference(expression.xvalue_object.dtype, coord)
    if expression.lvalue or expression.assignment_result:
        from pcc.frontends.cpp.types import ReferenceType, array_type
        if array_type(expression.dtype) or getattr(expression, "bit_field", False):
            raise CppDiagnostic("cpp.unsupported.references",
                                "decltype of this glvalue requires another reference type", coord)
        return ReferenceType(expression.dtype)
    return expression.dtype
