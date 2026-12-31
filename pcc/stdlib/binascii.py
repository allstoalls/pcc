"""CPython 3.15's ``binascii``: binary data and its ASCII encodings.

A port of Modules/binascii.c, with its results, error messages and limits.
"""

import sys as _sys

from _pcc_warn import warn as _warn
from pcc.extern import c_int64 as _c_int64, c_obj as _c_obj, extern as _extern

# CPython has these functions in C.
__pcc_builtin_functions__ = True

__all__ = [
    "ASCII85_ALPHABET", "BASE32HEX_ALPHABET", "BASE32_ALPHABET", "BASE64_ALPHABET", "BASE85_ALPHABET",
    "BINHEX_ALPHABET", "CRYPT_ALPHABET", "Error", "Incomplete", "URLSAFE_BASE64_ALPHABET", "UU_ALPHABET",
    "Z85_ALPHABET", "a2b_ascii85", "a2b_base32", "a2b_base64", "a2b_base85", "a2b_hex", "a2b_qp", "a2b_uu",
    "b2a_ascii85", "b2a_base32", "b2a_base64", "b2a_base85", "b2a_hex", "b2a_qp", "b2a_uu", "crc32",
    "crc_hqx", "hexlify", "unhexlify",
]


class Error(ValueError):
    pass


class Incomplete(Exception):
    pass


_UPPER = b"ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_LOWER = b"abcdefghijklmnopqrstuvwxyz"
_DIGITS = b"0123456789"

BASE64_ALPHABET = _UPPER + _LOWER + _DIGITS + b"+/"
URLSAFE_BASE64_ALPHABET = _UPPER + _LOWER + _DIGITS + b"-_"
CRYPT_ALPHABET = b"./" + _DIGITS + _UPPER + _LOWER
UU_ALPHABET = bytes(range(32, 96))
BINHEX_ALPHABET = b"!\"#$%&'()*+,-012345689@ABCDEFGHIJKLMNPQRSTUVXYZ[`abcdefhijklmpqr"
BASE32_ALPHABET = _UPPER + b"234567"
BASE32HEX_ALPHABET = _DIGITS + _UPPER[:22]
ASCII85_ALPHABET = bytes(range(33, 118))
BASE85_ALPHABET = _DIGITS + _UPPER + _LOWER + b"!#$%&()*+-;<=>?@^_`{|}~"
Z85_ALPHABET = _DIGITS + _LOWER + _UPPER + b".-:+=^!/*?&<>()[]{}@%$#"

_PAD = 61  # "="
_NOTHING = object()
_DECODE_TABLES = {}
_POWERS_OF_85 = (1, 85, 7225, 614125, 52200625)

_crc32 = _extern("py_crc32", (_c_obj, _c_int64), _c_int64)
_base64_encode = _extern("py_base64_encode", (_c_obj, _c_obj, _c_int64, _c_int64, _c_int64), _c_obj)
_base64_decode = _extern("py_base64_decode", (_c_obj, _c_obj, _c_int64), _c_obj)

# What py_base64_decode takes as rules, and marks a character in the table.
_PADDED = 1
_STRICT = 2
_PAD_IGNORED = 4
_CANONICAL = 8
_IGNORED = 254
_ONE_DIGIT = 7
# Its other reasons for a failure.
_BASE64_ERRORS = {
    1: "Leading padding not allowed",
    2: "Excess padding not allowed",
    3: "Padding not allowed",
    4: "Only base64 data is allowed",
    5: "Excess data after padding",
    6: "Discontinuous padding not allowed",
    8: "Incorrect padding",
    9: "Non-zero padding bits",
}


def _type_name(value):
    kind = type(value)
    if kind.__module__ in ("builtins", "__main__"):
        return kind.__qualname__
    return kind.__name__


def _octets(data):
    """The bytes of a bytes-like object."""
    if type(data) is bytes:
        return data
    if isinstance(data, str):
        raise TypeError("a bytes-like object is required, not 'str'")
    try:
        view = memoryview(data)
    except TypeError as error:
        raise TypeError(str(error).removeprefix("memoryview: ")) from None
    if not view.c_contiguous:
        raise BufferError("memoryview: underlying buffer is not C-contiguous")
    return view.tobytes()


def _ascii(data):
    """The bytes of a bytes-like object or an ASCII str."""
    if type(data) is bytes:
        return data
    if isinstance(data, str):
        if not data.isascii():
            raise ValueError("string argument should contain only ASCII characters")
        return data.encode("ascii")
    try:
        view = memoryview(data)
    except TypeError:
        view = None
    if view is None or not view.c_contiguous:
        raise TypeError("argument should be bytes, buffer or ASCII string, not '" + _type_name(data)[:100] + "'")
    return view.tobytes()


def _reverse_table(alphabet, size, pad, function):
    if type(alphabet) is not bytes:
        raise TypeError(function + "() argument 'alphabet' must be bytes, not " + _type_name(alphabet))
    if len(alphabet) != size:
        raise ValueError("alphabet must have length " + str(size))
    table = _DECODE_TABLES.get(alphabet)
    if table is None:
        digits = bytearray(b"\xff" * 256)
        for position in range(size):
            digits[alphabet[position]] = position
        if pad:
            digits[_PAD] = size
        table = bytes(digits)
        _DECODE_TABLES[alphabet] = table
    return table


def _checksum_start(value):
    """The low 32 bits of an integer, for a C unsigned int."""
    number = _integer(value)
    if number > 0xFFFFFFFF or number < -0x80000000:
        _warn(DeprecationWarning, "integer value out of range")
    return number & 0xFFFFFFFF


def _encode_table(alphabet, size):
    alphabet = _octets(alphabet)
    if len(alphabet) != size:
        raise ValueError("alphabet must have length " + str(size))
    return alphabet


def _integer(value):
    if not hasattr(type(value), "__index__"):
        raise TypeError("'" + _type_name(value) + "' object cannot be interpreted as an integer")
    return value.__index__()


def _width(wrapcol):
    wrapcol = _integer(wrapcol)
    if wrapcol < 0:
        raise ValueError("Cannot convert negative int")
    if wrapcol > 2 * _sys.maxsize + 1:
        raise OverflowError("Python int too large for C size_t")
    return wrapcol


def _wrap(data, width):
    if len(data) <= width:
        return data
    return bytearray(b"\n").join([data[start:start + width] for start in range(0, len(data), width)])


def a2b_uu(data, /):
    """Decode a line of uuencoded data."""
    data = _ascii(data)
    if not data:
        raise Error("Missing length byte")
    left: int = (data[0] - 32) & 63
    size: int = len(data)
    at: int = 1
    out = bytearray()
    bits: int = 0
    held: int = 0
    while left > 0:
        ch: int = data[at] if at < size else 0
        if ch == 10 or ch == 13 or at >= size:
            # Spaces at the end of the line may have been removed.
            ch = 0
        else:
            if ch < 32 or ch > 96:
                raise Error("Illegal char")
            ch = (ch - 32) & 63
        held = (held << 6) | ch
        bits += 6
        if bits >= 8:
            bits -= 8
            out.append((held >> bits) & 255)
            held &= (1 << bits) - 1
            left -= 1
        at += 1
    while at < size:
        ch = data[at]
        if ch != 32 and ch != 96 and ch != 10 and ch != 13:
            raise Error("Trailing garbage")
        at += 1
    return bytes(out)


def b2a_uu(data, /, *, backtick=False):
    """Uuencode line of data."""
    data = _octets(data)
    size: int = len(data)
    if size > 45:
        raise Error("At most 45 bytes at once")
    zero: int = 96 if backtick else 32
    out = bytearray()
    out.append(size + 32 if size else zero)
    at: int = 0
    while at < size:
        held: int = data[at] << 16
        if at + 1 < size:
            held |= data[at + 1] << 8
        if at + 2 < size:
            held |= data[at + 2]
        for shift in (18, 12, 6, 0):
            digit: int = (held >> shift) & 63
            out.append(digit + 32 if digit else zero)
        at += 3
    out.append(10)
    return bytes(out)


def a2b_base64(data, /, *, strict_mode=_NOTHING, padded=True, alphabet=BASE64_ALPHABET,
               ignorechars=_NOTHING, canonical=False):
    """Decode a line of base64 data.

      strict_mode
        When set to true, bytes that are not part of the base64 standard are
        not allowed.  The same applies to excess data after padding (= / ==).
        Set to True by default if ignorechars is specified, False otherwise.
      padded
        When set to false, padding in input is not required.
      ignorechars
        A byte string containing characters to ignore from the input when
        strict_mode is true.
      canonical
        When set to true, reject non-zero padding bits per RFC 4648 section 3.5.
    """
    data = _ascii(data)
    strict = ignorechars is not _NOTHING if strict_mode is _NOTHING else bool(strict_mode)
    ignored = _octets(ignorechars) if ignorechars is not _NOTHING and strict else b""
    table = _reverse_table(alphabet, 64, True, "a2b_base64")
    rules: int = 0
    if padded:
        rules |= _PADDED
    if strict:
        rules |= _STRICT
    if not strict or _PAD in ignored:
        rules |= _PAD_IGNORED
    if canonical:
        rules |= _CANONICAL
    if ignored:
        marked = bytearray(table)
        for ch in ignored:
            if marked[ch] == 255:
                marked[ch] = _IGNORED
        table = bytes(marked)
    result = _base64_decode(data, table, rules)
    if type(result) is bytes:
        return result
    reason: int = result & 15
    if reason == _ONE_DIGIT:
        raise Error("Invalid base64-encoded string: number of data characters (" + str((result >> 4) // 3 * 4 + 1)
                    + ") cannot be 1 more than a multiple of 4")
    raise Error(_BASE64_ERRORS[reason])


def b2a_base64(data, /, *, padded=True, wrapcol=0, newline=True, alphabet=BASE64_ALPHABET):
    """Base64-code line of data.

      padded
        When set to false, omit padding in the output.
    """
    data = _octets(data)
    wrapcol = _width(wrapcol)
    digits = _encode_table(alphabet, 64)
    if wrapcol:
        wrapcol = 4 if wrapcol < 4 else min(wrapcol, _sys.maxsize) // 4 * 4
    return _base64_encode(data, digits, wrapcol, 1 if padded else 0, 1 if newline else 0)


def _group_of_85(out, held, size, canonical):
    """Append the ``size`` high bytes of ``held``; fewer than four end the data."""
    for shift in (24, 16, 8, 0)[:size]:
        out.append((held >> shift) & 255)
    if canonical and size < 4:
        # The encoder pads the bytes with zeros and keeps size + 1 digits.
        missing = 4 - size
        shift = missing * 8
        if (held >> shift << shift) // _POWERS_OF_85[missing] != held // _POWERS_OF_85[missing]:
            raise Error("Non-zero padding bits")


def a2b_ascii85(data, /, *, foldspaces=False, adobe=False, ignorechars=b"", canonical=False):
    """Decode Ascii85 data.

      foldspaces
        Allow 'y' as a short form encoding four spaces.
      adobe
        Expect data to be terminated with '~>' as in Adobe Ascii85, and
        optionally accept leading '<~'.
      ignorechars
        A byte string containing characters to ignore from the input.
      canonical
        When set to true, reject non-canonical encodings.
    """
    data = _ascii(data)
    ignored = _octets(ignorechars)
    if adobe:
        if not data.endswith(b"~>"):
            raise Error("Ascii85 encoded byte sequences must end with b'~>'")
        data = data[:-2]
        if data.startswith(b"<~"):
            data = data[2:]
    out = bytearray()
    held: int = 0
    position: int = 0
    for ch in data:
        digit: int = ch - 33
        if 0 <= digit < 85:
            held = held * 85 + digit
            position += 1
            if position < 5:
                continue
            if held > 4294967295:
                raise Error("Ascii85 overflow")
            if canonical and held == 0:
                raise Error("Non-canonical encoding, use 'z' for all-zero groups")
            _group_of_85(out, held, 4, canonical)
            held = 0
            position = 0
        elif ch == 122 or (ch == 121 and foldspaces):
            if position:
                raise Error("'" + chr(ch) + "' inside Ascii85 5-tuple")
            out += b"\0\0\0\0" if ch == 122 else b"    "
        elif ch not in ignored:
            raise Error("Non-Ascii85 digit found: " + chr(ch))
    if position:
        size = position - 1
        while position < 5:
            held = held * 85 + 84
            position += 1
        if held > 4294967295:
            raise Error("Ascii85 overflow")
        if size == 0:
            raise Error("Incomplete Ascii85 group")
        _group_of_85(out, held, size, canonical)
    return bytes(out)


def _digits_of_85(out, digits, held, size):
    group = bytearray(5)
    for index in (4, 3, 2, 1, 0):
        group[index] = digits[held % 85]
        held //= 85
    out += group[:size]


def b2a_ascii85(data, /, *, foldspaces=False, wrapcol=0, pad=False, adobe=False):
    """Ascii85-encode data.

      foldspaces
        Emit 'y' as a short form encoding four spaces.
      wrapcol
        Split result into lines of provided width.
      pad
        Retain zero-padding bytes at end of output.
      adobe
        Wrap result in '<~' and '~>' as in Adobe Ascii85.
    """
    data = _octets(data)
    wrapcol = _width(wrapcol)
    if adobe and wrapcol == 1:
        wrapcol = 2
    out = bytearray(b"<~" if adobe else b"")
    size: int = len(data)
    at: int = 0
    while at < size:
        count: int = 4 if size - at > 4 else size - at
        held: int = 0
        for index in range(4):
            held = held << 8 | (data[at + index] if index < count else 0)
        if held == 0 and (count == 4 or pad):
            out.append(122)
        elif foldspaces and count == 4 and held == 0x20202020:
            out.append(121)
        else:
            _digits_of_85(out, ASCII85_ALPHABET, held, 5 if pad else count + 1)
        at += 4
    if adobe:
        out += b"~>"
    if wrapcol and out:
        out = bytearray(_wrap(out, wrapcol))
        if adobe and out[-2] == 10:
            out[-3:] = b"\n~>"
    return bytes(out)


def a2b_base85(data, /, *, alphabet=BASE85_ALPHABET, ignorechars=b"", canonical=False):
    """Decode a line of Base85 data.

      ignorechars
        A byte string containing characters to ignore from the input.
      canonical
        When set to true, reject non-canonical encodings.
    """
    data = _ascii(data)
    ignored = _octets(ignorechars)
    table = _reverse_table(alphabet, 85, False, "a2b_base85")
    out = bytearray()
    held: int = 0
    position: int = 0
    at: int = 0
    for ch in data:
        digit: int = table[ch]
        if digit < 85:
            held = held * 85 + digit
            position += 1
            if position == 5:
                if held > 4294967295:
                    raise Error("Base85 overflow in hunk starting at byte " + str(at // 5 * 5))
                _group_of_85(out, held, 4, canonical)
                held = 0
                position = 0
        elif ch not in ignored:
            raise Error("bad Base85 character at position " + str(at))
        at += 1
    if position:
        size = position - 1
        while position < 5:
            held = held * 85 + 84
            position += 1
            at += 1
        if held > 4294967295:
            raise Error("Base85 overflow in hunk starting at byte " + str((at - 1) // 5 * 5))
        if size == 0:
            raise Error("Incomplete Base85 group")
        _group_of_85(out, held, size, canonical)
    return bytes(out)


def b2a_base85(data, /, *, pad=False, wrapcol=0, alphabet=BASE85_ALPHABET):
    """Base85-code line of data.

      pad
        Retain zero-padding bytes at end of output.
    """
    data = _octets(data)
    wrapcol = _width(wrapcol)
    digits = _encode_table(alphabet, 85)
    out = bytearray()
    size: int = len(data)
    at: int = 0
    while at < size:
        count: int = 4 if size - at > 4 else size - at
        held: int = 0
        for index in range(4):
            held = held << 8 | (data[at + index] if index < count else 0)
        _digits_of_85(out, digits, held, 5 if pad else count + 1)
        at += 4
    if wrapcol and out:
        out = _wrap(out, 5 if wrapcol < 5 else wrapcol // 5 * 5)
    return bytes(out)


def a2b_base32(data, /, *, padded=True, alphabet=BASE32_ALPHABET, ignorechars=b"", canonical=False):
    """Decode a line of base32 data.

      padded
        When set to false, padding in input is not required.
      ignorechars
        A byte string containing characters to ignore from the input.
      canonical
        When set to true, reject non-zero padding bits per RFC 4648 section 3.5.
    """
    data = _ascii(data)
    ignored = _octets(ignorechars)
    table = _reverse_table(alphabet, 32, True, "a2b_base32")
    pad_ignored = _PAD in ignored
    out = bytearray()
    position: int = 0
    held: int = 0
    bits: int = 0
    pads: int = 0
    for ch in data:
        if ch == _PAD and padded:
            pads += 1
            if position in (2, 4, 5, 7) and position + pads <= 8:
                continue
            if pad_ignored:
                continue
            if position in (1, 3, 6):
                break
            raise Error("Leading padding not allowed" if position == 0 and not out
                        else "Excess padding not allowed")
        digit: int = table[ch]
        if digit >= 32:
            if ch not in ignored:
                raise Error("Padding not allowed" if ch == _PAD else "Only base32 data is allowed")
            continue
        if pads and not pad_ignored:
            raise Error("Excess data after padding" if position + pads == 8
                        else "Discontinuous padding not allowed")
        held = (held << 5) | digit
        bits += 5
        if bits >= 8:
            bits -= 8
            out.append(held >> bits)
            held &= (1 << bits) - 1
        position = (position + 1) & 7
        if position == 0:
            pads = 0
    if position in (1, 3, 6):
        raise Error("Invalid base32-encoded string: number of data characters ("
                    + str(len(out) // 5 * 8 + position)
                    + ") cannot be 1, 3, or 6 more than a multiple of 8")
    if padded and position and position + pads < 8:
        raise Error("Incorrect padding")
    if canonical and held:
        raise Error("Non-zero padding bits")
    return bytes(out)


def b2a_base32(data, /, *, padded=True, wrapcol=0, alphabet=BASE32_ALPHABET):
    """Base32-code line of data.

      padded
        When set to false, omit padding in the output.
    """
    data = _octets(data)
    wrapcol = _width(wrapcol)
    digits = _encode_table(alphabet, 32)
    out = bytearray()
    held: int = 0
    bits: int = 0
    for value in data:
        held = (held << 8) | value
        bits += 8
        while bits >= 5:
            bits -= 5
            out.append(digits[(held >> bits) & 31])
        held &= (1 << bits) - 1
    if bits:
        out.append(digits[(held << (5 - bits)) & 31])
    if padded and len(out) % 8:
        out += b"=" * (8 - len(out) % 8)
    if wrapcol and out:
        out = _wrap(out, 8 if wrapcol < 8 else wrapcol // 8 * 8)
    return bytes(out)


def crc_hqx(data, crc, /):
    """Compute CRC-CCITT incrementally."""
    data = _octets(data)
    value: int = _checksum_start(crc) & 0xFFFF
    for item in data:
        value ^= item << 8
        for _ in range(8):
            value = (value << 1) ^ 0x1021 if value & 0x8000 else value << 1
        value &= 0xFFFF
    return value


def crc32(data, crc=0, /):
    """Compute CRC-32 incrementally."""
    data = _octets(data)
    return _crc32(data, _checksum_start(crc))


def b2a_hex(data, sep=_NOTHING, bytes_per_sep=1):
    """Hexadecimal representation of binary data.

      sep
        An optional single character or byte to separate hex bytes.
      bytes_per_sep
        How many bytes between separators.  Positive values count from the
        right, negative values count from the left.

    The return value is a bytes object.  This function is also
    available as "hexlify()".

    Example:
    >>> binascii.b2a_hex(b'\\xb9\\x01\\xef')
    b'b901ef'
    >>> binascii.hexlify(b'\\xb9\\x01\\xef', ':')
    b'b9:01:ef'
    >>> binascii.b2a_hex(b'\\xb9\\x01\\xef', b'_', 2)
    b'b9_01ef'
    """
    data = _octets(data)
    if sep is _NOTHING:
        return data.hex().encode("ascii")
    return data.hex(sep, bytes_per_sep).encode("ascii")


def hexlify(data, sep=_NOTHING, bytes_per_sep=1):
    """Hexadecimal representation of binary data.

      sep
        An optional single character or byte to separate hex bytes.
      bytes_per_sep
        How many bytes between separators.  Positive values count from the
        right, negative values count from the left.

    The return value is a bytes object.  This function is also
    available as "b2a_hex()".
    """
    return b2a_hex(data, sep, bytes_per_sep)


def _hex_digit(ch: int) -> int:
    if 48 <= ch <= 57:
        return ch - 48
    if 97 <= ch <= 102:
        return ch - 87
    if 65 <= ch <= 70:
        return ch - 55
    return 16


def a2b_hex(hexstr, /, *, ignorechars=b""):
    """Binary data of hexadecimal representation.

      ignorechars
        A byte string containing characters to ignore from the input.

    hexstr must contain an even number of hex digits (upper or lower case).
    This function is also available as "unhexlify()".
    """
    hexstr = _ascii(hexstr)
    ignored = _octets(ignorechars)
    out = bytearray()
    held: int = -1
    for ch in hexstr:
        digit: int = _hex_digit(ch)
        if digit > 15:
            if ch not in ignored:
                raise Error("Non-hexadecimal digit found")
        elif held < 0:
            held = digit
        else:
            out.append(held << 4 | digit)
            held = -1
    if held >= 0:
        raise Error("Odd number of hexadecimal digits")
    return bytes(out)


def unhexlify(hexstr, /, *, ignorechars=b""):
    """Binary data of hexadecimal representation.

      ignorechars
        A byte string containing characters to ignore from the input.

    hexstr must contain an even number of hex digits (upper or lower case).
    """
    return a2b_hex(hexstr, ignorechars=ignorechars)


def a2b_qp(data, header=False):
    """Decode a string of qp-encoded data."""
    data = _ascii(data)
    size: int = len(data)
    out = bytearray()
    at: int = 0
    while at < size:
        ch: int = data[at]
        at += 1
        if ch == 95 and header:
            out.append(32)
        elif ch != 61:
            out.append(ch)
        elif at >= size:
            break
        elif data[at] == 10 or data[at] == 13:
            # A soft line break: the rest of the line goes with it.
            while at < size and data[at] != 10:
                at += 1
            at += 1
        elif data[at] == 61:
            out.append(61)
            at += 1
        elif at + 1 < size and _hex_digit(data[at]) < 16 and _hex_digit(data[at + 1]) < 16:
            out.append(_hex_digit(data[at]) << 4 | _hex_digit(data[at + 1]))
            at += 2
        else:
            out.append(61)
    return bytes(out)


_HEX = b"0123456789ABCDEF"


def b2a_qp(data, quotetabs=False, istext=True, header=False):
    """Encode a string using quoted-printable encoding.

    On encoding, when istext is set, newlines are not encoded, and white
    space at end of lines is.  When istext is not set, \\r and \\n (CR/LF)
    are both encoded.  When quotetabs is set, space and tabs are encoded.
    """
    data = _octets(data)
    size: int = len(data)
    # The first line end decides that of the whole output.
    first = data.find(b"\n")
    newline = b"\r\n" if first > 0 and data[first - 1] == 13 else b"\n"
    out = bytearray()
    column: int = 0
    at: int = 0
    while at < size:
        ch: int = data[at]
        following: int = data[at + 1] if at + 1 < size else -1
        blank = ch == 32 or ch == 9
        line_end = ch == 10 or ch == 13
        if (ch > 126 or ch == 61 or (header and ch == 95)
                or (ch == 46 and column == 0 and following in (-1, 10, 13, 0))
                or (line_end and not istext) or (blank and following == -1)
                or (ch < 33 and not line_end and (quotetabs or not blank))):
            if column + 3 >= 76:
                out += b"=" + newline
                column = 0
            out.append(61)
            out.append(_HEX[ch >> 4])
            out.append(_HEX[ch & 15])
            at += 1
            column += 3
        elif istext and (ch == 10 or (ch == 13 and following == 10)):
            column = 0
            # White space may not end a line.
            if out and (out[-1] == 32 or out[-1] == 9):
                last: int = out[-1]
                out[-1] = 61
                out.append(_HEX[last >> 4])
                out.append(_HEX[last & 15])
            out += newline
            at += 2 if ch == 13 else 1
        else:
            if following != -1 and following != 10 and column + 1 >= 76:
                out += b"=" + newline
                column = 0
            column += 1
            out.append(95 if header and ch == 32 else ch)
            at += 1
    return bytes(out)
