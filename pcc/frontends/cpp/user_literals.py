"""User-defined literals: `12_km`, `"text"_name`, `1.5ms`.

N4659 [lex.ext], [over.literal]. A literal and the name that follows it without
a space are one token, `USER_LITERAL`. Its value is a call of the function
`operator""suffix`, with the number, the characters and their count, or, for a
raw literal operator, the spelling of the number as a string. The numeric
literal operator templates are diagnosed.
"""
import re

from pcc.frontends.c.c_abi_layout import c_size_type_name
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import PointerType, qualify_const, unqualified

NUMBERS = ('INT_CONST_DEC', 'INT_CONST_OCT', 'INT_CONST_HEX', 'INT_CONST_BIN', 'FLOAT_CONST', 'HEX_FLOAT_CONST')
TEXTS = ('STRING_LITERAL', 'WSTRING_LITERAL', 'CHAR_CONST', 'WCHAR_CONST')
# Names without an underscore are reserved for the library. Another name after a literal stays a token
# of its own, as in `extern "C"void f();`.
_LIBRARY = frozenset('h min s ms us ns if i il d y sv'.split())
_FLOATING = re.compile(r'0[xX][0-9a-fA-F]*\.?[0-9a-fA-F]*[pP][+-]?[0-9]+|([0-9]+\.[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?'
                       r'|[0-9]+[eE][+-]?[0-9]+')
_INTEGER = re.compile(r'0[xX][0-9a-fA-F]+|0[bB][01]+|[0-9]+')
# [over.literal]/3: the parameters of a literal operator besides a string and its length.
_CHARACTERS = ('char', 'wchar_t', 'char16_t', 'char32_t')
_SINGLE = ('unsigned long long', 'long double') + _CHARACTERS


def joined(previous, spelling):
    """The value of the token that a literal and the adjacent `spelling` make, or None."""
    if previous.kind not in NUMBERS + TEXTS or not (spelling[0].isalpha() or spelling[0] == '_'):
        return None
    literal, suffix = _split(previous.value + spelling)[1:]
    return literal + suffix if suffix[0] == '_' or suffix in _LIBRARY else None


def _split(spelling):
    for form, quote in (('string', '"'), ('character', "'")):
        if quote in spelling:
            end = spelling.rindex(quote) + 1
            return form, spelling[:end], spelling[end:]
    for form, pattern in (('floating', _FLOATING), ('integer', _INTEGER)):
        match = pattern.match(spelling)
        if match is not None:
            return form, match.group(), spelling[match.end():]
    raise ValueError('not a user-defined literal: ' + spelling)


def name_length(tokens, index):
    """How many tokens after `operator` at `index` make the name of a literal operator, or 0."""
    token = tokens[index + 1]
    if token.kind == 'USER_LITERAL':
        return 1
    return 2 if token.kind == 'STRING_LITERAL' and tokens[index + 2].value[0].isidentifier() else 0


def operator_name(parser):
    """The name after `operator`: `operator""_x` for both `""_x` and `"" _x`."""
    token = parser.cursor.take()
    spelling = token.value if token.kind == 'USER_LITERAL' else token.value + parser.cursor.take().value
    form, literal, suffix = _split(spelling)
    if literal != '""':
        raise CppDiagnostic('cpp.invalid-literal-operator', 'the string of a literal operator name is empty', token.coord)
    return 'operator' + literal + suffix


def validate(name, parameters, *, member, variadic, linkage):
    """[over.literal]/2-6."""
    def invalid(message):
        raise CppDiagnostic('cpp.invalid-literal-operator', message, name.coord)

    if member:
        invalid('a literal operator is not a member')
    if linkage == 'C':
        invalid('a literal operator cannot have C linkage')
    plain = [unqualified(dtype) for dtype in parameters]
    text = isinstance(plain[0], PointerType) if plain else False
    if text:
        element = next((item for item in _CHARACTERS if plain[0].pointee == qualify_const(item)), None)
        text = element is not None and (
            len(plain) == 2 and plain[1] in ('unsigned long', 'unsigned long long', 'unsigned int')
            or len(plain) == 1 and element == 'char')
    if variadic or not (text or len(plain) == 1 and plain[0] in _SINGLE):
        invalid('these are not the parameters of a literal operator')


def _overloads(symbol):
    return [] if symbol is None else getattr(symbol, 'overloads', None) or [symbol]


def text_ahead(parser):
    return parser._peek().kind == 'USER_LITERAL' and '"' in parser._peek().value


def expression(parser, token, before=()):
    """The value of a literal token ([lex.ext]/3-6), in place of which its call is parsed.

    `before` has the strings without a suffix that stand before it.
    """
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    form, literal, suffix = _split(token.value)
    name = 'operator""' + suffix
    symbol = parser.scope.lookup(name, token.coord, members=False)
    taken = [[unqualified(dtype) for dtype in item.parameters or ()] for item in _overloads(symbol)
             if item.kind == 'function']
    if form in ('integer', 'floating'):
        single = _SINGLE[form == 'floating']
        if [single] in taken:
            arguments = literal + ('ULL' if form == 'integer' else 'L')
        elif any(len(item) == 1 and isinstance(item[0], PointerType) for item in taken):
            arguments = '"' + literal + '"'
        elif taken:
            raise CppDiagnostic('cpp.no-viable-overload', "no '" + name + "' takes this literal", token.coord)
        else:
            _undeclared(name, symbol, token)
    elif not taken:
        _undeclared(name, symbol, token)
    elif form == 'string':
        parts = [*before, literal]
        while parser._peek().kind in TEXTS[:2] or text_ahead(parser):
            # [lex.ext]/8: adjacent strings are joined, and all their suffixes are the same.
            following = parser.cursor.take()
            part = _split(following.value)
            if part[2] not in ('', suffix):
                raise CppDiagnostic('cpp.invalid-literal', 'adjacent strings with different suffixes', following.coord)
            parts.append(part[1])
        text = ' '.join(parts)
        size = 'UL' if c_size_type_name(parser.types.target_triple) == 'unsigned long' else 'ULL'
        arguments = text + ',' + str(_length(parser, parts, token.coord)) + size
    else:
        arguments = literal
    tokens = [CppToken('ID', 'operator', token.coord), CppToken('USER_LITERAL', '""' + suffix, token.coord)]
    tokens += [CppToken(item.kind, item.value, token.coord) for item in parser._tokenize('(' + arguments + ')', '')]
    enclosing, parser.cursor = parser.cursor, TokenCursor(tuple(tokens))
    try:
        return parser._unary()
    finally:
        parser.cursor = enclosing


def _undeclared(name, symbol, token):
    if symbol is not None:
        raise CppDiagnostic('cpp.unsupported.user-defined-literals',
                            'a literal operator template is not implemented', token.coord)
    raise CppDiagnostic('cpp.undeclared', "undeclared name '" + name + "'", token.coord)


def _length(parser, parts, coord):
    from pcc.frontends.cpp.string_literals import decode, wide_length
    if any(part.startswith('L') for part in parts):
        return wide_length(parser, parts, coord)
    return sum(len(decode(part, coord)) for part in parts)
