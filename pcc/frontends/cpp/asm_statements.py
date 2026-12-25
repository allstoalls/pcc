"""[dcl.asm]: asm statements of a function, with the operands of GNU C.

The statement becomes the one of C, whose code generator decides which
templates it knows (pcc/frontends/c/codegen/c_asm.py). An output is a
modifiable lvalue. Explicit gaps: operands of class type and bit-fields,
`asm goto`, and an asm declaration in a namespace.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import array_type, const_qualified, function_type

KEYWORDS = ("asm", "__asm__", "__asm")
_QUALIFIERS = ("volatile", "__volatile__", "__volatile", "inline", "__inline__", "__inline", "goto")


def parse_statement(parser):
    keyword, qualifiers = parser.cursor.take(), []
    while parser._peek().value in _QUALIFIERS:
        qualifiers.append(parser.cursor.take().value)
    if "goto" in qualifiers:
        _unsupported("asm goto is not implemented", keyword.coord)
    parser._expect("(")
    template = _literal(parser)
    outputs, inputs, clobbers = [], [], []
    for section in (outputs, inputs):
        if parser._accept(":") and parser._peek().value not in (":", ")"):
            section.append(_operand(parser, section is outputs))
            while parser._accept(","):
                section.append(_operand(parser, section is outputs))
    if parser._accept(":") and parser._peek().value != ")":
        clobbers.append(_literal(parser))
        while parser._accept(","):
            clobbers.append(_literal(parser))
    parser._expect(")")
    parser._expect(";")
    return c_ast.AsmStatement(template, outputs, inputs, clobbers, (), qualifiers, coord=keyword.coord)


def _unsupported(message, coord):
    raise CppDiagnostic("cpp.unsupported.asm", message, coord)


def _literal(parser):
    """The characters stay as they are spelled: the C code generator reads the escapes."""
    first, texts = parser._peek(), []
    while parser._peek().kind == "STRING_LITERAL":
        texts.append(parser.cursor.take().value)
    if not texts:
        raise CppDiagnostic("cpp.invalid-asm", "an asm statement needs a string literal here", first.coord)
    if any(text[0] != '"' for text in texts):
        _unsupported("only ordinary string literals are implemented in asm statements", first.coord)
    return c_ast.Constant("string", '"' + "".join(text[1:-1] for text in texts) + '"', first.coord)


def _operand(parser, output):
    name = None
    if parser._accept("["):
        name = parser._identifier().value
        parser._expect("]")
    constraint = _literal(parser)
    parser._expect("(")
    coord = parser._peek().coord
    operand = parser._expression()
    parser._expect(")")
    if output != (constraint.value[1:2] in ("=", "+")):
        raise CppDiagnostic("cpp.invalid-asm", "the constraint of an output, and of no input, starts with '=' or '+'",
                            constraint.coord)
    if output and (not operand.lvalue or const_qualified(operand.dtype)
                   or array_type(operand.dtype) or function_type(operand.dtype)):
        raise CppDiagnostic("cpp.invalid-asm", "an output of an asm statement is a modifiable lvalue", coord)
    if is_class_type(operand.dtype) or operand.bit_field:
        _unsupported("an operand of class type or a bit-field is not implemented", coord)
    if not output:
        parser._require_value(operand)
    return constraint, operand.node, name
