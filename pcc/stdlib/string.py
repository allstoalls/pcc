"""ASCII constants, word capitalization and dollar templates for native code."""
from __future__ import annotations

ascii_lowercase: str = "abcdefghijklmnopqrstuvwxyz"
ascii_uppercase: str = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
ascii_letters: str = ascii_lowercase + ascii_uppercase
digits: str = "0123456789"
hexdigits: str = "0123456789abcdefABCDEF"
octdigits: str = "01234567"
punctuation: str = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"
whitespace: str = " \t\n\r\x0b\x0c"
printable: str = digits + ascii_letters + punctuation + whitespace


def capwords(s, sep=None):
    return (sep or " ").join(word.capitalize() for word in s.split(sep))


# Never written to, and only consulted for keys absent from the keywords.
_empty_mapping = {}


class Template:
    """Default string.Template syntax with ASCII identifiers."""

    delimiter = "$"

    def __init__(self, template: str) -> None:
        self.template = template

    def substitute(self, mapping=_empty_mapping, /, **kws):
        return self._convert(mapping, kws, False)

    def safe_substitute(self, mapping=_empty_mapping, /, **kws):
        return self._convert(mapping, kws, True)

    def _convert(self, mapping, kws, safe):
        if not self.delimiter:
            raise ValueError("empty template delimiter")
        text = self.template
        out = []
        pos = 0
        while pos < len(text):
            start = text.find(self.delimiter, pos)
            if start < 0:
                out.append(text[pos:])
                break
            out.append(text[pos:start])
            pos = start + len(self.delimiter)
            if text.startswith(self.delimiter, pos):
                out.append(self.delimiter)
                pos += len(self.delimiter)
                continue
            braced = pos < len(text) and text[pos] == "{"
            first = pos + 1 if braced else pos
            end = first
            while end < len(text):
                ch = text[end]
                if ch != "_" and ch not in ascii_letters and not (end > first and ch in digits):
                    break
                end += 1
            if end == first or (braced and (end == len(text) or text[end] != "}")):
                if safe:
                    out.append(self.delimiter)
                    continue
                lines = text[:pos].splitlines(True)
                raise ValueError("Invalid placeholder in string: line " + str(len(lines))
                                 + ", col " + str(len(lines[-1])))
            name = text[first:end]
            pos = end + 1 if braced else end
            try:
                value = kws[name] if name in kws else mapping[name]
                out.append(str(value))
            except KeyError:
                if not safe:
                    raise
                out.append(text[start:pos])
        return "".join(out)
