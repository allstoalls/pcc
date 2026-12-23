"""ASCII constants, word capitalization, dollar templates and Formatter for native code."""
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


def _field_number(text):
    """The number ``text`` spells in digits, or -1."""
    if not text:
        return -1
    number = 0
    for char in text:
        if char < "0" or char > "9":
            return -1
        number = number * 10 + ord(char) - 48
    return number


def _formatter_parser(text):
    """The parts of a format string, as ``_string.formatter_parser`` gives
    them: (literal text, field name, format spec, conversion)."""
    parts = []
    size = len(text)
    index = 0
    while index < size:
        start = index
        char = ""
        markup = False
        while index < size:
            char = text[index]
            index += 1
            if char == "{" or char == "}":
                markup = True
                break
        at_end = index >= size
        stop = index
        if markup:
            if char == "}" and (at_end or text[index] != "}"):
                raise ValueError("Single '}' encountered in format string")
            if at_end:
                raise ValueError("Single '{' encountered in format string")
            if text[index] == char:
                # A doubled brace is one brace of the text.
                index += 1
                markup = False
            else:
                stop -= 1
        literal = text[start:stop]
        if not markup:
            parts.append((literal, None, None, None))
            continue
        name_start = index
        char = ""
        while index < size:
            char = text[index]
            index += 1
            if char == "{":
                raise ValueError("unexpected '{' in field name")
            if char == "[":
                while index < size and text[index] != "]":
                    index += 1
                continue
            if char == "}" or char == ":" or char == "!":
                break
        name = text[name_start:index - 1]
        conversion = None
        spec = ""
        if char == "!" or char == ":":
            closed = False
            if char == "!":
                if index >= size:
                    raise ValueError("end of string while looking for conversion specifier")
                conversion = text[index]
                index += 1
                if index < size:
                    char = text[index]
                    index += 1
                    if char == "}":
                        closed = True
                    elif char != ":":
                        raise ValueError("expected ':' after conversion specifier")
            if not closed:
                spec_start = index
                depth = 1
                while index < size and depth:
                    char = text[index]
                    index += 1
                    if char == "{":
                        depth += 1
                    elif char == "}":
                        depth -= 1
                if depth:
                    raise ValueError("unmatched '{' in format spec")
                spec = text[spec_start:index - 1]
        elif char != "}":
            raise ValueError("expected '}' before end of string")
        parts.append((literal, name, spec, conversion))
    return iter(parts)


def _formatter_field_name_split(name):
    """A field name as ``_string.formatter_field_name_split`` gives it: its
    first part, and (is attribute, key) for each part after it."""
    size = len(name)
    index = 0
    while index < size and name[index] != "." and name[index] != "[":
        index += 1
    first = name[:index]
    number = _field_number(first)
    rest = []
    while index < size:
        char = name[index]
        index += 1
        start = index
        if char == ".":
            while index < size and name[index] != "." and name[index] != "[":
                index += 1
            key = name[start:index]
            if not key:
                raise ValueError("Empty attribute in format string")
            rest.append((True, key))
        elif char == "[":
            while index < size and name[index] != "]":
                index += 1
            if index >= size:
                raise ValueError("Missing ']' in format string")
            key = name[start:index]
            index += 1
            if not key:
                raise ValueError("Empty attribute in format string")
            item = _field_number(key)
            rest.append((False, key if item < 0 else item))
        else:
            raise ValueError("Only '.' or '[' may follow ']' in format field specifier")
    return (first if number < 0 else number), iter(rest)


class Formatter:
    """The machinery of ``str.format`` as methods a subclass can replace."""

    def format(self, format_string, /, *args, **kwargs):
        return self.vformat(format_string, args, kwargs)

    def vformat(self, format_string, args, kwargs):
        used_args = set()
        result, _ = self._vformat(format_string, args, kwargs, used_args, 2)
        self.check_unused_args(used_args, args, kwargs)
        return result

    def _vformat(self, format_string, args, kwargs, used_args, recursion_depth, auto_arg_index=0):
        if recursion_depth < 0:
            raise ValueError("Max string recursion exceeded")
        result = []
        for literal_text, field_name, format_spec, conversion in self.parse(format_string):
            if literal_text:
                result.append(literal_text)
            if field_name is not None:
                field_first, _ = _formatter_field_name_split(field_name)
                if field_first == "":
                    if auto_arg_index is False:
                        raise ValueError(
                            "cannot switch from manual field specification to automatic field numbering")
                    field_name = str(auto_arg_index) + field_name
                    auto_arg_index += 1
                elif isinstance(field_first, int):
                    if auto_arg_index:
                        raise ValueError(
                            "cannot switch from automatic field numbering to manual field specification")
                    # Automatic numbering after this is an error.
                    auto_arg_index = False
                obj, arg_used = self.get_field(field_name, args, kwargs)
                used_args.add(arg_used)
                obj = self.convert_field(obj, conversion)
                format_spec, auto_arg_index = self._vformat(
                    format_spec, args, kwargs, used_args, recursion_depth - 1, auto_arg_index=auto_arg_index)
                result.append(self.format_field(obj, format_spec))
        return "".join(result), auto_arg_index

    def get_value(self, key, args, kwargs):
        if isinstance(key, int):
            return args[key]
        return kwargs[key]

    def check_unused_args(self, used_args, args, kwargs):
        pass

    def format_field(self, value, format_spec):
        return format(value, format_spec)

    def convert_field(self, value, conversion):
        if conversion is None:
            return value
        if conversion == "s":
            return str(value)
        if conversion == "r":
            return repr(value)
        if conversion == "a":
            return ascii(value)
        raise ValueError("Unknown conversion specifier {0!s}".format(conversion))

    def parse(self, format_string):
        return _formatter_parser(format_string)

    def get_field(self, field_name, args, kwargs):
        first, rest = _formatter_field_name_split(field_name)
        obj = self.get_value(first, args, kwargs)
        for is_attr, key in rest:
            if is_attr:
                obj = getattr(obj, key)
            else:
                obj = obj[key]
        return obj, first
