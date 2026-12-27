"""C++ literals that the C preprocessor has no tokens for: raw strings and digit separators.

N4659 [lex.string], [lex.icon]. Each file is rewritten before its lines are
spliced. A raw string becomes the ordinary string with the same characters, and
a separator the character SEPARATOR, which continues a number and has the
spelling `'` in a string that `#` makes. The preprocessed text has none:
`joined` drops it between two digits, and restores the `'` in other places,
where the number is then invalid.

`#` applied to a raw string gives the spelling of that ordinary string.
"""

import re

SEPARATOR = "\x02"
_NUMBER_RE = re.compile(r"(?<![\w$.\x02])\.?\d(?:[eEpP][+-]|[\w.\x02])*")
_ESCAPES = {ord("\\"): b"\\\\", ord('"'): b'\\"', ord("\n"): b"\\n"}
_RAW_PREFIXES = (b"R", b"LR", b"uR", b"UR", b"u8R")


def _joined_number(match):
    number = match.group()
    if SEPARATOR not in number:
        return number
    digits = "0123456789"
    if number[:2] in ("0x", "0X"):
        digits = "0123456789abcdefABCDEF"
    pieces = number.split(SEPARATOR)
    text = pieces[0]
    for piece in pieces[1:]:
        between = text[-1:] in digits and piece[:1] in digits and text and piece
        text += piece if between else "'" + piece
    return text


def joined(text):
    """Preprocessed text without the separators."""
    return _NUMBER_RE.sub(_joined_number, text) if SEPARATOR in text else text


def _word(byte):
    """Whether this UTF-8 byte continues a name or a number."""
    return 48 <= byte <= 57 or 65 <= byte <= 90 or 97 <= byte <= 122 or byte == 95 or byte >= 128


def _start_of_word(data, end, separated):
    """The start of the name or number that ends before `end`."""
    start = end
    while start > 0 and (_word(data[start - 1]) or data[start - 1] == ord(".")
                         or start - 1 in separated):
        start -= 1
    return start


def _separates(data, index, separated):
    """Whether the `'` at `index` is inside a number."""
    if index + 1 >= len(data) or not _word(data[index + 1]):
        return False
    start = _start_of_word(data, index, separated)
    if start < index and data[start] == ord("."):
        start += 1
    return start < index and 48 <= data[start] <= 57


def _raw_string(data, quote):
    """(the characters, the end) of the raw string whose `"` is at `quote`, or None."""
    opening = data.find(b"(", quote + 1, quote + 18)
    if opening < 0:
        return None
    delimiter = data[quote + 1:opening]
    if any(byte in b' )\\\t\v\f\n"' for byte in delimiter):
        return None
    closing = data.find(b")" + delimiter + b'"', opening + 1)
    if closing < 0:
        raise RuntimeError("owned preprocessor: unterminated raw string")
    return data[opening + 1:closing], closing + len(delimiter) + 2


def _end_of_literal(data, index):
    """The index after the literal whose opening quote is at `index`, at most the end of its line."""
    quote, end = data[index], index + 1
    while end < len(data) and data[end] != ord("\n"):
        if data[end] == ord("\\"):
            end += 2
        elif data[end] == quote:
            return end + 1
        else:
            end += 1
    return min(end, len(data))


def _end_of_comment(data, index):
    """The index after the comment that starts at `index`, or the next index."""
    if data[index + 1:index + 2] == b"*":
        end = data.find(b"*/", index + 2)
        return len(data) if end < 0 else end + 2
    if data[index + 1:index + 2] != b"/":
        return index + 1
    end = data.find(b"\n", index)
    while end > 0 and data[end - 1] == ord("\\"):
        end = data.find(b"\n", end + 1)
    return len(data) if end < 0 else end


def _in_directive(data, index):
    """Whether the logical line that `index` is on is a preprocessing directive."""
    start = data.rfind(b"\n", 0, index)
    while start > 0 and data[start - 1] == ord("\\"):
        start = data.rfind(b"\n", 0, start)
    return data[start + 1:index].lstrip().startswith(b"#")


def _next(data, delimiter, at, end):
    found = data.find(delimiter, at)
    return end if found < 0 else found


def translate(source):
    """The text of one file with its raw strings and digit separators rewritten."""
    if 'R"' not in source and "'" not in source:
        return source
    data = source.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8", "surrogatepass")
    end, index, start = len(data), 0, 0
    pieces, separated = [], set()
    # The next position of each delimiter at or after an earlier index.
    quote = apostrophe = slash = -1
    while index < end:
        if quote < index:
            quote = _next(data, b'"', index, end)
        if apostrophe < index:
            apostrophe = _next(data, b"'", index, end)
        if slash < index:
            slash = _next(data, b"/", index, end)
        index = min(quote, apostrophe, slash)
        if index >= end:
            break
        if index == slash:
            index = _end_of_comment(data, index)
            continue
        if index == apostrophe and _separates(data, index, separated):
            separated.add(index)
            pieces += [data[start:index], SEPARATOR.encode("ascii")]
            index += 1
            start = index
            continue
        if index == quote and data[_start_of_word(data, index, separated):index] in _RAW_PREFIXES:
            raw = _raw_string(data, index)
            if raw is not None:
                text, following = raw
                suffix = following  # `R"(...)"s` stays one token.
                while suffix < end and _word(data[suffix]):
                    suffix += 1
                newline = b"\\\n" if _in_directive(data, index) else b"\n"
                pieces += [data[start:index - 1], b'"', _escaped(text), b'"', data[following:suffix],
                           newline * text.count(b"\n")]  # What follows keeps its line number.
                index = start = suffix
                continue
        index = _end_of_literal(data, index)
    if not pieces:
        return source
    pieces.append(data[start:])
    return b"".join(pieces).decode("utf-8", "surrogatepass")


def _escaped(text):
    pieces, start = [], 0
    for index, byte in enumerate(text):
        escape = _ESCAPES.get(byte)
        if escape is not None:
            pieces += [text[start:index], escape]
            start = index + 1
    pieces.append(text[start:])
    return b"".join(pieces)
