"""Heads, field lines and chunk sizes of HTTP/1.1 messages (RFC 9110, RFC 9112).

The bytes stay where the caller has them. A table of 32-bit numbers receives
where each part starts and how long it is. Every function can be called again
with more bytes after it answered 0, which means that the end is missing.

Errors: -1 the start line, -2 the version, -3 a field name, -4 a field value
or a line without its CR, -5 more fields than the table has room for.
"""
from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_ptr
from pcc.unsafe import load_i8, ptr_add, store_i32

__pcc_freestanding__ = True

# Where the parts of the start line are in the table, and the first field.
FIRST: i64 = 0    # the method, or the reason of a response: start, length
SECOND: i64 = 8   # the target of a request: start, length
VERSION: i64 = 16  # 10 or 11
STATUS: i64 = 20
COUNT: i64 = 24
FIELDS: i64 = 28  # name start, name length, value start, value length


@c_abi_export("pcc_http1_byte")
def _byte(data: c_ptr, at: i64) -> i64:
    return load_i8(data, at) & 255


@c_abi_typed_export("pcc_http_token_character", "i64", ("i64",))
def token_character(c: i64) -> i64:
    lower: i64 = c | 32
    if lower >= 97 and lower <= 122 or c >= 48 and c <= 57:
        return 1
    if c == 33 or c >= 35 and c <= 39 or c == 42 or c == 43 or c == 45 or c == 46 or c >= 94 and c <= 96 or c == 124 or c == 126:
        return 1
    return 0


@c_abi_typed_export("pcc_http_token", "i64", ("ptr", "i64"))
def token(data: c_ptr, size: i64) -> i64:
    """The length of the token at the start."""
    at: i64 = 0
    while at < size and token_character(_byte(data, at)):
        at += 1
    return at


@c_abi_typed_export("pcc_http_field_value", "i64", ("ptr", "i64"))
def field_value(data: c_ptr, size: i64) -> i64:
    """The length of what may stand in a field value, at the start."""
    at: i64 = 0
    while at < size:
        c: i64 = _byte(data, at)
        if c < 32 and c != 9 or c == 127:
            break
        at += 1
    return at


@c_abi_typed_export("pcc_http1_fields", "i64", ("ptr", "i64", "i64", "ptr", "i64"))
def fields(data: c_ptr, size: i64, at: i64, table: c_ptr, room: i64) -> i64:
    """Read field lines from `at` to the empty line after them. Returns where that line ends."""
    count: i64 = 0
    while at < size:
        c: i64 = _byte(data, at)
        if c == 13:
            if at + 1 >= size:
                return 0
            if _byte(data, at + 1) != 10:
                return -4
            store_i32(table, COUNT, count)
            return at + 2
        start: i64 = at
        while at < size and token_character(_byte(data, at)):
            at += 1
        if at >= size:
            return 0
        if at == start or _byte(data, at) != 58:
            return -3
        if count >= room:
            return -5
        slot: i64 = FIELDS + count * 16
        store_i32(table, slot, start)
        store_i32(table, slot + 4, at - start)
        at += 1
        while at < size and (_byte(data, at) == 32 or _byte(data, at) == 9):
            at += 1
        start = at
        last: i64 = at
        while at < size:
            c = _byte(data, at)
            if c < 32 and c != 9 or c == 127:
                break
            at += 1
            if c != 32 and c != 9:
                last = at
        if at + 1 >= size:
            return 0
        if c != 13 or _byte(data, at + 1) != 10:
            return -4
        store_i32(table, slot + 8, start)
        store_i32(table, slot + 12, last - start)
        at += 2
        count += 1
    return 0


@c_abi_export("pcc_http1_version")
def _version(data: c_ptr, at: i64, table: c_ptr) -> i64:
    """Eight bytes as HTTP/1.1."""
    if (_byte(data, at) != 72 or _byte(data, at + 1) != 84 or _byte(data, at + 2) != 84 or _byte(data, at + 3) != 80
            or _byte(data, at + 4) != 47 or _byte(data, at + 5) != 49 or _byte(data, at + 6) != 46):
        return 0
    minor: i64 = _byte(data, at + 7) - 48
    if minor < 0 or minor > 1:
        return 0
    store_i32(table, VERSION, 10 + minor)
    return 1


@c_abi_typed_export("pcc_http1_request", "i64", ("ptr", "i64", "ptr", "i64"))
def request(data: c_ptr, size: i64, table: c_ptr, room: i64) -> i64:
    """The start line and the fields of a request. Returns how many bytes they take."""
    at: i64 = 0
    while at + 1 < size and _byte(data, at) == 13 and _byte(data, at + 1) == 10:
        at += 2  # RFC 9112, 2.2: an empty line before the request
    start: i64 = at
    while at < size and token_character(_byte(data, at)):
        at += 1
    if at >= size:
        return 0
    if at == start and _byte(data, at) == 13 and at + 1 >= size:
        return 0
    if at == start or _byte(data, at) != 32:
        return -1
    store_i32(table, FIRST, start)
    store_i32(table, FIRST + 4, at - start)
    at += 1
    start = at
    while at < size and _byte(data, at) > 32 and _byte(data, at) != 127:
        at += 1
    if at >= size:
        return 0
    if at == start or _byte(data, at) != 32:
        return -1
    store_i32(table, SECOND, start)
    store_i32(table, SECOND + 4, at - start)
    at += 1
    if at + 10 > size:
        return 0
    if not _version(data, at, table):
        return -2
    if _byte(data, at + 8) != 13 or _byte(data, at + 9) != 10:
        return -2
    return fields(data, size, at + 10, table, room)


@c_abi_typed_export("pcc_http1_response", "i64", ("ptr", "i64", "ptr", "i64"))
def response(data: c_ptr, size: i64, table: c_ptr, room: i64) -> i64:
    """The status line and the fields of a response."""
    if size < 13:
        return 0
    if not _version(data, 0, table):
        return -2
    if _byte(data, 8) != 32:
        return -2
    status: i64 = 0
    at: i64 = 9
    while at < 12:
        digit: i64 = _byte(data, at) - 48
        if digit < 0 or digit > 9:
            return -1
        status = status * 10 + digit
        at += 1
    store_i32(table, STATUS, status)
    if _byte(data, at) == 32:
        at += 1
    elif _byte(data, at) != 13:
        return -1
    start: i64 = at
    at += field_value(ptr_add(data, at), size - at)
    if at + 1 >= size:
        return 0
    if _byte(data, at) != 13 or _byte(data, at + 1) != 10:
        return -1
    store_i32(table, FIRST, start)
    store_i32(table, FIRST + 4, at - start)
    return fields(data, size, at + 2, table, room)


@c_abi_typed_export("pcc_http1_chunk", "i64", ("ptr", "i64", "ptr"))
def chunk(data: c_ptr, size: i64, out: c_ptr) -> i64:
    """The line before a chunk. Writes the size of the chunk as two 32-bit words, low first."""
    at: i64 = 0
    length: i64 = 0
    while at < size:
        c: i64 = _byte(data, at)
        digit: i64 = -1
        if c >= 48 and c <= 57:
            digit = c - 48
        elif (c | 32) >= 97 and (c | 32) <= 102:
            digit = (c | 32) - 87
        if digit < 0:
            break
        if at > 12:
            return -1
        length = length << 4 | digit
        at += 1
    if at >= size:
        return 0
    if at == 0:
        return -1
    c = _byte(data, at)
    if c != 13 and c != 59 and c != 32 and c != 9:
        return -1
    while at < size and c != 13:  # extensions have no meaning here
        if c < 32 and c != 9 or c == 127:
            return -1
        at += 1
        if at < size:
            c = _byte(data, at)
    if at + 1 >= size:
        return 0
    if _byte(data, at + 1) != 10:
        return -1
    store_i32(out, 0, length & 0xFFFFFFFF)
    store_i32(out, 4, length >> 32)
    return at + 2
