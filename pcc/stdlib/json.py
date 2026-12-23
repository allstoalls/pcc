"""pcc.stdlib.json — minimal, self-contained JSON encoder/decoder.

No dependencies beyond the pcc-native list / dict / str / int / float
/ bool / None primitives. Covers the subset pcc.py actually needs.
"""
from __future__ import annotations

import sys
from pcc.extern import c_int64, c_obj, extern

_try_dumps_default = extern("pcc_json_try_dumps_default", (c_obj, c_int64, c_obj, c_obj, c_obj), c_obj)


_INF = float("inf")


class JSONDecodeError(ValueError):
    def __init__(self, msg: str, doc: str, pos: int) -> None:
        super().__init__(f"{msg} at pos {pos}")
        self.msg = msg
        self.doc = doc
        self.pos = pos


def _indent_text(indent) -> str:
    """CPython accepts an int (that many spaces) or a literal string."""
    if indent is None:
        return ""
    if isinstance(indent, str):
        return indent
    if indent <= 0:
        return ""
    return " " * indent


def dumps(
    obj,
    indent=None,
    sort_keys=False,
    separators=None,
    ensure_ascii=True,
    allow_nan=True,
) -> str:
    """Serialize ``obj``, matching CPython's spacing.

    The provider previously ignored ``indent`` entirely and always emitted
    the compact form, so none of ``dumps(o)``, ``dumps(o, indent=2)`` or
    ``dumps(o, sort_keys=True)`` produced CPython's bytes: the default gained
    `{"a": 1}` versus `{"a":1}`, and an `indent=2` request came back on one
    line.  Anything that writes JSON for later byte comparison -- the runtime
    archive provenance manifests, build receipts, benchmark reports -- would
    therefore differ depending on whether host pcc or pcc1 wrote it.

    ``separators`` is honoured rather than accepted and dropped; every call in
    this tree passes ``(",", ":")`` for the compact form, and CPython's own
    defaults are ``(", ", ": ")`` without ``indent`` and ``(",", ": ")`` with
    it.
    """
    if separators is not None:
        item_sep, key_sep = separators
    elif indent is None:
        item_sep = ", "
        key_sep = ": "
    else:
        item_sep = ","
        key_sep = ": "
    pad = _indent_text(indent)
    newline = indent is not None
    # The runtime capability is unavailable under interpreted CPython. The
    # original provider remains the authority for all other option values.
    if (indent is None and separators is None and ensure_ascii is True
            and allow_nan is True and (sort_keys is True or sort_keys is False)
            and sys.implementation.name == "pcc"
            and (type(obj) is dict or type(obj) is list or type(obj) is tuple)
            and bool(obj)):
        result = _try_dumps_default(obj, 1 if sort_keys is True else 0, _encode, _key_text, _encode_str)
        if result is not None:
            return result
    buf: list[str] = []
    _encode(
        obj, buf, pad, 0, sort_keys, item_sep, key_sep, newline,
        ensure_ascii, allow_nan,
    )
    return "".join(buf)


def dump(
    obj,
    fp,
    indent=None,
    sort_keys=False,
    separators=None,
    ensure_ascii=True,
    allow_nan=True,
) -> None:
    """``json.dump`` over any writable file object.

    ``pcc/`` calls this in ten places and ``load`` in thirteen; the provider
    defined neither, so binding these names to it at codegen time needed both
    before a compile could resolve them.
    """
    fp.write(
        dumps(
            obj,
            indent=indent,
            sort_keys=sort_keys,
            separators=separators,
            ensure_ascii=ensure_ascii,
            allow_nan=allow_nan,
        )
    )


def load(fp):
    """``json.load`` over any readable file object."""
    return loads(fp.read())


def detect_encoding(b):
    """CPython's encoding detection for JSON bytes (RFC 8259 / RFC 4627)."""
    if b.startswith(b"\x00\x00\xfe\xff") or b.startswith(b"\xff\xfe\x00\x00"):
        return "utf-32"
    if b.startswith(b"\xfe\xff") or b.startswith(b"\xff\xfe"):
        return "utf-16"
    if b.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if len(b) >= 4:
        if not b[0]:
            return "utf-16-be" if b[1] else "utf-32-be"
        if not b[1]:
            return "utf-16-le" if b[2] or b[3] else "utf-32-le"
    elif len(b) == 2:
        if not b[0]:
            return "utf-16-be"
        if not b[1]:
            return "utf-16-le"
    return "utf-8"


def loads(s, object_pairs_hook=None):
    # The decoder is typed for str; bytes must be decoded first, as in CPython.
    if isinstance(s, str):
        if s.startswith("﻿"):
            raise JSONDecodeError("Unexpected UTF-8 BOM (decode using utf-8-sig)", s, 0)
        return _loads_str(s, object_pairs_hook)
    if not isinstance(s, (bytes, bytearray)):
        raise TypeError("the JSON object must be str, bytes or bytearray, not "
                        + type(s).__name__)
    data = bytes(s)
    encoding = detect_encoding(data)
    if encoding == "utf-8-sig":
        text = data[3:].decode("utf-8", "surrogatepass")
    else:
        text = data.decode(encoding, "surrogatepass")
    return _loads_str(text, object_pairs_hook)


def _loads_str(s: str, object_pairs_hook=None):
    dec = _Decoder(s)
    dec.object_pairs_hook = object_pairs_hook
    val = dec.parse_value()
    dec.skip_ws()
    if dec.pos != len(s):
        raise JSONDecodeError("extra data", s, dec.pos)
    return val


# ---------- encoder ----------

def _float_text(value, allow_nan) -> str:
    """CPython's json spells the three non-finite floats differently to repr."""
    if value != value:
        text = "NaN"
    elif value == _INF:
        text = "Infinity"
    elif value == -_INF:
        text = "-Infinity"
    else:
        # A subclass's own __repr__ does not count.
        return float.__repr__(value)
    if not allow_nan:
        raise ValueError("Out of range float values are not JSON compliant")
    return text


def _encode(
    obj, buf, pad, depth, sort_keys, item_sep, key_sep, newline,
    ensure_ascii, allow_nan,
) -> None:
    if obj is None:
        buf.append("null")
    elif obj is True:
        buf.append("true")
    elif obj is False:
        buf.append("false")
    elif isinstance(obj, int):
        buf.append(str(obj) if type(obj) is int else int.__repr__(obj))
    elif isinstance(obj, float):
        buf.append(_float_text(obj, allow_nan))
    elif isinstance(obj, str):
        _encode_str(obj, buf, ensure_ascii)
    elif isinstance(obj, (list, tuple)):
        _encode_array(
            obj, buf, pad, depth, sort_keys, item_sep, key_sep, newline,
            ensure_ascii, allow_nan,
        )
    elif isinstance(obj, dict):
        _encode_object(
            obj, buf, pad, depth, sort_keys, item_sep, key_sep, newline,
            ensure_ascii, allow_nan,
        )
    else:
        raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _encode_str(s, buf, ensure_ascii=True) -> None:
    # Characters 0x20..0x7E other than '"' and '\\' are emitted unchanged in
    # both ensure_ascii modes, so such a string is appended whole instead of
    # one character at a time.  isprintable() alone is not enough: CPython
    # also accepts printable non-ASCII characters.
    if s.isascii() and s.isprintable() and '"' not in s and "\\" not in s:
        buf.append('"')
        buf.append(s)
        buf.append('"')
        return
    buf.append('"')
    for c in s:
        if c == '"':
            buf.append('\\"')
        elif c == "\\":
            buf.append("\\\\")
        elif c == "\b":
            buf.append("\\b")
        elif c == "\f":
            buf.append("\\f")
        elif c == "\n":
            buf.append("\\n")
        elif c == "\r":
            buf.append("\\r")
        elif c == "\t":
            buf.append("\\t")
        elif ord(c) < 0x20:
            buf.append("\\u{:04x}".format(ord(c)))
        elif ensure_ascii and ord(c) > 0x7E:
            # CPython escapes every non-ASCII code point by default, and
            # spells anything above the BMP as a UTF-16 surrogate pair.  The
            # provider emitted them raw, i.e. it behaved as
            # ``ensure_ascii=False`` no matter what the caller asked for.
            point = ord(c)
            if point > 0xFFFF:
                point = point - 0x10000
                buf.append("\\u{:04x}".format(0xD800 + (point >> 10)))
                buf.append("\\u{:04x}".format(0xDC00 + (point & 0x3FF)))
            else:
                buf.append("\\u{:04x}".format(point))
        else:
            buf.append(c)
    buf.append('"')


def _encode_array(
    arr, buf, pad, depth, sort_keys, item_sep, key_sep, newline,
    ensure_ascii, allow_nan,
) -> None:
    if not arr:
        buf.append("[]")
        return
    buf.append("[")
    # The indentation text exists only when there is a newline to follow.
    inner = ""
    if newline:
        inner = "\n" + pad * (depth + 1)
    for i, item in enumerate(arr):
        if i > 0:
            buf.append(item_sep)
        if newline:
            buf.append(inner)
        _encode(
            item, buf, pad, depth + 1, sort_keys, item_sep, key_sep, newline,
            ensure_ascii, allow_nan,
        )
    if newline:
        buf.append("\n" + pad * depth)
    buf.append("]")


def _key_text(key, allow_nan) -> str:
    """A key's JSON text, converted as CPython's encoder converts it."""
    if isinstance(key, str):
        return key
    if isinstance(key, float):
        return _float_text(key, allow_nan)
    if key is True:
        return "true"
    if key is False:
        return "false"
    if key is None:
        return "null"
    if isinstance(key, int):
        return str(int(key))
    raise TypeError(
        f"keys must be str, int, float, bool or None, not {type(key).__name__}"
    )


def _encode_object(
    obj, buf, pad, depth, sort_keys, item_sep, key_sep, newline,
    ensure_ascii, allow_nan,
) -> None:
    if not obj:
        buf.append("{}")
        return
    buf.append("{")
    # The indentation text exists only when there is a newline to follow.
    inner = ""
    if newline:
        inner = "\n" + pad * (depth + 1)
    # Items, sorted by key when asked, as CPython's encoder walks them: each
    # value comes with its key instead of a second lookup.
    items = sorted(obj.items()) if sort_keys else list(obj.items())
    first = True
    for key, value in items:
        if first:
            first = False
        else:
            buf.append(item_sep)
        if newline:
            buf.append(inner)
        _encode_str(_key_text(key, allow_nan), buf, ensure_ascii)
        buf.append(key_sep)
        _encode(
            value, buf, pad, depth + 1, sort_keys, item_sep, key_sep, newline,
            ensure_ascii, allow_nan,
        )
    if newline:
        buf.append("\n" + pad * depth)
    buf.append("}")


# ---------- decoder ----------

class _Decoder:
    """Recursive-descent decoder; ``pos`` is the only state between calls.

    Each method keeps the text and its position in locals and stores
    ``pos`` back only when it hands over to another method, returns or
    raises: in compiled code an instance attribute access costs several
    times a local one, and a per-character ``self.pos`` update was most of
    this decoder's time.
    """

    def __init__(self, s: str) -> None:
        self.s = s
        self.pos = 0
        self.object_pairs_hook = None

    def skip_ws(self) -> None:
        s = self.s
        n = len(s)
        pos = self.pos
        while pos < n and s[pos] in " \t\n\r":
            pos += 1
        self.pos = pos

    def parse_value(self):
        s = self.s
        n = len(s)
        pos = self.pos
        while pos < n and s[pos] in " \t\n\r":
            pos += 1
        self.pos = pos
        if pos >= n:
            raise JSONDecodeError("unexpected EOF", s, pos)
        ch = s[pos]
        if ch == '"':
            return self._parse_string()
        if ch == "{":
            return self._parse_object()
        if ch == "[":
            return self._parse_array()
        if ch == "t" and s.startswith("true", pos):
            self.pos = pos + 4
            return True
        if ch == "f" and s.startswith("false", pos):
            self.pos = pos + 5
            return False
        if ch == "n" and s.startswith("null", pos):
            self.pos = pos + 4
            return None
        # The encoder spells non-finite floats like CPython (allow_nan), and
        # CPython's decoder reads them back by default.
        if ch == "N" and s.startswith("NaN", pos):
            self.pos = pos + 3
            return float("nan")
        if ch == "I" and s.startswith("Infinity", pos):
            self.pos = pos + 8
            return _INF
        if ch == "-" and s.startswith("-Infinity", pos):
            self.pos = pos + 9
            return -_INF
        return self._parse_number()

    def _parse_string(self) -> str:
        s = self.s
        n = len(s)
        pos = self.pos
        if pos >= n or s[pos] != '"':
            raise JSONDecodeError("expected string", s, pos)
        pos += 1
        # Without a backslash before the closing quote the value is one slice.
        end = s.find('"', pos)
        if end >= 0 and s.find("\\", pos, end) < 0:
            self.pos = end + 1
            return s[pos:end]
        out: list[str] = []
        while pos < n:
            ch = s[pos]
            if ch == '"':
                self.pos = pos + 1
                return "".join(out)
            if ch == "\\":
                pos += 1
                if pos >= n:
                    self.pos = pos
                    raise JSONDecodeError(
                        "bad escape", s, pos,
                    )
                esc = s[pos]
                pos += 1
                if esc == '"':
                    out.append('"')
                elif esc == "\\":
                    out.append("\\")
                elif esc == "/":
                    out.append("/")
                elif esc == "b":
                    out.append("\b")
                elif esc == "f":
                    out.append("\f")
                elif esc == "n":
                    out.append("\n")
                elif esc == "r":
                    out.append("\r")
                elif esc == "t":
                    out.append("\t")
                elif esc == "u":
                    hex4 = s[pos:pos + 4]
                    pos += 4
                    self.pos = pos
                    point = int(hex4, 16)
                    # Like CPython, an escaped UTF-16 surrogate pair spells one
                    # code point above the BMP; a lone surrogate stays itself.
                    if (
                        0xD800 <= point <= 0xDBFF
                        and s[pos:pos + 2] == "\\u"
                    ):
                        low = int(s[pos + 2:pos + 6], 16)
                        if 0xDC00 <= low <= 0xDFFF:
                            point = 0x10000 + ((point - 0xD800) << 10) + (low - 0xDC00)
                            pos += 6
                    out.append(chr(point))
                else:
                    self.pos = pos
                    raise JSONDecodeError(
                        f"bad escape \\{esc}", s, pos,
                    )
            else:
                out.append(ch)
                pos += 1
        self.pos = pos
        raise JSONDecodeError("unterminated string", s, pos)

    def _parse_number(self):
        s = self.s
        n = len(s)
        start = self.pos
        pos = start
        if s[pos] == "-":
            pos += 1
        while pos < n and s[pos].isdigit():
            pos += 1
        is_float = False
        if pos < n and s[pos] == ".":
            is_float = True
            pos += 1
            while pos < n and s[pos].isdigit():
                pos += 1
        if pos < n and s[pos] in "eE":
            is_float = True
            pos += 1
            if pos < n and s[pos] in "+-":
                pos += 1
            while pos < n and s[pos].isdigit():
                pos += 1
        self.pos = pos
        tok = s[start:pos]
        if not tok or tok == "-":
            raise JSONDecodeError("bad number", s, start)
        if is_float:
            return float(tok)
        return int(tok)

    def _parse_array(self) -> list:
        s = self.s
        n = len(s)
        pos = self.pos
        assert s[pos] == "["
        pos += 1
        out: list = []
        while pos < n and s[pos] in " \t\n\r":
            pos += 1
        if pos < n and s[pos] == "]":
            self.pos = pos + 1
            return out
        while True:
            self.pos = pos
            out.append(self.parse_value())
            pos = self.pos
            while pos < n and s[pos] in " \t\n\r":
                pos += 1
            if pos < n and s[pos] == ",":
                pos += 1
                continue
            self.pos = pos
            if pos < n and s[pos] == "]":
                self.pos = pos + 1
                return out
            raise JSONDecodeError("bad array", s, pos)

    def _finish_object(self, pairs):
        """``object_pairs_hook`` sees document order, including duplicates."""
        hook = self.object_pairs_hook
        if hook is not None:
            return hook(pairs)
        out: dict = {}
        for key, value in pairs:
            out[key] = value
        return out

    def _parse_object(self):
        s = self.s
        n = len(s)
        pos = self.pos
        assert s[pos] == "{"
        pos += 1
        if self.object_pairs_hook is None:
            # Ordinary objects have no callback observing intermediate
            # pairs. Preserve first-insertion order and overwrite duplicates
            # directly, without a pair list and one tuple per member.
            out: dict = {}
            while pos < n and s[pos] in " \t\n\r":
                pos += 1
            if pos < n and s[pos] == "}":
                self.pos = pos + 1
                return out
            while True:
                while pos < n and s[pos] in " \t\n\r":
                    pos += 1
                self.pos = pos
                key = self._parse_string()
                pos = self.pos
                while pos < n and s[pos] in " \t\n\r":
                    pos += 1
                self.pos = pos
                if pos >= n or s[pos] != ":":
                    raise JSONDecodeError("missing :", s, pos)
                self.pos = pos + 1
                out[key] = self.parse_value()
                pos = self.pos
                while pos < n and s[pos] in " \t\n\r":
                    pos += 1
                if pos < n and s[pos] == ",":
                    pos += 1
                    continue
                self.pos = pos
                if pos < n and s[pos] == "}":
                    self.pos = pos + 1
                    return out
                raise JSONDecodeError("bad object", s, pos)
        pairs: list = []
        while pos < n and s[pos] in " \t\n\r":
            pos += 1
        if pos < n and s[pos] == "}":
            self.pos = pos + 1
            return self._finish_object(pairs)
        while True:
            while pos < n and s[pos] in " \t\n\r":
                pos += 1
            self.pos = pos
            key = self._parse_string()
            pos = self.pos
            while pos < n and s[pos] in " \t\n\r":
                pos += 1
            self.pos = pos
            if pos >= n or s[pos] != ":":
                raise JSONDecodeError("missing :", s, pos)
            self.pos = pos + 1
            pairs.append((key, self.parse_value()))
            pos = self.pos
            while pos < n and s[pos] in " \t\n\r":
                pos += 1
            if pos < n and s[pos] == ",":
                pos += 1
                continue
            self.pos = pos
            if pos < n and s[pos] == "}":
                self.pos = pos + 1
                return self._finish_object(pairs)
            raise JSONDecodeError("bad object", s, pos)
