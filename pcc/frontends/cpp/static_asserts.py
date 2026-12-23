"""static_assert declarations, N4659 [dcl.dcl]/6.

The condition is a contextually converted constant expression of type bool. An
expression without a modeled constant value is a gap, not a failed assertion.
"""
from pcc.frontends.cpp.constants import KNOWN, NOT_CONSTANT
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.string_literals import decode


def constant_expression(parser):
    """An expression that is evaluated here, also in an operand that is not, as in `sizeof(char[N])`."""
    depth, parser.unevaluated_depth = parser.unevaluated_depth, 0
    parser.constant_manifest += 1
    try:
        return parser._expression()
    finally:
        parser.constant_manifest -= 1
        parser.unevaluated_depth = depth


def parse(parser):
    coord = parser._expect("static_assert").coord
    if parser.parsing_template or parser.template_function is not None:
        raise CppDiagnostic("cpp.unsupported.template-static-assert",
                            "dependent static_assert requires replay of its declaration", coord)
    parser._expect("(")
    expression = constant_expression(parser)
    from pcc.frontends.cpp.conversion_functions import converted
    expression = converted(parser, expression, "bool", coord, direct=True)
    parser._require_value(expression)
    parser._convert(expression, "bool", coord, contextual=True)
    fact = parser._constant_fact(expression)
    message = ""
    if parser._accept(","):
        literal = parser.cursor.take()
        if literal.kind != "STRING_LITERAL":
            raise CppDiagnostic("cpp.invalid-static-assert", "static_assert requires a string literal message",
                                literal.coord)
        data = decode(literal.value, literal.coord)
        while parser._peek().kind == "STRING_LITERAL":  # [lex.phases]/6
            literal = parser.cursor.take()
            data += decode(literal.value, literal.coord)
        message = ": " + data.decode("utf-8", "replace")
    parser._expect(")")
    parser._expect(";")
    if fact is not None and fact.status == NOT_CONSTANT:
        raise CppDiagnostic("cpp.nonconstant-static-assert",
                            "static_assert requires a constant expression: " + fact.reason, coord)
    if fact is None or fact.status != KNOWN or not isinstance(fact.value, int):
        raise CppDiagnostic("cpp.unsupported.static-assert",
                            "this static_assert condition has no modeled constant value", coord)
    if not fact.value:
        raise CppDiagnostic("cpp.static-assertion-failed", "static assertion failed" + message, coord)
