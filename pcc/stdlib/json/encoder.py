"""Implementation of JSONEncoder
"""
import sys

from pcc.extern import c_int64, c_obj, extern

# CPython has these functions in C.
__pcc_builtin_functions__ = ("encode_basestring", "encode_basestring_ascii")

# dumps without an indent for exact builtin values, or None: then the
# encoders below do the work, errors included. The last argument is the sum of
# 1 (sort keys), 2 (ensure ASCII) and 4 (allow NaN and the infinities).
_try_dumps = extern("pcc_json_try_dumps", (c_obj, c_obj, c_obj, c_int64), c_obj)
_NATIVE = sys.implementation.name == 'pcc'

ESCAPE_DCT = {
    '\\': '\\\\',
    '"': '\\"',
    '\b': '\\b',
    '\f': '\\f',
    '\n': '\\n',
    '\r': '\\r',
    '\t': '\\t',
}
for i in range(0x20):
    ESCAPE_DCT.setdefault(chr(i), '\\u{0:04x}'.format(i))
del i

INFINITY = float('inf')

try:
    _DICT_TYPES = (dict, frozendict)
except NameError:
    # A pcc without the builtin frozendict has no value of that type.
    _DICT_TYPES = (dict,)


def encode_basestring(s):
    """Return a JSON representation of a Python string

    """
    if not isinstance(s, str):
        raise TypeError("first argument must be a string, not "
                        + type(s).__name__)
    if type(s) is not str:
        # The text itself, whatever a subclass overrides.
        s = ''.join((s,))
    chunks = ['"']
    start = 0
    for i, c in enumerate(s):
        if c < ' ' or c == '"' or c == '\\':
            chunks.append(s[start:i])
            chunks.append(ESCAPE_DCT[c])
            start = i + 1
    chunks.append(s[start:])
    chunks.append('"')
    return ''.join(chunks)


def encode_basestring_ascii(s):
    """Return an ASCII-only JSON representation of a Python string

    """
    if not isinstance(s, str):
        raise TypeError("first argument must be a string, not "
                        + type(s).__name__)
    if type(s) is not str:
        # The text itself, whatever a subclass overrides.
        s = ''.join((s,))
    chunks = ['"']
    start = 0
    for i, c in enumerate(s):
        if ' ' <= c <= '~' and c != '"' and c != '\\':
            continue
        chunks.append(s[start:i])
        start = i + 1
        if c in ESCAPE_DCT:
            chunks.append(ESCAPE_DCT[c])
            continue
        n = ord(c)
        if n >= 0x10000:
            # surrogate pair
            n -= 0x10000
            chunks.append('\\u{0:04x}'.format(0xd800 | ((n >> 10) & 0x3ff)))
            n = 0xdc00 | (n & 0x3ff)
        chunks.append('\\u{0:04x}'.format(n))
    chunks.append(s[start:])
    chunks.append('"')
    return ''.join(chunks)


# What CPython without its _json accelerator has.
c_encode_basestring = c_encode_basestring_ascii = c_make_encoder = None
py_encode_basestring = encode_basestring
py_encode_basestring_ascii = encode_basestring_ascii


def native_text(encoder, o):
    """The JSON text of ``o`` when the runtime can write it, else None."""
    if (not _NATIVE or type(encoder) is not JSONEncoder
            or encoder.indent is not None or 'default' in encoder.__dict__):
        return None
    flags = 0
    if encoder.sort_keys:
        flags += 1
    if encoder.ensure_ascii:
        flags += 2
    if encoder.allow_nan:
        flags += 4
    return _try_dumps(o, encoder.item_separator, encoder.key_separator, flags)


def _float_text(value, allow_nan):
    if value != value:
        text = 'NaN'
    elif value == INFINITY:
        text = 'Infinity'
    elif value == -INFINITY:
        text = '-Infinity'
    else:
        return float.__repr__(value)
    if not allow_nan:
        raise ValueError("Out of range float values are not JSON compliant: "
                         + repr(value))
    return text


def _note_type(value):
    cls = type(value)
    if cls.__module__ in ('builtins', '__main__'):
        return cls.__qualname__
    return f'{cls.__module__}.{cls.__qualname__}'


class _TextEncoder:
    """The one-shot encoder CPython writes in C (_json.make_encoder)."""

    def __init__(self, encoder, indent, append):
        self.append = append
        self.default = encoder.default
        self.indent = indent
        self.markers = {} if encoder.check_circular else None
        self.sort_keys = bool(encoder.sort_keys)
        self.skipkeys = bool(encoder.skipkeys)
        self.allow_nan = bool(encoder.allow_nan)
        self.item_separator = encoder.item_separator
        self.key_separator = encoder.key_separator
        self.string = (encode_basestring_ascii if encoder.ensure_ascii
                       else encode_basestring)

    def enter(self, o):
        if self.markers is not None:
            if id(o) in self.markers:
                raise ValueError("Circular reference detected")
            self.markers[id(o)] = o

    def leave(self, o):
        if self.markers is not None:
            del self.markers[id(o)]

    def write(self, o, level):
        if o is None:
            self.append('null')
        elif o is True:
            self.append('true')
        elif o is False:
            self.append('false')
        elif isinstance(o, str):
            self.append(self.string(o))
        elif isinstance(o, int):
            # Subclasses of int/float may override __repr__, but we still
            # want to encode them as integers/floats in JSON.
            self.append(int.__repr__(o))
        elif isinstance(o, float):
            self.append(_float_text(o, self.allow_nan))
        elif isinstance(o, (list, tuple)):
            self.write_list(o, level)
        elif isinstance(o, _DICT_TYPES):
            self.write_dict(o, level)
        else:
            self.enter(o)
            replacement = self.default(o)
            try:
                self.write(replacement, level)
            except BaseException as exc:
                exc.add_note(f'when serializing {_note_type(o)} object')
                raise
            self.leave(o)

    def write_list(self, items, level):
        # A list may grow or shrink while its items are written.
        values = items if type(items) is list else list(items)
        if not values:
            self.append('[]')
            return
        self.enter(items)
        self.append('[')
        separator = self.item_separator
        if self.indent is not None:
            level += 1
            newline = '\n' + self.indent * level
            separator += newline
            self.append(newline)
        index = 0
        while index < len(values):
            if index:
                self.append(separator)
            try:
                self.write(values[index], level)
            except BaseException as exc:
                exc.add_note(f'when serializing {_note_type(items)} item {index}')
                raise
            index += 1
        if self.indent is not None:
            self.append('\n' + self.indent * (level - 1))
        self.append(']')
        self.leave(items)

    def write_dict(self, dct, level):
        if not len(dct):
            self.append('{}')
            return
        self.enter(dct)
        self.append('{')
        separator = self.item_separator
        newline = None
        if self.indent is not None:
            level += 1
            newline = '\n' + self.indent * level
            separator += newline
        items = list(dct.items())
        if self.sort_keys:
            items.sort()
        first = True
        for key, value in items:
            if isinstance(key, str):
                text = key
            # JavaScript is weakly typed for these, so it makes sense to
            # also allow them.  Many encoders seem to do something like this.
            elif isinstance(key, float):
                text = _float_text(key, self.allow_nan)
            elif key is True:
                text = 'true'
            elif key is False:
                text = 'false'
            elif key is None:
                text = 'null'
            elif isinstance(key, int):
                text = int.__repr__(key)
            elif self.skipkeys:
                continue
            else:
                raise TypeError('keys must be str, int, float, bool or None, '
                                f'not {type(key).__name__}')
            if first:
                first = False
                if newline is not None:
                    self.append(newline)
            else:
                self.append(separator)
            self.append(self.string(text))
            self.append(self.key_separator)
            try:
                self.write(value, level)
            except BaseException as exc:
                exc.add_note(f'when serializing {_note_type(dct)} item {key!r}')
                raise
        if newline is not None and not first:
            self.append('\n' + self.indent * (level - 1))
        self.append('}')
        self.leave(dct)


class JSONEncoder(object):
    """Extensible JSON <https://json.org> encoder for Python data structures.

    Supports the following objects and types by default:

    +-------------------+---------------+
    | Python            | JSON          |
    +===================+===============+
    | dict, frozendict  | object        |
    +-------------------+---------------+
    | list, tuple       | array         |
    +-------------------+---------------+
    | str               | string        |
    +-------------------+---------------+
    | int, float        | number        |
    +-------------------+---------------+
    | True              | true          |
    +-------------------+---------------+
    | False             | false         |
    +-------------------+---------------+
    | None              | null          |
    +-------------------+---------------+

    To extend this to recognize other objects, subclass and implement a
    ``.default()`` method with another method that returns a serializable
    object for ``o`` if possible, otherwise it should call the superclass
    implementation (to raise ``TypeError``).

    """
    item_separator = ', '
    key_separator = ': '
    def __init__(self, *, skipkeys=False, ensure_ascii=True,
            check_circular=True, allow_nan=True, sort_keys=False,
            indent=None, separators=None, default=None):
        """Constructor for JSONEncoder, with sensible defaults.

        If skipkeys is false, then it is a TypeError to attempt
        encoding of keys that are not str, int, float, bool or None.
        If skipkeys is True, such items are simply skipped.

        If ensure_ascii is true, the output is guaranteed to be str objects
        with all incoming non-ASCII and non-printable characters escaped.
        If ensure_ascii is false, the output can contain non-ASCII and
        non-printable characters.

        If check_circular is true, then lists, dicts, and custom encoded
        objects will be checked for circular references during encoding to
        prevent an infinite recursion (which would cause a RecursionError).
        Otherwise, no such check takes place.

        If allow_nan is true, then NaN, Infinity, and -Infinity will be
        encoded as such.  This behavior is not JSON specification compliant,
        but is consistent with most JavaScript based encoders and decoders.
        Otherwise, it will be a ValueError to encode such floats.

        If sort_keys is true, then the output of dictionaries will be
        sorted by key; this is useful for regression tests to ensure
        that JSON serializations can be compared on a day-to-day basis.

        If indent is a non-negative integer, then JSON array
        elements and object members will be pretty-printed with that
        indent level.  An indent level of 0 will only insert newlines.
        None is the most compact representation.

        If specified, separators should be an (item_separator,
        key_separator) tuple.  The default is (', ', ': ') if *indent* is
        ``None`` and (',', ': ') otherwise.  To get the most compact JSON
        representation, you should specify (',', ':') to eliminate
        whitespace.

        If specified, default is a function that gets called for objects
        that can't otherwise be serialized.  It should return a JSON
        encodable version of the object or raise a ``TypeError``.

        """

        self.skipkeys = skipkeys
        self.ensure_ascii = ensure_ascii
        self.check_circular = check_circular
        self.allow_nan = allow_nan
        self.sort_keys = sort_keys
        self.indent = indent
        if separators is not None:
            self.item_separator, self.key_separator = separators
        elif indent is not None:
            self.item_separator = ','
        if default is not None:
            self.default = default

    def default(self, o):
        """Implement this method in a subclass such that it returns
        a serializable object for ``o``, or calls the base implementation
        (to raise a ``TypeError``).

        For example, to support arbitrary iterators, you could
        implement default like this::

            def default(self, o):
                try:
                    iterable = iter(o)
                except TypeError:
                    pass
                else:
                    return list(iterable)
                # Let the base class default method raise the TypeError
                return super().default(o)

        """
        raise TypeError(f'Object of type {o.__class__.__name__} '
                        f'is not JSON serializable')

    def encode(self, o):
        """Return a JSON string representation of a Python data structure.

        >>> from json.encoder import JSONEncoder
        >>> JSONEncoder().encode({"foo": ["bar", "baz"]})
        '{"foo": ["bar", "baz"]}'

        """
        # This is for extremely simple cases and benchmarks.
        if isinstance(o, str):
            if self.ensure_ascii:
                return encode_basestring_ascii(o)
            else:
                return encode_basestring(o)
        text = native_text(self, o)
        if text is not None:
            return text
        if type(self).iterencode is not JSONEncoder.iterencode:
            chunks = self.iterencode(o, _one_shot=True)
            if not isinstance(chunks, (list, tuple)):
                chunks = list(chunks)
            return ''.join(chunks)
        indent = self.indent
        if indent is not None and not isinstance(indent, str):
            indent = ' ' * indent
        chunks = []
        _TextEncoder(self, indent, chunks.append).write(o, 0)
        return ''.join(chunks)

    def iterencode(self, o, _one_shot=False):
        """Encode the given object and yield each string
        representation as available.

        For example::

            for chunk in JSONEncoder().iterencode(bigobject):
                mysocket.write(chunk)

        """
        if self.check_circular:
            markers = {}
        else:
            markers = None
        if self.ensure_ascii:
            _encoder = encode_basestring_ascii
        else:
            _encoder = encode_basestring

        def floatstr(o, allow_nan=self.allow_nan):
            return _float_text(o, allow_nan)

        if self.indent is None or isinstance(self.indent, str):
            indent = self.indent
        else:
            indent = ' ' * self.indent
        _iterencode = _make_iterencode(
            markers, self.default, _encoder, indent, floatstr,
            self.key_separator, self.item_separator, self.sort_keys,
            self.skipkeys, _one_shot)
        return _iterencode(o, 0)

def _make_iterencode(markers, _default, _encoder, _indent, _floatstr,
        _key_separator, _item_separator, _sort_keys, _skipkeys, _one_shot,
    ):

    def _iterencode_list(lst, _current_indent_level):
        if not lst:
            yield '[]'
            return
        if markers is not None:
            markerid = id(lst)
            if markerid in markers:
                raise ValueError("Circular reference detected")
            markers[markerid] = lst
        buf = '['
        if _indent is not None:
            _current_indent_level += 1
            newline_indent = '\n' + _indent * _current_indent_level
            separator = _item_separator + newline_indent
            buf += newline_indent
        else:
            newline_indent = None
            separator = _item_separator
        for i, value in enumerate(lst):
            if i:
                buf = separator
            try:
                if isinstance(value, str):
                    yield buf + _encoder(value)
                elif value is None:
                    yield buf + 'null'
                elif value is True:
                    yield buf + 'true'
                elif value is False:
                    yield buf + 'false'
                elif isinstance(value, int):
                    # Subclasses of int/float may override __repr__, but we still
                    # want to encode them as integers/floats in JSON. One example
                    # within the standard library is IntEnum.
                    yield buf + int.__repr__(value)
                elif isinstance(value, float):
                    # see comment above for int
                    yield buf + _floatstr(value)
                else:
                    yield buf
                    if isinstance(value, (list, tuple)):
                        chunks = _iterencode_list(value, _current_indent_level)
                    elif isinstance(value, _DICT_TYPES):
                        chunks = _iterencode_dict(value, _current_indent_level)
                    else:
                        chunks = _iterencode(value, _current_indent_level)
                    yield from chunks
            except GeneratorExit:
                raise
            except BaseException as exc:
                exc.add_note(f'when serializing {type(lst).__name__} item {i}')
                raise
        if newline_indent is not None:
            _current_indent_level -= 1
            yield '\n' + _indent * _current_indent_level
        yield ']'
        if markers is not None:
            del markers[markerid]

    def _iterencode_dict(dct, _current_indent_level):
        if not dct:
            yield '{}'
            return
        if markers is not None:
            markerid = id(dct)
            if markerid in markers:
                raise ValueError("Circular reference detected")
            markers[markerid] = dct
        yield '{'
        if _indent is not None:
            _current_indent_level += 1
            newline_indent = '\n' + _indent * _current_indent_level
            item_separator = _item_separator + newline_indent
        else:
            newline_indent = None
            item_separator = _item_separator
        first = True
        if _sort_keys:
            items = sorted(dct.items())
        else:
            items = dct.items()
        for key, value in items:
            if isinstance(key, str):
                pass
            # JavaScript is weakly typed for these, so it makes sense to
            # also allow them.  Many encoders seem to do something like this.
            elif isinstance(key, float):
                # see comment for int/float in _make_iterencode
                key = _floatstr(key)
            elif key is True:
                key = 'true'
            elif key is False:
                key = 'false'
            elif key is None:
                key = 'null'
            elif isinstance(key, int):
                # see comment for int/float in _make_iterencode
                key = int.__repr__(key)
            elif _skipkeys:
                continue
            else:
                raise TypeError(f'keys must be str, int, float, bool or None, '
                                f'not {key.__class__.__name__}')
            if first:
                first = False
                if newline_indent is not None:
                    yield newline_indent
            else:
                yield item_separator
            yield _encoder(key)
            yield _key_separator
            try:
                if isinstance(value, str):
                    yield _encoder(value)
                elif value is None:
                    yield 'null'
                elif value is True:
                    yield 'true'
                elif value is False:
                    yield 'false'
                elif isinstance(value, int):
                    # see comment for int/float in _make_iterencode
                    yield int.__repr__(value)
                elif isinstance(value, float):
                    # see comment for int/float in _make_iterencode
                    yield _floatstr(value)
                else:
                    if isinstance(value, (list, tuple)):
                        chunks = _iterencode_list(value, _current_indent_level)
                    elif isinstance(value, _DICT_TYPES):
                        chunks = _iterencode_dict(value, _current_indent_level)
                    else:
                        chunks = _iterencode(value, _current_indent_level)
                    yield from chunks
            except GeneratorExit:
                raise
            except BaseException as exc:
                exc.add_note(f'when serializing {type(dct).__name__} item {key!r}')
                raise
        if not first and newline_indent is not None:
            _current_indent_level -= 1
            yield '\n' + _indent * _current_indent_level
        yield '}'
        if markers is not None:
            del markers[markerid]

    def _iterencode(o, _current_indent_level):
        if isinstance(o, str):
            yield _encoder(o)
        elif o is None:
            yield 'null'
        elif o is True:
            yield 'true'
        elif o is False:
            yield 'false'
        elif isinstance(o, int):
            # see comment for int/float in _make_iterencode
            yield int.__repr__(o)
        elif isinstance(o, float):
            # see comment for int/float in _make_iterencode
            yield _floatstr(o)
        elif isinstance(o, (list, tuple)):
            yield from _iterencode_list(o, _current_indent_level)
        elif isinstance(o, _DICT_TYPES):
            yield from _iterencode_dict(o, _current_indent_level)
        else:
            if markers is not None:
                markerid = id(o)
                if markerid in markers:
                    raise ValueError("Circular reference detected")
                markers[markerid] = o
            newobj = _default(o)
            try:
                yield from _iterencode(newobj, _current_indent_level)
            except GeneratorExit:
                raise
            except BaseException as exc:
                exc.add_note(f'when serializing {type(o).__name__} object')
                raise
            if markers is not None:
                del markers[markerid]

    def _iterencode_once(o, _current_indent_level):
        nonlocal _iterencode, _iterencode_dict, _iterencode_list
        try:
            yield from _iterencode(o, _current_indent_level)
        finally:
            # Break reference cycles due to mutually recursive closures:
            del _iterencode, _iterencode_dict, _iterencode_list

    return _iterencode_once
