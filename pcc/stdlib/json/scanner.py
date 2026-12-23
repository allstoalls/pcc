"""JSON token scanner
"""

__all__ = ['make_scanner']


def _number_end(string, idx):
    """Where the JSON number at ``idx`` ends, and whether it is an integer.

    The end is ``idx`` when there is no number there.
    """
    end = idx
    size = len(string)
    if end < size and string[end] == '-':
        end += 1
    if end < size and string[end] == '0':
        end += 1
    else:
        start = end
        while end < size and '0' <= string[end] <= '9':
            end += 1
        if end == start:
            return idx, True
    integer = True
    if end + 1 < size and string[end] == '.' and '0' <= string[end + 1] <= '9':
        integer = False
        end += 2
        while end < size and '0' <= string[end] <= '9':
            end += 1
    if end < size and (string[end] == 'e' or string[end] == 'E'):
        digits = end + 1
        if digits < size and (string[digits] == '-' or string[digits] == '+'):
            digits += 1
        if digits < size and '0' <= string[digits] <= '9':
            integer = False
            end = digits + 1
            while end < size and '0' <= string[end] <= '9':
                end += 1
    return end, integer


def make_scanner(context):
    parse_object = context.parse_object
    parse_array = context.parse_array
    parse_string = context.parse_string
    strict = bool(context.strict)
    parse_float = context.parse_float
    parse_int = context.parse_int
    parse_constant = context.parse_constant
    object_hook = context.object_hook
    object_pairs_hook = context.object_pairs_hook
    array_hook = context.array_hook
    memo = context.memo

    def _scan_once(string, idx):
        try:
            nextchar = string[idx]
        except IndexError:
            raise StopIteration(idx) from None

        if nextchar == '"':
            return parse_string(string, idx + 1, strict)
        elif nextchar == '{':
            return parse_object((string, idx + 1), strict,
                _scan_once, object_hook, object_pairs_hook, memo)
        elif nextchar == '[':
            return parse_array((string, idx + 1), _scan_once, array_hook)
        elif nextchar == 'n' and string[idx:idx + 4] == 'null':
            return None, idx + 4
        elif nextchar == 't' and string[idx:idx + 4] == 'true':
            return True, idx + 4
        elif nextchar == 'f' and string[idx:idx + 5] == 'false':
            return False, idx + 5

        end, integer = _number_end(string, idx)
        if end != idx:
            if integer:
                return parse_int(string[idx:end]), end
            return parse_float(string[idx:end]), end
        elif nextchar == 'N' and string[idx:idx + 3] == 'NaN':
            return parse_constant('NaN'), idx + 3
        elif nextchar == 'I' and string[idx:idx + 8] == 'Infinity':
            return parse_constant('Infinity'), idx + 8
        elif nextchar == '-' and string[idx:idx + 9] == '-Infinity':
            return parse_constant('-Infinity'), idx + 9
        else:
            raise StopIteration(idx)

    def scan_once(string, idx):
        if idx < 0:
            raise ValueError("idx cannot be negative")
        try:
            return _scan_once(string, idx)
        finally:
            memo.clear()

    return scan_once


# What CPython without its _json accelerator has.
c_make_scanner = None
py_make_scanner = make_scanner
