"""Ordinary (narrow) and wide string literals as C++ expressions.

N4659 [lex.string]/8,9,13,14, [lex.ccon]/7-8, [conv.array]. An ordinary string
literal is an lvalue of type `const char[N]`; adjacent literals concatenate
after their escape sequences are decoded (phase 6), so "\\x1" "2" stays two
characters. The execution character set is UTF-8: a source character outside
the basic set and a universal-character-name are encoded as UTF-8 bytes.
Numeric escapes must fit in an unsigned char. The decoded bytes are re-spelled
with three-digit octal escapes, so the shared C owner stores exactly these
bytes (it would otherwise truncate non-ASCII characters) and no escape can
merge with a following digit. A wide literal is an array of const wchar_t with
one element per code point, or a surrogate pair where wchar_t has 16 bits. In
C++17 the prefix u8 changes nothing. The literals with the prefixes u and U,
u8 in C++20, raw literals and conditionally-supported escapes remain explicit
gaps.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import not_constant
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ArrayType, qualify_const

_SIMPLE = {'n': 10, 't': 9, 'r': 13, 'a': 7, 'b': 8, 'f': 12, 'v': 11,
           '\\': 92, "'": 39, '"': 34, '?': 63}
_HEX = '0123456789abcdefABCDEF'


def unsupported(coord, message):
    raise CppDiagnostic('cpp.unsupported.string-literals', message, coord)


def invalid(coord, message):
    raise CppDiagnostic('cpp.invalid-string-literal', message, coord)


def encoding_prefix(parser, tokens, before, spelling, adjacent, coord):
    """The spelling of a literal with its prefix: the lexer of C leaves out u and U, and takes others for a name."""
    if not adjacent and before in ('u', 'U') and spelling[0] == '"':
        return before + spelling
    if not adjacent or not tokens or tokens[-1].value not in ('u8', 'R', 'LR', 'uR', 'UR', 'u8R'):
        return spelling
    prefix = tokens.pop().value
    if prefix != 'u8':
        return prefix + spelling
    if parser.cpp20:
        raise CppDiagnostic('cpp.unsupported.char8-t', 'char8_t literals are not implemented', coord)
    return spelling


def decode(spelling: str, coord):
    """The bytes of one ordinary string literal token (without the NUL)."""
    if not (len(spelling) >= 2 and spelling[0] == '"' and spelling[-1] == '"'):
        unsupported(coord, 'prefixed and raw string literals require encoding semantics')
    body, out, index = spelling[1:-1], bytearray(), 0
    while index < len(body):
        char = body[index]
        if char != '\\':
            out += char.encode('utf-8')
            index += 1
            continue
        index += 1
        if index >= len(body):
            invalid(coord, 'a string literal cannot end with a backslash')
        escape = body[index]
        if escape in _SIMPLE:
            out.append(_SIMPLE[escape])
            index += 1
        elif escape in '01234567':
            end = index
            while end < len(body) and end < index + 3 and body[end] in '01234567':
                end += 1
            value = int(body[index:end], 8)
            if value > 0xFF:
                invalid(coord, 'an octal escape does not fit in a narrow character')
            out.append(value)
            index = end
        elif escape == 'x':
            end = index + 1
            while end < len(body) and body[end] in _HEX:
                end += 1
            if end == index + 1:
                invalid(coord, 'a hexadecimal escape requires at least one digit')
            value = int(body[index + 1:end], 16)
            if value > 0xFF:
                invalid(coord, 'a hexadecimal escape does not fit in a narrow character')
            out.append(value)
            index = end
        elif escape in 'uU':
            width = 4 if escape == 'u' else 8
            digits = body[index + 1:index + 1 + width]
            if len(digits) != width or any(digit not in _HEX for digit in digits):
                invalid(coord, 'a universal-character-name requires ' + str(width) + ' hexadecimal digits')
            point = int(digits, 16)
            if point > 0x10FFFF or 0xD800 <= point <= 0xDFFF:
                invalid(coord, 'a universal-character-name must designate a valid code point')
            out += chr(point).encode('utf-8')
            index += 1 + width
        else:
            unsupported(coord, 'conditionally-supported escape sequences are not implemented')
    return bytes(out)


def _wide_units(spelling, coord, wide_unit):
    """The code units of one narrow or wide literal token in a wide string."""
    if not spelling.startswith('L"'):
        spelling = 'L' + spelling
    body, units, index = spelling[2:-1], [], 0
    while index < len(body):
        end = index + 1
        if body[index] == '\\' and body[end:end + 1] and body[end] in '01234567x':
            digits = _HEX if body[end] == 'x' else '01234567'
            start = end + (body[end] == 'x')
            end = start
            while end < len(body) and body[end] in digits and (digits is _HEX or end < start + 3):
                end += 1
            if end == start:
                invalid(coord, 'a hexadecimal escape requires at least one digit')
            value = int(body[start:end], 16 if digits is _HEX else 8)
            if value >= 1 << wide_unit:
                invalid(coord, 'a numeric escape does not fit in a wide character')
            units.append(value)
            index = end
            continue
        if body[index] == '\\':
            end += 1 + {'u': 4, 'U': 8}.get(body[end:end + 1], 0)
        point = ord(decode('"' + body[index:end] + '"', coord).decode('utf-8'))
        units += [point] if point < 0x10000 or wide_unit > 16 else [0xD7C0 + (point >> 10), 0xDC00 + (point & 0x3FF)]
        index = end
    return units


def wide_length(parser, spellings, coord):
    return sum(len(_wide_units(spelling, coord, parser.types.width('wchar_t'))) for spelling in spellings)


def wide_expression(parser, spellings, coord):
    """The wide string literal of these adjacent tokens ([lex.string]/12)."""
    if parser.template_function is not None:
        unsupported(coord, 'wide string literals in template definitions are not implemented')
    units = [unit for spelling in spellings for unit in _wide_units(spelling, coord, parser.types.width('wchar_t'))]
    if any(unit > 0x10FFFF for unit in units):
        unsupported(coord, 'a wide string literal with values beyond the code points is not implemented')
    text = ''.join(chr(unit) if 32 <= unit and unit not in (34, 92) and not 0xD800 <= unit <= 0xDFFF and unit != 127
                   else '\\%03o' % unit if unit < 512 else '\\x%x' % unit for unit in units)
    from pcc.frontends.cpp.parser import Expression
    dtype = ArrayType(qualify_const('wchar_t'), len(units) + 1)
    return Expression(c_ast.Constant('wstring', 'L"' + text + '"', coord), dtype, True,
                      constant_fact=not_constant(dtype, 'string literal object', coord))


def spelling_for(data):
    """An ASCII C spelling that stores exactly `data`."""
    return '"' + ''.join(chr(byte) if 32 <= byte < 127 and byte not in (34, 92) else '\\%03o' % byte
                         for byte in data) + '"'


def literal_expression(spelling, length, coord):
    from pcc.frontends.cpp.parser import Expression
    dtype = ArrayType(qualify_const('char'), length)
    return Expression(c_ast.Constant('string', spelling, coord), dtype, True,
                      constant_fact=not_constant(dtype, 'string literal object', coord))


def string_expression(parser, token):
    """One or more adjacent string literal tokens."""
    tokens = [token]
    while parser._peek().kind in ('STRING_LITERAL', 'WSTRING_LITERAL'):
        tokens.append(parser.cursor.take())
    from pcc.frontends.cpp import user_literals
    if user_literals.text_ahead(parser):
        return user_literals.expression(parser, parser.cursor.take(), [token.value for token in tokens])
    if any(token.kind == 'WSTRING_LITERAL' for token in tokens):
        return wide_expression(parser, [token.value for token in tokens], token.coord)
    data = b''.join([decode(token.value, token.coord) for token in tokens])
    spelling, length = spelling_for(data), len(data) + 1
    if parser.template_function is not None:
        from pcc.frontends.cpp.parser import Expression
        from pcc.frontends.cpp.templates import Pattern
        dtype = ArrayType(qualify_const('char'), length)
        return Expression(Pattern('string-literal', token.coord, (spelling, length)), dtype, True,
                          constant_fact=not_constant(dtype, 'string literal object', token.coord))
    return literal_expression(spelling, length, token.coord)
