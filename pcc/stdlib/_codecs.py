"""CPython's ``_codecs``: the codec registry, the error handlers and the
codecs CPython writes in C. A port of Python/codecs.c and of the codecs in
Objects/unicodeobject.c.

UTF-8, ASCII, Latin-1 and UTF-16 text goes through the runtime's own
conversions while it holds nothing to handle; the code here takes over at
the first character or byte that needs an error handler.
"""

from pcc.extern import c_obj, extern

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_linked_module = extern("pcc_linked_module", (c_obj,), c_obj)

_search_functions = []
_search_cache = {}
_error_handlers = {}

_SURROGATES = range(0xD800, 0xE000)
_LITTLE = True  # every target of pcc


# --- Registry ----------------------------------------------------------------

def register(search_function, /):
    """Register a codec search function.

Search functions are expected to take one argument, the encoding
name in all lower case letters, and either return None, or a tuple
of functions (encoder, decoder, stream_reader, stream_writer) (or
a CodecInfo object)."""
    if not callable(search_function):
        raise TypeError("argument must be callable")
    _search_functions.append(search_function)


def unregister(search_function, /):
    """Unregister a codec search function and clear the registry's cache.

If the search function is not registered, do nothing."""
    for index in range(len(_search_functions)):
        if _search_functions[index] is search_function:
            del _search_functions[index]
            _search_cache.clear()
            return


def _forget_codec(encoding, /):
    """Purge the named codec from the internal codec lookup cache"""
    _search_cache.pop(_lowered(encoding), None)


def _lowered(name):
    return "".join([chr(ord(ch) + 32) if "A" <= ch <= "Z" else "-" if ch == " " else ch for ch in name])


def _name_argument(function, position, value, name="encoding"):
    if not isinstance(value, str):
        where = "argument" if position == 0 else "argument '" + name + "'"
        raise TypeError(function + "() " + where + " must be str, not " + type(value).__name__)
    if "\0" in value:
        raise ValueError("embedded null character")
    return value


def lookup(encoding, /):
    """Looks up a codec tuple in the Python codec registry and returns a CodecInfo object."""
    _name_argument("lookup", 0, encoding)
    return _lookup(encoding, "")


def _lookup(encoding, suggestion):
    name = _lowered(encoding)
    found = _search_cache.get(name)
    if found is not None:
        return found
    # CPython's first search function imports encodings.<name>; a program has
    # its linked codecs.
    from _codec_fallback import missing_codec, search
    found = search(_normalize_encoding(name))
    if found is not None:
        _search_cache[name] = found
        return found
    for function in list(_search_functions):
        found = function(name)
        if found is None:
            continue
        if not isinstance(found, tuple) or len(found) != 4:
            raise TypeError("codec search functions must return 4-tuples")
        _search_cache[name] = found
        return found
    raise missing_codec(encoding, _normalize_encoding(name), suggestion)


def _warn(message, category, level):
    warnings = _linked_module("warnings")
    if warnings is not None:
        warnings.warn(message, category, stacklevel=level + 1)


def _character_names():
    unicodedata = _linked_module("unicodedata")
    if unicodedata is None:
        raise NotImplementedError("character names need the module unicodedata, which this program does not import")
    return unicodedata


def _converted(which, function, obj, encoding, errors):
    try:
        result = function(obj) if errors is None else function(obj, errors)
    except Exception as error:
        error.add_note(which + " with '" + encoding + "' codec failed")
        raise
    if not isinstance(result, tuple) or len(result) != 2:
        raise TypeError(which[:-3] + "er must return a tuple (object, integer)")
    return result[0]


def encode(obj, encoding="utf-8", errors=None):
    """Encodes obj using the codec registered for encoding.

The default encoding is 'utf-8'.  errors may be given to set a
different error handling scheme.  Default is 'strict' meaning that
encoding errors raise a ValueError.  Other possible values are 'ignore',
'replace' and 'backslashreplace' as well as any other name registered
with codecs.register_error that can handle ValueErrors."""
    _name_argument("encode", 2, encoding)
    if errors is not None:
        _name_argument("encode", 3, errors, "errors")
    return _converted("encoding", lookup(encoding)[0], obj, encoding, errors)


def decode(obj, encoding="utf-8", errors=None):
    """Decodes obj using the codec registered for encoding.

Default encoding is 'utf-8'.  errors may be given to set a
different error handling scheme.  Default is 'strict' meaning that
encoding errors raise a ValueError.  Other possible values are 'ignore',
'replace' and 'backslashreplace' as well as any other name registered
with codecs.register_error that can handle ValueErrors."""
    _name_argument("decode", 2, encoding)
    if errors is not None:
        _name_argument("decode", 3, errors, "errors")
    return _converted("decoding", lookup(encoding)[1], obj, encoding, errors)


def _text_codec(encoding, suggestion):
    found = _lookup(encoding, suggestion)
    if not getattr(found, "_is_text_encoding", True):
        raise LookupError(f"'{encoding}' is not a text encoding; use {suggestion} to handle arbitrary codecs")
    return found


def _encode_text(text, encoding, errors):
    """str.encode for a codec or an error handler the runtime does not have."""
    name = "utf_8" if encoding is None else _normalize_encoding(encoding).lower()
    if errors is None:
        errors = "strict"
    direct = _DIRECT_CODECS.get(name)
    if direct is not None:
        return direct[0](text, errors)[0]
    codec = _text_codec(encoding, "codecs.encode()")
    result = _converted("encoding", codec[0], text, encoding, errors)
    if isinstance(result, bytearray):
        _warn(f"encoder {encoding} returned bytearray instead of bytes; "
              "use codecs.encode() to encode to arbitrary types", RuntimeWarning, 2)
        return bytes(result)
    if not isinstance(result, bytes):
        raise TypeError(f"'{encoding}' encoder returned '{type(result).__name__}' instead of 'bytes'; "
                        "use codecs.encode() to encode to arbitrary types")
    return result


def _decode_text(data, encoding, errors):
    """bytes.decode for a codec or an error handler the runtime does not have."""
    name = "utf_8" if encoding is None else _normalize_encoding(encoding).lower()
    if errors is None:
        errors = "strict"
    if not len(data):
        return ""
    direct = _DIRECT_CODECS.get(name)
    if direct is not None:
        return direct[1](data, errors, True)[0]
    codec = _text_codec(encoding, "codecs.decode()")
    result = _converted("decoding", codec[1], data, encoding, errors)
    if not isinstance(result, str):
        raise TypeError(f"'{encoding}' decoder returned '{type(result).__name__}' instead of 'str'; "
                        "use codecs.decode() to decode to arbitrary types")
    return result


def _normalize_encoding(encoding, /):
    """Normalize an encoding name *encoding*.

Used for encodings.normalize_encoding. Does not convert to lower case."""
    if not isinstance(encoding, str):
        raise TypeError("_normalize_encoding() argument 'encoding' must be str, not " + type(encoding).__name__)
    out = []
    gap = False
    for ch in encoding:
        if ch == "." or (ch.isascii() and ch.isalnum()):
            if gap and out:
                out.append("_")
            gap = False
            out.append(ch)
        else:
            gap = True
    return "".join(out)


# --- Error handlers ----------------------------------------------------------

def register_error(errors, handler, /):
    """Register the specified error handler under the name errors.

handler must be a callable object, that will be called with an exception
instance containing information about the location of the
encoding/decoding error and must return a (replacement, new position)
tuple."""
    _name_argument("register_error", 1, errors, "errors")
    if not callable(handler):
        raise TypeError("handler must be callable")
    _error_handlers[errors] = handler


def _unregister_error(errors, /):
    """Un-register the specified error handler for the error handling `errors'.

Only custom error handlers can be un-registered. An exception is raised
if the error handling is a built-in one (e.g., 'strict'), or if an error
occurs.

Otherwise, this returns True if a custom handler has been successfully
un-registered, and False if no custom handler for the specified error
handling exists."""
    if errors in _BUILTIN_HANDLERS:
        raise ValueError("cannot un-register built-in error handler '" + errors + "'")
    return _error_handlers.pop(errors, None) is not None


def lookup_error(name, /):
    """lookup_error(errors) -> handler

Return the error handler for the specified error handling name or raise
a LookupError, if no handler exists under this name."""
    if name is None:
        name = "strict"
    _name_argument("lookup_error", 0, name)
    handler = _error_handlers.get(name)
    if handler is None:
        raise LookupError("unknown error handler name '" + name[:400] + "'")
    return handler


def _wrong_exception(exception):
    return TypeError("don't know how to handle " + type(exception).__name__ + " in error callback")


def _span(exception):
    """The start and end of an error, kept inside its object."""
    size = len(exception.object)
    start = min(max(exception.start, 0), max(size - 1, 0))
    end = min(max(exception.end, 1), size)
    return start, end


def strict_errors(exception, /):
    """Implements the 'strict' error handling, which raises a UnicodeError on coding errors."""
    if isinstance(exception, BaseException):
        raise exception
    raise TypeError("codec must pass exception instance")


def ignore_errors(exception, /):
    """Implements the 'ignore' error handling, which ignores malformed data and continues."""
    if isinstance(exception, (UnicodeEncodeError, UnicodeDecodeError, UnicodeTranslateError)):
        return "", _span(exception)[1]
    raise _wrong_exception(exception)


def replace_errors(exception, /):
    """Implements the 'replace' error handling, which replaces malformed data with a replacement marker."""
    if isinstance(exception, (UnicodeEncodeError, UnicodeTranslateError)):
        start, end = _span(exception)
        return ("?" if isinstance(exception, UnicodeEncodeError) else "\ufffd") * max(end - start, 0), end
    if isinstance(exception, UnicodeDecodeError):
        return "\ufffd", _span(exception)[1]
    raise _wrong_exception(exception)


def xmlcharrefreplace_errors(exception, /):
    """Implements the 'xmlcharrefreplace' error handling, which replaces an unencodable character with the appropriate XML character reference."""
    if not isinstance(exception, UnicodeEncodeError):
        raise _wrong_exception(exception)
    start, end = _span(exception)
    return "".join(["&#" + str(ord(ch)) + ";" for ch in exception.object[start:end]]), end


def _escaped(ch):
    value = ord(ch)
    if value < 0x100:
        return "\\x" + format(value, "02x")
    if value < 0x10000:
        return "\\u" + format(value, "04x")
    return "\\U" + format(value, "08x")


def backslashreplace_errors(exception, /):
    """Implements the 'backslashreplace' error handling, which replaces malformed data with a backslashed escape sequence."""
    if isinstance(exception, UnicodeDecodeError):
        start, end = _span(exception)
        return "".join(["\\x" + format(value, "02x") for value in exception.object[start:end]]), end
    if isinstance(exception, (UnicodeEncodeError, UnicodeTranslateError)):
        start, end = _span(exception)
        return "".join([_escaped(ch) for ch in exception.object[start:end]]), end
    raise _wrong_exception(exception)


def namereplace_errors(exception, /):
    """Implements the 'namereplace' error handling, which replaces an unencodable character with a \\N{...} escape sequence."""
    if not isinstance(exception, UnicodeEncodeError):
        raise _wrong_exception(exception)
    unicodedata = _character_names()
    start, end = _span(exception)
    out = []
    for ch in exception.object[start:end]:
        name = unicodedata.name(ch, None)
        out.append(_escaped(ch) if name is None else "\\N{" + name + "}")
    return "".join(out), end


def _standard_encoding(name):
    """How ``name`` stores one surrogate: its width and byte order."""
    name = name.lower()
    if name == "cp65001":
        return 3, ""
    if not name.startswith("utf"):
        return 0, ""
    name = name[3:]
    if name[:1] in ("-", "_") and name:
        name = name[1:]
    if name == "8":
        return 3, ""
    if name[:2] in ("16", "32"):
        width = 2 if name[:2] == "16" else 4
        rest = name[2:]
        if not rest:
            return width, "little"
        if rest[0] in "-_":
            rest = rest[1:]
        if rest in ("be", "le"):
            return width, "big" if rest == "be" else "little"
    return 0, ""


def _surrogatepass(exception, /):
    """Implements the 'surrogatepass' error handling."""
    if isinstance(exception, UnicodeEncodeError):
        width, order = _standard_encoding(exception.encoding)
        start, end = _span(exception)
        if not width:
            raise exception
        out = bytearray()
        for ch in exception.object[start:end]:
            value = ord(ch)
            if value not in _SURROGATES:
                raise exception
            if width == 3:
                out += bytes((0xE0 | value >> 12, 0x80 | value >> 6 & 0x3F, 0x80 | value & 0x3F))
            else:
                out += value.to_bytes(width, order)
        return bytes(out), end
    if isinstance(exception, UnicodeDecodeError):
        width, order = _standard_encoding(exception.encoding)
        start = _span(exception)[0]
        data = exception.object[start:start + width]
        value = 0
        if width and len(data) == width:
            if width != 3:
                value = int.from_bytes(data, order)
            elif data[0] & 0xF0 == 0xE0 and data[1] & 0xC0 == 0x80 and data[2] & 0xC0 == 0x80:
                value = (data[0] & 0x0F) << 12 | (data[1] & 0x3F) << 6 | data[2] & 0x3F
        if value not in _SURROGATES:
            raise exception
        return chr(value), start + width
    raise _wrong_exception(exception)


def _surrogateescape(exception, /):
    """Implements the 'surrogateescape' error handling."""
    if isinstance(exception, UnicodeEncodeError):
        start, end = _span(exception)
        out = bytearray()
        for ch in exception.object[start:end]:
            value = ord(ch)
            if not 0xDC80 <= value <= 0xDCFF:
                raise exception
            out.append(value - 0xDC00)
        return bytes(out), end
    if isinstance(exception, UnicodeDecodeError):
        start, end = _span(exception)
        out = []
        for value in exception.object[start:min(end, start + 4)]:
            if value < 128:
                break
            out.append(chr(0xDC00 + value))
        if not out:
            raise exception
        return "".join(out), start + len(out)
    raise _wrong_exception(exception)


for _name, _handler in (("strict", strict_errors), ("ignore", ignore_errors), ("replace", replace_errors),
                        ("xmlcharrefreplace", xmlcharrefreplace_errors),
                        ("backslashreplace", backslashreplace_errors), ("namereplace", namereplace_errors),
                        ("surrogatepass", _surrogatepass), ("surrogateescape", _surrogateescape)):
    _error_handlers[_name] = _handler
_BUILTIN_HANDLERS = frozenset(_error_handlers)
del _name, _handler


def _handled(result, size, message, kinds):
    if not isinstance(result, tuple) or len(result) != 2 or not isinstance(result[0], kinds):
        raise TypeError(message)
    position = result[1].__index__()
    if position < 0:
        position += size
    if position < 0 or position > size:
        raise IndexError("position " + str(position) + " from error handler out of bounds")
    return result[0], position


def _encode_problem(errors, encoding, text, start, end, reason):
    """What replaces ``text[start:end]``, and where encoding goes on."""
    error = UnicodeEncodeError(encoding, text, start, end, reason)
    if errors is None or errors == "strict":
        raise error
    return _handled(lookup_error(errors)(error), len(text),
                    "encoding error handler must return (str/bytes, int) tuple", (str, bytes))


def _decode_problem(errors, encoding, data, start, end, reason):
    """The replacement, where decoding goes on, and the data to go on with,
    which the handler may have exchanged."""
    error = UnicodeDecodeError(encoding, data, start, end, reason)
    if errors is None or errors == "strict":
        raise error
    result = lookup_error(errors)(error)
    data = error.object
    if not isinstance(data, bytes):
        raise TypeError("exception attribute object must be bytes")
    text, position = _handled(result, len(data), "decoding error handler must return (str, int) tuple", str)
    return text, position, data


# --- Arguments ---------------------------------------------------------------

def _data(data):
    if type(data) is bytes:
        return data
    if isinstance(data, str):
        raise TypeError("a bytes-like object is required, not 'str'")
    return memoryview(data).tobytes()


def _text(function, value):
    if not isinstance(value, str):
        raise TypeError(function + "() argument 1 must be str, not "
                        + ("None" if value is None else type(value).__name__))
    return value


def readbuffer_encode(data, errors=None, /):
    data = data.encode() if isinstance(data, str) else _data(data)
    return data, len(data)


# --- UTF-8, ASCII and Latin-1 ------------------------------------------------

def _encode_narrow(text, errors, limit, encoding):
    reason = "ordinal not in range(" + str(limit) + ")"
    size = len(text)
    out = []
    at = 0
    while at < size:
        start = at
        while at < size and ord(text[at]) < limit:
            at += 1
        out.append(text[start:at].encode("latin-1"))
        if at == size:
            break
        end = at + 1
        while end < size and ord(text[end]) >= limit:
            end += 1
        if errors == "surrogateescape":
            while at < end and 0xDC80 <= ord(text[at]) <= 0xDCFF:
                out.append(bytes((ord(text[at]) - 0xDC00,)))
                at += 1
            if at == end:
                continue
        start = at
        new, at = _encode_problem(errors, encoding, text, start, end, reason)
        if isinstance(new, str):
            for ch in new:
                if ord(ch) >= limit:
                    raise UnicodeEncodeError(encoding, text, start, end, reason)
            new = new.encode("latin-1")
        out.append(new)
    return b"".join(out)


def latin_1_encode(str, errors=None, /):
    text = _text("latin_1_encode", str)
    try:
        return text.encode("latin-1"), len(text)
    except UnicodeEncodeError:
        return _encode_narrow(text, errors, 256, "latin-1"), len(text)


def ascii_encode(str, errors=None, /):
    text = _text("ascii_encode", str)
    try:
        return text.encode("ascii"), len(text)
    except UnicodeEncodeError:
        return _encode_narrow(text, errors, 128, "ascii"), len(text)


def latin_1_decode(data, errors=None, /):
    data = _data(data)
    return data.decode("latin-1"), len(data)


def ascii_decode(data, errors=None, /):
    data = _data(data)
    size = len(data)
    if data.isascii():
        return data.decode("ascii"), size
    out = []
    at = 0
    while at < len(data):
        start = at
        while at < len(data) and data[at] < 128:
            at += 1
        out.append(data[start:at].decode("ascii"))
        if at < len(data):
            new, at, data = _decode_problem(errors, "ascii", data, at, at + 1, "ordinal not in range(128)")
            out.append(new)
    return "".join(out), size


def utf_8_encode(str, errors=None, /):
    text = _text("utf_8_encode", str)
    try:
        return text.encode("utf-8"), len(text)
    except UnicodeEncodeError:
        pass
    size = len(text)
    out = []
    at = 0
    while at < size:
        start = at
        while at < size and ord(text[at]) not in _SURROGATES:
            at += 1
        out.append(text[start:at].encode("utf-8"))
        if at == size:
            break
        end = at + 1
        while end < size and ord(text[end]) in _SURROGATES:
            end += 1
        if errors == "surrogateescape":
            while at < end and 0xDC80 <= ord(text[at]) <= 0xDCFF:
                out.append(bytes((ord(text[at]) - 0xDC00,)))
                at += 1
            if at == end:
                continue
        start = at
        new, at = _encode_problem(errors, "utf-8", text, start, end, "surrogates not allowed")
        if isinstance(new, bytes):
            out.append(new)
        elif new.isascii():
            out.append(new.encode("ascii"))
        else:
            raise UnicodeEncodeError("utf-8", text, start, end, "surrogates not allowed")
    return b"".join(out), size


def _utf_8_sequence(data, at):
    """The bytes a sequence at ``at`` spans, and what is wrong with it: 0 for
    nothing, 1 for an incomplete one, 2 and 3 for a bad start or successor."""
    first = data[at]
    size = len(data)
    if first < 0xC2 or first > 0xF4:
        return 1, 2
    length = 2 if first < 0xE0 else 3 if first < 0xF0 else 4
    low = 0xA0 if first == 0xE0 else 0x90 if first == 0xF0 else 0x80
    high = 0x9F if first == 0xED else 0x8F if first == 0xF4 else 0xBF
    count = 1
    while count < length:
        if at + count >= size:
            return count, 1
        if not low <= data[at + count] <= high:
            return count, 3
        low = 0x80
        high = 0xBF
        count += 1
    return length, 0


_UTF_8_REASONS = ("", "unexpected end of data", "invalid start byte", "invalid continuation byte")


def utf_8_decode(data, errors=None, final=False, /):
    data = _data(data)
    size = len(data)
    try:
        return data.decode("utf-8"), size
    except UnicodeDecodeError as error:
        at = error.start
    out = []
    begin = 0
    while at < len(data):
        if data[at] < 0x80:
            at += 1
            continue
        length, problem = _utf_8_sequence(data, at)
        if problem == 0:
            at += length
            continue
        if problem == 1 and not final:
            break
        out.append(data[begin:at].decode("utf-8"))
        new, at, data = _decode_problem(errors, "utf-8", data, at, at + length, _UTF_8_REASONS[problem])
        out.append(new)
        begin = at
    out.append(data[begin:at].decode("utf-8"))
    return "".join(out), size if final else at


# --- UTF-16 and UTF-32 -------------------------------------------------------

def _encode_wide(text, errors, width, order):
    """``order`` is -1 for little endian, 1 for big endian and 0 for the
    native order after a byte order mark."""
    little = order < 0 or (order == 0 and _LITTLE)
    byteorder = "little" if little else "big"
    encoding = "utf-" + str(8 * width) + ("" if order == 0 else "-le" if order < 0 else "-be")
    out = bytearray(b"" if order else (0xFEFF).to_bytes(width, byteorder))
    size = len(text)
    at = 0
    while at < size:
        value = ord(text[at])
        if value not in _SURROGATES:
            if width == 2 and value >= 0x10000:
                value -= 0x10000
                out += (0xD800 | value >> 10).to_bytes(2, byteorder)
                value = 0xDC00 | value & 0x3FF
            out += value.to_bytes(width, byteorder)
            at += 1
            continue
        start = at
        new, at = _encode_problem(errors, encoding, text, start, start + 1, "surrogates not allowed")
        if isinstance(new, bytes) and len(new) % width == 0:
            out += new
        elif isinstance(new, str) and new.isascii():
            for ch in new:
                out += ord(ch).to_bytes(width, byteorder)
        else:
            raise UnicodeEncodeError(encoding, text, start, start + 1, "surrogates not allowed")
    return bytes(out), size


def _utf_16_encode(text, errors, order):
    little = order < 0 or (order == 0 and _LITTLE)
    try:
        data = text.encode("utf-16-le" if little else "utf-16-be")
    except UnicodeEncodeError:
        return _encode_wide(text, errors, 2, order)
    if order == 0:
        data = (b"\xff\xfe" if little else b"\xfe\xff") + data
    return data, len(text)


def _order(byteorder):
    return -1 if byteorder < 0 else 1 if byteorder > 0 else 0


def utf_16_encode(str, errors=None, byteorder=0, /):
    return _utf_16_encode(_text("utf_16_encode", str), errors, _order(byteorder))


def utf_16_le_encode(str, errors=None, /):
    return _utf_16_encode(_text("utf_16_le_encode", str), errors, -1)


def utf_16_be_encode(str, errors=None, /):
    return _utf_16_encode(_text("utf_16_be_encode", str), errors, 1)


def utf_32_encode(str, errors=None, byteorder=0, /):
    return _encode_wide(_text("utf_32_encode", str), errors, 4, _order(byteorder))


def utf_32_le_encode(str, errors=None, /):
    return _encode_wide(_text("utf_32_le_encode", str), errors, 4, -1)


def utf_32_be_encode(str, errors=None, /):
    return _encode_wide(_text("utf_32_be_encode", str), errors, 4, 1)


def _utf_16_decode(data, errors, order, final):
    """The text, the bytes used, and the byte order found. With ``final``
    all bytes count as used, whatever a handler put in their place."""
    data = _data(data)
    size = len(data)
    at = 0
    if order == 0 and len(data) >= 2:
        if data[0] == 0xFF and data[1] == 0xFE:
            at = 2
            order = -1
        elif data[0] == 0xFE and data[1] == 0xFF:
            at = 2
            order = 1
    if at == len(data):
        return "", at, order
    little = order < 0 or (order == 0 and _LITTLE)
    encoding = "utf-16-le" if little else "utf-16-be"
    if (len(data) - at) % 2 == 0:
        try:
            return data[at:].decode(encoding), len(data), order
        except UnicodeDecodeError:
            pass
    first = 1 if little else 0
    out = []
    begin = at
    while True:
        left = len(data) - at
        if left < 2:
            if left == 0 or not final:
                break
            problem = "truncated data"
            end = len(data)
        else:
            value = data[at + first] << 8 | data[at + 1 - first]
            if value not in _SURROGATES:
                at += 2
                continue
            if value >= 0xDC00:
                problem = "illegal encoding"
                end = at + 2
            elif left < 4:
                if not final:
                    break
                problem = "unexpected end of data"
                end = len(data)
            elif 0xDC00 <= data[at + 2 + first] << 8 | data[at + 3 - first] < 0xE000:
                at += 4
                continue
            else:
                problem = "illegal UTF-16 surrogate"
                end = at + 2
        out.append(data[begin:at].decode(encoding))
        new, at, data = _decode_problem(errors, encoding, data, at, end, problem)
        out.append(new)
        begin = at
    out.append(data[begin:at].decode(encoding))
    return "".join(out), size if final else at, order


def utf_16_decode(data, errors=None, final=False, /):
    return _utf_16_decode(data, errors, 0, final)[:2]


def utf_16_le_decode(data, errors=None, final=False, /):
    return _utf_16_decode(data, errors, -1, final)[:2]


def utf_16_be_decode(data, errors=None, final=False, /):
    return _utf_16_decode(data, errors, 1, final)[:2]


def utf_16_ex_decode(data, errors=None, byteorder=0, final=False, /):
    return _utf_16_decode(data, errors, _order(byteorder), final)


def _utf_32_decode(data, errors, order, final):
    data = _data(data)
    size = len(data)
    at = 0
    if order == 0 and len(data) >= 4:
        if data[:4] == b"\xff\xfe\0\0":
            at = 4
            order = -1
        elif data[:4] == b"\0\0\xfe\xff":
            at = 4
            order = 1
    if at == len(data):
        return "", at, order
    little = order < 0 or (order == 0 and _LITTLE)
    encoding = "utf-32-le" if little else "utf-32-be"
    byteorder = "little" if little else "big"
    out = []
    while True:
        left = len(data) - at
        if left < 4:
            if left == 0 or not final:
                break
            problem = "truncated data"
            end = len(data)
        else:
            value = int.from_bytes(data[at:at + 4], byteorder)
            if value in _SURROGATES:
                problem = "code point in surrogate code point range(0xd800, 0xe000)"
            elif value > 0x10FFFF:
                problem = "code point not in range(0x110000)"
            else:
                out.append(chr(value))
                at += 4
                continue
            end = at + 4
        new, at, data = _decode_problem(errors, encoding, data, at, end, problem)
        out.append(new)
    return "".join(out), size if final else at, order


def utf_32_decode(data, errors=None, final=False, /):
    return _utf_32_decode(data, errors, 0, final)[:2]


def utf_32_le_decode(data, errors=None, final=False, /):
    return _utf_32_decode(data, errors, -1, final)[:2]


def utf_32_be_decode(data, errors=None, final=False, /):
    return _utf_32_decode(data, errors, 1, final)[:2]


def utf_32_ex_decode(data, errors=None, byteorder=0, final=False, /):
    return _utf_32_decode(data, errors, _order(byteorder), final)


# --- UTF-7 -------------------------------------------------------------------

_BASE64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
_BASE64_VALUES = {ord(ch): value for value, ch in enumerate(_BASE64)}
# What may stand for itself: everything printable but "+", "\\" and "~",
# with tab, line feed and carriage return.
_UTF_7_DIRECT = frozenset([value for value in range(32, 127) if chr(value) not in "+\\~"] + [9, 10, 13])


def utf_7_encode(str, errors=None, /):
    text = _text("utf_7_encode", str)
    out = []
    shifted = False
    bits = 0
    held = 0
    for ch in text:
        value = ord(ch)
        if value in _UTF_7_DIRECT:
            if shifted:
                if bits:
                    out.append(_BASE64[held << (6 - bits) & 63])
                    bits = 0
                    held = 0
                shifted = False
                if value in _BASE64_VALUES or ch == "-":
                    out.append("-")
            out.append(ch)
            continue
        if not shifted:
            if ch == "+":
                out.append("+-")
                continue
            out.append("+")
            shifted = True
        if value >= 0x10000:
            value -= 0x10000
            held = held << 32 | (0xD800 | value >> 10) << 16 | 0xDC00 | value & 0x3FF
            bits += 32
        else:
            held = held << 16 | value
            bits += 16
        while bits >= 6:
            bits -= 6
            out.append(_BASE64[held >> bits & 63])
        held &= (1 << bits) - 1
    if bits:
        out.append(_BASE64[held << (6 - bits) & 63])
    if shifted:
        out.append("-")
    return "".join(out).encode("ascii"), len(text)


def utf_7_decode(data, errors=None, final=False, /):
    data = _data(data)
    size = len(data)
    out = []
    shifted = False
    shift_start = 0
    shift_out = 0
    bits = 0
    held = 0
    surrogate = 0
    at = 0
    while True:
        problem = ""
        if at >= len(data):
            if not (shifted and final):
                break
            shifted = False
            if not (surrogate or bits >= 6 or held):
                break
            problem = "unterminated shift sequence"
            start = shift_start
            at = len(data)
        else:
            ch = data[at]
            if shifted:
                value = _BASE64_VALUES.get(ch)
                if value is not None:
                    held = held << 6 | value
                    bits += 6
                    at += 1
                    if bits >= 16:
                        bits -= 16
                        unit = held >> bits
                        held &= (1 << bits) - 1
                        if surrogate:
                            if 0xDC00 <= unit < 0xE000:
                                out.append(chr(0x10000 + ((surrogate - 0xD800) << 10) + unit - 0xDC00))
                                surrogate = 0
                                continue
                            out.append(chr(surrogate))
                            surrogate = 0
                        if 0xD800 <= unit < 0xDC00:
                            surrogate = unit
                        else:
                            out.append(chr(unit))
                    continue
                shifted = False
                start = shift_start
                if bits >= 6:
                    at += 1
                    problem = "partial character in shift sequence"
                elif held:
                    at += 1
                    problem = "non-zero padding bits in shift sequence"
                else:
                    if surrogate and ch < 128 and ch != 43:
                        out.append(chr(surrogate))
                    surrogate = 0
                    if ch == 45:
                        at += 1
                    continue
            elif ch == 43:
                start = shift_start = at
                at += 1
                if at < len(data) and data[at] == 45:
                    at += 1
                    out.append("+")
                    continue
                if at >= len(data) or data[at] in _BASE64_VALUES:
                    shifted = True
                    surrogate = 0
                    shift_out = len(out)
                    bits = 0
                    held = 0
                    continue
                at += 1
                problem = "ill-formed sequence"
            elif ch < 128:
                at += 1
                out.append(chr(ch))
                continue
            else:
                start = shift_start = at
                at += 1
                problem = "unexpected special character"
        new, at, data = _decode_problem(errors, "utf7", data, start, at, problem)
        out.append(new)
    if shifted:
        # The sequence may go on in the next piece: give it back.
        return "".join(out[:shift_out]), shift_start
    return "".join(out), size if final else at


# --- Escapes -----------------------------------------------------------------

def _hexadecimal(data, at, count):
    """The number in up to ``count`` hexadecimal digits, and where they end."""
    value = 0
    stop = at + count
    while at < stop and at < len(data):
        ch = data[at]
        if 48 <= ch <= 57:
            digit = ch - 48
        elif 97 <= ch <= 102:
            digit = ch - 87
        elif 65 <= ch <= 70:
            digit = ch - 55
        else:
            break
        value = value << 4 | digit
        at += 1
    return value, at


_SIMPLE_ESCAPES = {
    92: "\\", 39: "'", 34: '"', 98: "\b", 102: "\f", 116: "\t", 110: "\n", 114: "\r", 118: "\v", 97: "\a",
}
_HEX_ESCAPES = {120: (2, "truncated \\xXX escape"), 117: (4, "truncated \\uXXXX escape"),
                85: (8, "truncated \\UXXXXXXXX escape")}


def _invalid_escape(message):
    _warn(message + " Such sequences will not work in the future. ", DeprecationWarning, 3)


def unicode_escape_decode(data, errors=None, final=True, /):
    data = data.encode() if isinstance(data, str) else _data(data)
    size = len(data)
    out = []
    invalid = -1
    at = 0
    while at < len(data):
        start = data.find(b"\\", at)
        if start < 0:
            out.append(data[at:].decode("latin-1"))
            at = len(data)
            break
        if start > at:
            out.append(data[at:start].decode("latin-1"))
        at = start + 1
        incomplete = False
        if at >= len(data):
            message = "\\ at end of string"
            incomplete = True
        else:
            ch = data[at]
            at += 1
            if ch == 10:
                continue
            simple = _SIMPLE_ESCAPES.get(ch)
            if simple is not None:
                out.append(simple)
                continue
            if 48 <= ch <= 55:
                value = ch - 48
                stop = at + 2
                while at < stop and at < len(data) and 48 <= data[at] <= 55:
                    value = value << 3 | data[at] - 48
                    at += 1
                if value > 255 and invalid == -1:
                    invalid = value
                out.append(chr(value))
                continue
            digits = _HEX_ESCAPES.get(ch)
            if digits is not None:
                count, message = digits
                stop = at + count
                value, at = _hexadecimal(data, at, count)
                if at == stop:
                    if value <= 0x10FFFF:
                        out.append(chr(value))
                        continue
                    message = "illegal Unicode character"
                else:
                    incomplete = at >= len(data)
            elif ch == 78:
                message = "malformed \\N character escape"
                if at >= len(data):
                    incomplete = True
                elif data[at] == 123:
                    at += 1
                    stop = data.find(b"}", at)
                    if stop < 0:
                        at = len(data)
                        incomplete = True
                    elif stop > at:
                        name = data[at:stop].decode("latin-1")
                        at = stop + 1
                        try:
                            found = _character_names().lookup(name)
                        except KeyError:
                            found = ""
                        if len(found) == 1:
                            out.append(found)
                            continue
                        message = "unknown Unicode character name"
            else:
                if invalid == -1:
                    invalid = ch
                out.append("\\")
                out.append(chr(ch))
                continue
        if incomplete and not final:
            at = start
            break
        new, at, data = _decode_problem(errors, "unicodeescape", data, start, at, message)
        out.append(new)
    if invalid > 255:
        _invalid_escape('"\\' + format(invalid, "o") + '" is an invalid octal escape sequence.')
    elif invalid >= 0:
        _invalid_escape('"\\' + chr(invalid) + '" is an invalid escape sequence.')
    return "".join(out), size if final else at


def raw_unicode_escape_decode(data, errors=None, final=True, /):
    data = data.encode() if isinstance(data, str) else _data(data)
    size = len(data)
    out = []
    at = 0
    while at < len(data):
        start = data.find(b"\\", at)
        if start < 0 or (start + 1 == len(data) and final):
            out.append(data[at:].decode("latin-1"))
            at = len(data)
            break
        if start > at:
            out.append(data[at:start].decode("latin-1"))
        at = start + 1
        if at >= len(data):
            at = start
            break
        ch = data[at]
        at += 1
        if ch != 117 and ch != 85:
            out.append("\\")
            out.append(chr(ch))
            continue
        count, message = _HEX_ESCAPES[ch]
        stop = at + count
        value, at = _hexadecimal(data, at, count)
        if at == stop:
            if value <= 0x10FFFF:
                out.append(chr(value))
                continue
            message = "\\Uxxxxxxxx out of range"
        elif at >= len(data) and not final:
            at = start
            break
        new, at, data = _decode_problem(errors, "rawunicodeescape", data, start, at, message)
        out.append(new)
    return "".join(out), size if final else at


def unicode_escape_encode(str, errors=None, /):
    text = _text("unicode_escape_encode", str)
    out = []
    for ch in text:
        value = ord(ch)
        if value == 92:
            out.append("\\\\")
        elif 32 <= value < 127:
            out.append(ch)
        elif value == 9:
            out.append("\\t")
        elif value == 10:
            out.append("\\n")
        elif value == 13:
            out.append("\\r")
        else:
            out.append(_escaped(ch))
    return "".join(out).encode("ascii"), len(text)


def raw_unicode_escape_encode(str, errors=None, /):
    text = _text("raw_unicode_escape_encode", str)
    try:
        return text.encode("latin-1"), len(text)
    except UnicodeEncodeError:
        return "".join([ch if ord(ch) < 256 else _escaped(ch) for ch in text]).encode("latin-1"), len(text)


def escape_encode(data, errors=None, /):
    if not isinstance(data, bytes):
        raise TypeError("escape_encode() argument 1 must be bytes, not " + type(data).__name__)
    out = []
    for value in data:
        if value == 39:
            out.append("\\'")
        elif value == 92:
            out.append("\\\\")
        elif value == 9:
            out.append("\\t")
        elif value == 10:
            out.append("\\n")
        elif value == 13:
            out.append("\\r")
        elif 32 <= value < 127:
            out.append(chr(value))
        else:
            out.append("\\x" + format(value, "02x"))
    return "".join(out).encode("ascii"), len(data)


def escape_decode(data, errors=None, /):
    data = data.encode() if isinstance(data, str) else _data(data)
    size = len(data)
    out = bytearray()
    invalid = -1
    at = 0
    while at < size:
        ch = data[at]
        at += 1
        if ch != 92:
            out.append(ch)
            continue
        if at >= size:
            raise ValueError("Trailing \\ in string")
        ch = data[at]
        at += 1
        if ch == 10:
            continue
        simple = _SIMPLE_ESCAPES.get(ch)
        if simple is not None:
            out.append(ord(simple))
        elif 48 <= ch <= 55:
            value = ch - 48
            stop = at + 2
            while at < stop and at < size and 48 <= data[at] <= 55:
                value = value << 3 | data[at] - 48
                at += 1
            if value > 255 and invalid == -1:
                invalid = value
            out.append(value & 255)
        elif ch == 120:
            value, stop = _hexadecimal(data, at, 2)
            if stop == at + 2:
                out.append(value)
                at = stop
                continue
            if errors is None or errors == "strict":
                raise ValueError("invalid \\x escape at position " + str(at - 2))
            if errors == "replace":
                out.append(63)
            elif errors != "ignore":
                raise ValueError("decoding error; unknown error handling code: " + errors[:400])
            at = stop
        else:
            if invalid == -1:
                invalid = ch
            out.append(92)
            out.append(ch)
    if invalid > 255:
        _invalid_escape('b"\\' + format(invalid, "o") + '" is an invalid octal escape sequence.')
    elif invalid >= 0:
        _invalid_escape('b"\\' + chr(invalid) + '" is an invalid escape sequence.')
    return bytes(out), size


# --- Character maps ----------------------------------------------------------

class EncodingMap(dict):
    """The encoding table ``charmap_build`` makes from a decoding table."""

    __slots__ = ()

    def size(self):
        """Return the size (in bytes) of this object."""
        return self.__sizeof__()


def charmap_build(map, /):
    if not isinstance(map, str):
        raise TypeError("charmap_build() argument must be str, not " + type(map).__name__)
    result = EncodingMap() if len(map) == 256 and map[0] == "\0" else {}
    for index in range(min(len(map), 256)):
        ch = map[index]
        if ch != "\ufffe":
            result[ord(ch)] = index
    return result


def _map_item(mapping, key):
    try:
        return mapping[key]
    except LookupError:
        return None


_UNDEFINED = "character maps to <undefined>"


def charmap_decode(data, errors=None, mapping=None, /):
    data = _data(data)
    size = len(data)
    if mapping is None:
        return data.decode("latin-1"), size
    table = mapping if type(mapping) is str else None
    if table is not None and len(table) >= 256:
        text = data.decode("latin-1").translate(table)
        if "\ufffe" not in text:
            return text, size
    out = []
    at = 0
    while at < len(data):
        value = data[at]
        if table is not None:
            item = table[value] if value < len(table) else None
        else:
            item = _map_item(mapping, value)
        if isinstance(item, int):
            if item == 0xFFFE:
                item = None
            elif not 0 <= item <= 0x10FFFF:
                raise TypeError("character mapping must be in range(0x110000)")
            else:
                item = chr(item)
        elif item == "\ufffe":
            item = None
        elif item is not None and not isinstance(item, str):
            raise TypeError("character mapping must return integer, None or str")
        if item is not None:
            out.append(item)
            at += 1
            continue
        new, at, data = _decode_problem(errors, "charmap", data, at, at + 1, _UNDEFINED)
        out.append(new)
    return "".join(out), size


def _map_character(mapping, value):
    """The bytes a character maps to, or None."""
    item = _map_item(mapping, value)
    if item is None:
        return None
    if isinstance(item, int):
        if not 0 <= item <= 255:
            raise TypeError("character mapping must be in range(256)")
        return bytes((item,))
    if isinstance(item, bytes):
        return item
    raise TypeError("character mapping must return integer, bytes or None, not " + type(item).__name__)


def charmap_encode(str, errors=None, mapping=None, /):
    text = _text("charmap_encode", str)
    size = len(text)
    if mapping is None:
        return latin_1_encode(text, errors)
    out = []
    at = 0
    while at < size:
        item = _map_character(mapping, ord(text[at]))
        if item is not None:
            out.append(item)
            at += 1
            continue
        start = at
        end = at + 1
        while end < size and _map_character(mapping, ord(text[end])) is None:
            end += 1
        new, at = _encode_problem(errors, "charmap", text, start, end, _UNDEFINED)
        if isinstance(new, bytes):
            out.append(new)
            continue
        for ch in new:
            item = _map_character(mapping, ord(ch))
            if item is None:
                raise UnicodeEncodeError("charmap", text, start, end, _UNDEFINED)
            out.append(item)
    return b"".join(out), size


def _ascii_whole(data, errors, final):
    return ascii_decode(data, errors)


def _latin_1_whole(data, errors, final):
    return latin_1_decode(data, errors)


# The names str.encode and bytes.decode serve without the codec registry.
_DIRECT_CODECS = {
    "utf_8": (utf_8_encode, utf_8_decode), "utf8": (utf_8_encode, utf_8_decode),
    "utf_16": (utf_16_encode, utf_16_decode), "utf16": (utf_16_encode, utf_16_decode),
    "utf_32": (utf_32_encode, utf_32_decode), "utf32": (utf_32_encode, utf_32_decode),
    "ascii": (ascii_encode, _ascii_whole), "us_ascii": (ascii_encode, _ascii_whole),
    "latin1": (latin_1_encode, _latin_1_whole), "latin_1": (latin_1_encode, _latin_1_whole),
    "iso_8859_1": (latin_1_encode, _latin_1_whole), "iso8859_1": (latin_1_encode, _latin_1_whole),
}
