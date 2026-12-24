"""C++17 ordinary one-code-unit character expressions ([lex.ccon]).

Use the target-owned escape decoder already used for C++ preprocessing, but
retain the language's distinct char type in Sema and the C projection. The
prefixes L, u and U give the types wchar_t, char16_t and char32_t.
Multicharacter literals and the prefix u8 remain explicit boundaries.
"""

from pcc.frontends.c.c_character_literals import parse_c_character_constant
from pcc.frontends.cpp.constants import known
from pcc.frontends.cpp.diagnostics import CppDiagnostic


_PREFIXED = {"L": "wchar_t", "u": "char16_t", "U": "char32_t"}


def _universal_character(parser, token, prefix):
    """A prefixed literal that is one universal-character-name."""
    from pcc.frontends.cpp.string_literals import decode
    dtype, body = _PREFIXED[prefix], token.value[len(prefix) + 1:-1]
    text = decode('"' + body + '"', token.coord).decode("utf-8")
    if len(text) != 1 or ord(text) >> parser.types.width(dtype):
        raise CppDiagnostic("cpp.invalid-character-literal", "the character does not fit in one code unit", token.coord)
    return _value(parser, ord(text), dtype, token.coord)


def _value(parser, value, dtype, coord):
    # Never project a C++ char literal as a C int literal. Also never inherit
    # the integer literal zero's null-pointer-constant status: '\\0' is a char
    # literal, not the integer literal required by [conv.ptr]/1 in C++17.
    from pcc.frontends.cpp.parser import Expression
    kind = "int" if abs(value) < 1 << 31 else "unsigned int"
    integer = parser._literal("int", str(abs(value)) + ("" if kind == "int" else "u"), kind, coord, abs(value))
    if value < 0:
        integer = parser._unary_expression("-", integer, coord)
    return Expression(parser._convert(integer, dtype, coord, force=True), dtype, constant_fact=known(dtype, value, coord))


def character_expression(parser, token):
    prefix = token.value[:token.value.index("'")]
    if prefix and prefix not in _PREFIXED:
        raise CppDiagnostic("cpp.unsupported.character-literals",
                            "prefixed character expressions require encoding/type semantics", token.coord)
    index = len(prefix) + 1
    while index < len(token.value) - 1:
        if token.value[index] == "\\":
            index += 1
            escape = token.value[index:index + 1]
            # The shared C decoder has C11 UCN restrictions. Do not apply
            # them to C++17 [lex.charset]/2, which permits basic characters
            # in literal UCNs; keep that not-yet-owned conversion explicit.
            if escape in ("u", "U"):
                if prefix:
                    return _universal_character(parser, token, prefix)
                raise CppDiagnostic("cpp.unsupported.character-literals",
                                    "universal character expressions require C++ encoding semantics", token.coord)
            if escape not in "abfnrtv'\"?\\01234567x":
                raise CppDiagnostic("cpp.unsupported.character-literals",
                                    "conditionally-supported escape semantics are not implemented", token.coord)
        index += 1
    try:
        value, dtype, end = parse_c_character_constant(
            token.value, target_triple=parser.types.target_triple, cpp=True,
        )
    except ValueError as error:
        if "not representable" in str(error):
            raise CppDiagnostic("cpp.unsupported.character-literals",
                                "out-of-range numeric character escapes require implementation-defined semantics", token.coord)
        raise CppDiagnostic("cpp.invalid-character-literal", str(error), token.coord)
    if end != len(token.value):
        raise CppDiagnostic("cpp.invalid-character-literal", "trailing character literal input", token.coord)
    if prefix:
        dtype = _PREFIXED[prefix]
    elif dtype != "char":
        raise CppDiagnostic("cpp.unsupported.character-literals",
                            "multicharacter and multibyte character expressions require encoding semantics", token.coord)
    return _value(parser, value, dtype, token.coord)
