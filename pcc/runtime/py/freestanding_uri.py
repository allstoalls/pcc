"""Percent encoding, the paths of POSIX and the URLs of the WHATWG standard.

The functions write into memory of the caller. They take UTF-8, except that a
path may also consist of 16-bit units, high byte first.
"""
from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_ptr
from pcc.unsafe import load_i8, load_i32, stack_alloc, store_i8, store_i32

__pcc_freestanding__ = True


@c_abi_export("pcc_uri_byte")
def _byte(data: c_ptr, at: i64) -> i64:
    return load_i8(data, at) & 255


@c_abi_export("pcc_uri_hex")
def _hex(c: i64) -> i64:
    if c >= 48 and c <= 57:
        return c - 48
    c = c | 32
    if c >= 97 and c <= 102:
        return c - 87
    return -1


@c_abi_export("pcc_uri_alphanumeric")
def _alphanumeric(c: i64) -> i64:
    if (c | 32) >= 97 and (c | 32) <= 122 or c >= 48 and c <= 57:
        return 1
    return 0


@c_abi_export("pcc_uri_digit")
def _digit(value: i64, letter: i64) -> i64:
    """A hexadecimal digit. `letter` is A or a."""
    if value > 9:
        return value - 10 + letter
    return value + 48


@c_abi_export("pcc_uri_escape")
def _escape(out: c_ptr, end: i64, c: i64) -> i64:
    store_i8(out, end, 37)
    store_i8(out, end + 1, _digit(c >> 4, 65))
    store_i8(out, end + 2, _digit(c & 15, 65))
    return end + 3


@c_abi_typed_export("pcc_percent_needed", "i64", ("i64", "i64"))
def percent_needed(c: i64, kind: i64) -> i64:
    """Whether a set contains a byte. 0 is the set of control characters, and
    each of 1 fragment, 2 query, 3 query of a special URL, 4 path, 5 user
    information and 6 component is that of the URL standard. 7 is
    application/x-www-form-urlencoded, 8 encodeURIComponent of ECMAScript."""
    if c < 32 or c > 126:
        return 1
    if kind == 0 or _alphanumeric(c):
        return 0
    if kind == 7:
        if c == 42 or c == 45 or c == 46 or c == 95:
            return 0
        return 1
    if kind == 8:
        if c == 33 or c >= 39 and c <= 42 or c == 45 or c == 46 or c == 95 or c == 126:
            return 0
        return 1
    if c == 32 or c == 34 or c == 60 or c == 62:
        return 1
    if kind == 1:
        if c == 96:
            return 1
        return 0
    if c == 35:
        return 1
    if kind < 4:
        if kind == 3 and c == 39:
            return 1
        return 0
    if c == 63 or c == 96 or c == 123 or c == 125:
        return 1
    if kind == 4:
        return 0
    if c == 47 or c == 58 or c == 59 or c == 61 or c == 64 or c >= 91 and c <= 94 or c == 124:
        return 1
    if kind == 6 and (c >= 36 and c <= 38 or c == 43 or c == 44):
        return 1
    return 0


@c_abi_typed_export("pcc_percent_encode", "i64", ("ptr", "ptr", "i64", "i64"))
def percent_encode(out: c_ptr, data: c_ptr, size: i64, kind: i64) -> i64:
    """`out` has room for three times as many bytes. Kind 7 writes a space as +."""
    at: i64 = 0
    end: i64 = 0
    while at < size:
        c: i64 = _byte(data, at)
        at += 1
        if kind == 7 and c == 32:
            store_i8(out, end, 43)
            end += 1
        elif percent_needed(c, kind):
            end = _escape(out, end, c)
        else:
            store_i8(out, end, c)
            end += 1
    return end


@c_abi_typed_export("pcc_percent_decode", "i64", ("ptr", "ptr", "i64", "i64"))
def percent_decode(out: c_ptr, data: c_ptr, size: i64, plus: i64) -> i64:
    """What is no percent sign with two digits stays. `plus` turns + into a space."""
    at: i64 = 0
    end: i64 = 0
    while at < size:
        c: i64 = _byte(data, at)
        at += 1
        if c == 37 and at + 1 < size:
            high: i64 = _hex(_byte(data, at))
            low: i64 = _hex(_byte(data, at + 1))
            if high >= 0 and low >= 0:
                c = high << 4 | low
                at += 2
        elif c == 43 and plus:
            c = 32
        store_i8(out, end, c)
        end += 1
    return end


# Paths


@c_abi_export("pcc_path_unit")
def _unit(text: c_ptr, at: i64, width: i64) -> i64:
    if width == 1:
        return load_i8(text, at) & 255
    return (load_i8(text, at * 2) & 255) << 8 | load_i8(text, at * 2 + 1) & 255


@c_abi_export("pcc_path_put")
def _put(out: c_ptr, at: i64, unit: i64, width: i64) -> None:
    if width == 1:
        store_i8(out, at, unit)
    else:
        store_i8(out, at * 2, unit >> 8)
        store_i8(out, at * 2 + 1, unit & 255)


@c_abi_typed_export("pcc_path_normalize", "i64", ("ptr", "ptr", "i64", "i64", "i64"))
def path_normalize(out: c_ptr, text: c_ptr, count: i64, width: i64, above: i64) -> i64:
    """The parts of a path without empty ones, . and the parts that .. takes back.

    The result has no slash at its ends. With `above`, a .. that has nothing to
    take back stays. Units have `width` bytes.
    """
    end: i64 = 0
    floor: i64 = 0  # what .. cannot take back
    at: i64 = 0
    while at < count:
        while at < count and _unit(text, at, width) == 47:
            at += 1
        start: i64 = at
        while at < count and _unit(text, at, width) != 47:
            at += 1
        size: i64 = at - start
        if size == 0 or size == 1 and _unit(text, start, width) == 46:
            continue
        if size == 2 and _unit(text, start, width) == 46 and _unit(text, start + 1, width) == 46:
            if end > floor:
                while end > floor and _unit(out, end - 1, width) != 47:
                    end -= 1
                if end > floor:
                    end -= 1
                continue
            if not above:
                continue
        if end > 0:
            _put(out, end, 47, width)
            end += 1
        index: i64 = 0
        while index < size:
            _put(out, end + index, _unit(text, start + index, width), width)
            index += 1
        end += size
        if size == 2 and _unit(text, start, width) == 46 and _unit(text, start + 1, width) == 46:
            floor = end
    return end


# URLs. A table of twelve 32-bit numbers receives where the parts of the result are.

SCHEME_END: i64 = 0     # behind the colon
USER_END: i64 = 4       # the user name starts behind "//"
HOST_START: i64 = 8     # behind the @ of the credentials, if there are any
HOST_END: i64 = 12
PORT: i64 = 16          # -1 if there is none
PATH_START: i64 = 20
QUERY_START: i64 = 24   # of the question mark, or -1
HASH_START: i64 = 28    # of the number sign, or -1
KIND: i64 = 32          # 0 not special, 1 special, 2 file
HAS_HOST: i64 = 36
OPAQUE: i64 = 40        # the path is no list of segments
LENGTH: i64 = 44


@c_abi_export("pcc_url_scheme")
def _scheme(data: c_ptr, size: i64) -> i64:
    """The default port of a special scheme, 0 for file and -1 for others."""
    if size == 4 and _byte(data, 0) == 104 and _byte(data, 1) == 116 and _byte(data, 2) == 116 and _byte(data, 3) == 112:
        return 80
    if (size == 5 and _byte(data, 0) == 104 and _byte(data, 1) == 116 and _byte(data, 2) == 116 and _byte(data, 3) == 112
            and _byte(data, 4) == 115):
        return 443
    if size == 2 and _byte(data, 0) == 119 and _byte(data, 1) == 115:
        return 80
    if size == 3 and _byte(data, 0) == 119 and _byte(data, 1) == 115 and _byte(data, 2) == 115:
        return 443
    if size == 3 and _byte(data, 0) == 102 and _byte(data, 1) == 116 and _byte(data, 2) == 112:
        return 21
    if size == 4 and _byte(data, 0) == 102 and _byte(data, 1) == 105 and _byte(data, 2) == 108 and _byte(data, 3) == 101:
        return 0
    return -1


@c_abi_export("pcc_url_copy")
def _copy(out: c_ptr, end: i64, data: c_ptr, start: i64, stop: i64) -> i64:
    while start < stop:
        store_i8(out, end, _byte(data, start))
        end += 1
        start += 1
    return end


@c_abi_export("pcc_url_decimal")
def _decimal(out: c_ptr, end: i64, value: i64) -> i64:
    scale: i64 = 1
    while value // scale >= 10:
        scale *= 10
    while scale > 0:
        store_i8(out, end, 48 + value // scale % 10)
        end += 1
        scale = scale // 10
    return end


@c_abi_export("pcc_url_ipv4_number")
def _ipv4_number(data: c_ptr, start: i64, stop: i64) -> i64:
    """A part of an IPv4 address in base 8, 10 or 16, or -1."""
    if start == stop:
        return -1
    base: i64 = 10
    if _byte(data, start) == 48 and stop - start > 1:
        base = 8
        start += 1
        if _byte(data, start) | 32 == 120:
            base = 16
            start += 1
    value: i64 = 0
    while start < stop:
        digit: i64 = _hex(_byte(data, start))
        if digit < 0 or digit >= base:
            return -1
        value = value * base + digit
        if value > 0xFFFFFFFF:
            value = 0x100000000
        start += 1
    return value


@c_abi_export("pcc_url_ipv4")
def _ipv4(data: c_ptr, start: i64, stop: i64) -> i64:
    """The number of an IPv4 address, -1 if the text is another host and -2 if it is wrong."""
    if stop > start and _byte(data, stop - 1) == 46:
        stop -= 1
    last: i64 = stop
    while last > start and _byte(data, last - 1) != 46:
        last -= 1
    digits: i64 = last
    while digits < stop and _byte(data, digits) >= 48 and _byte(data, digits) <= 57:
        digits += 1
    if last == stop or digits < stop and _ipv4_number(data, last, stop) < 0:
        return -1
    parts: i64 = 0
    value: i64 = 0
    at: i64 = start
    while at <= stop:
        begin: i64 = at
        while at < stop and _byte(data, at) != 46:
            at += 1
        number: i64 = _ipv4_number(data, begin, at)
        if number < 0 or parts > 3:
            return -2
        if at == stop:
            room: i64 = 32 - parts * 8
            if number >> room:
                return -2
            return value << room | number
        if number > 255:
            return -2
        value = value << 8 | number
        parts += 1
        at += 1
    return -2


@c_abi_export("pcc_url_ipv6")
def _ipv6(out: c_ptr, end: i64, data: c_ptr, start: i64, stop: i64) -> i64:
    """Write the address in its shortest form. Returns the end, or -1."""
    groups = stack_alloc(32)
    count: i64 = 0
    gap: i64 = -1
    at: i64 = start
    if at < stop and _byte(data, at) == 58:
        if at + 1 >= stop or _byte(data, at + 1) != 58:
            return -1
        at += 2
        gap = 0
    while at < stop:
        if count == 8:
            return -1
        if _byte(data, at) == 58:
            if gap >= 0:
                return -1
            at += 1
            gap = count
            continue
        value: i64 = 0
        begin: i64 = at
        while at < stop and at - begin < 4 and _hex(_byte(data, at)) >= 0:
            value = value << 4 | _hex(_byte(data, at))
            at += 1
        if at < stop and _byte(data, at) == 46:
            if at == begin or count > 6:
                return -1
            at = begin
            part: i64 = 0
            whole: i64 = 0
            while part < 4:
                if part > 0:
                    if at >= stop or _byte(data, at) != 46:
                        return -1
                    at += 1
                begin = at
                value = 0
                while at < stop and _byte(data, at) >= 48 and _byte(data, at) <= 57:
                    if at > begin and value == 0:
                        return -1
                    value = value * 10 + _byte(data, at) - 48
                    if value > 255:
                        return -1
                    at += 1
                if at == begin:
                    return -1
                whole = whole << 8 | value
                part += 1
            if at != stop:
                return -1
            store_i32(groups, count * 4, whole >> 16)
            store_i32(groups, count * 4 + 4, whole & 0xFFFF)
            count += 2
            break
        if at == begin:
            return -1
        if at < stop:
            if _byte(data, at) != 58 or at + 1 == stop:
                return -1
            at += 1
        store_i32(groups, count * 4, value)
        count += 1
    if gap >= 0:
        moved: i64 = count - gap
        index: i64 = 0
        while index < moved:
            store_i32(groups, 28 - index * 4, load_i32(groups, (count - 1 - index) * 4))
            index += 1
        index = gap
        while index < 8 - moved:
            store_i32(groups, index * 4, 0)
            index += 1
    elif count != 8:
        return -1
    best: i64 = 8
    longest: i64 = 1
    index = 0
    while index < 8:
        run: i64 = index
        while run < 8 and load_i32(groups, run * 4) == 0:
            run += 1
        if run - index > longest:
            best = index
            longest = run - index
        index = run + 1
    store_i8(out, end, 91)
    end += 1
    index = 0
    while index < 8:
        if index == best:
            store_i8(out, end, 58)
            end += 1
            if index == 0:
                store_i8(out, end, 58)
                end += 1
            index += longest
            continue
        value = load_i32(groups, index * 4)
        shift: i64 = 12
        while shift > 0 and value >> shift == 0:
            shift -= 4
        while shift >= 0:
            store_i8(out, end, _digit(value >> shift & 15, 97))
            end += 1
            shift -= 4
        index += 1
        if index < 8:
            store_i8(out, end, 58)
            end += 1
    store_i8(out, end, 93)
    return end + 1


@c_abi_export("pcc_url_forbidden")
def _forbidden(c: i64, domain: i64) -> i64:
    """The code points that a host, or a domain, cannot contain."""
    if (c == 0 or c == 9 or c == 10 or c == 13 or c == 32 or c == 35 or c == 47 or c == 58 or c == 60 or c == 62 or c == 63
            or c == 64 or c >= 91 and c <= 94 or c == 124):
        return 1
    if domain and (c < 32 or c == 37 or c == 127):
        return 1
    return 0


@c_abi_export("pcc_url_host")
def _host(out: c_ptr, end: i64, data: c_ptr, start: i64, stop: i64, special: i64) -> i64:
    """Write a host. Returns the end, -1 for a wrong host, or -2 for a name that needs the tables of IDNA."""
    if start < stop and _byte(data, start) == 91:
        if _byte(data, stop - 1) != 93:
            return -1
        return _ipv6(out, end, data, start + 1, stop - 1)
    begin: i64 = end
    while start < stop:
        c: i64 = _byte(data, start)
        start += 1
        if special:
            if c == 37 and start + 1 < stop and _hex(_byte(data, start)) >= 0 and _hex(_byte(data, start + 1)) >= 0:
                c = _hex(_byte(data, start)) << 4 | _hex(_byte(data, start + 1))
                start += 2
            if c > 127:
                return -2
            if c >= 65 and c <= 90:
                c += 32
            if _forbidden(c, 1):
                return -1
        elif _forbidden(c, 0):
            return -1
        elif percent_needed(c, 0):
            end = _escape(out, end, c)
            continue
        store_i8(out, end, c)
        end += 1
    if not special:
        return end
    if end == begin:
        return -1
    at: i64 = begin
    while at + 3 < end:  # a label in Punycode would have to be checked with the tables too
        if ((at == begin or _byte(out, at - 1) == 46) and _byte(out, at) == 120 and _byte(out, at + 1) == 110
                and _byte(out, at + 2) == 45 and _byte(out, at + 3) == 45):
            return -2
        at += 1
    address: i64 = _ipv4(out, begin, end)
    if address == -2:
        return -1
    if address >= 0:
        end = _decimal(out, begin, address >> 24)
        shift: i64 = 16
        while shift >= 0:
            store_i8(out, end, 46)
            end = _decimal(out, end + 1, address >> shift & 255)
            shift -= 8
    return end


@c_abi_export("pcc_url_encoded")
def _encoded(out: c_ptr, end: i64, data: c_ptr, start: i64, stop: i64, kind: i64) -> i64:
    while start < stop:
        c: i64 = _byte(data, start)
        start += 1
        if percent_needed(c, kind):
            end = _escape(out, end, c)
        else:
            store_i8(out, end, c)
            end += 1
    return end


@c_abi_export("pcc_url_dots")
def _dots(data: c_ptr, start: i64, stop: i64) -> i64:
    """1 for the segment . and 2 for the segment .., also in percent encoding."""
    found: i64 = 0
    while start < stop:
        if _byte(data, start) == 46:
            start += 1
        elif (start + 2 < stop and _byte(data, start) == 37 and _byte(data, start + 1) == 50
              and _byte(data, start + 2) | 32 == 101):
            start += 3
        else:
            return 0
        found += 1
    if found > 2:
        return 0
    return found


@c_abi_export("pcc_url_drive")
def _drive(data: c_ptr, start: i64, stop: i64) -> i64:
    """Whether a segment is the letter of a drive and : or |."""
    if stop - start != 2 or not ((_byte(data, start) | 32) >= 97 and (_byte(data, start) | 32) <= 122):
        return 0
    if _byte(data, start + 1) == 58 or _byte(data, start + 1) == 124:
        return 1
    return 0


@c_abi_export("pcc_url_shorten")
def _shorten(out: c_ptr, path: i64, end: i64, kind: i64) -> i64:
    """Take back the last segment, unless it is the drive of a file."""
    last: i64 = end
    while last > path and _byte(out, last - 1) != 47:
        last -= 1
    if last == path:
        return path
    if kind == 2 and last - 1 == path and _drive(out, last, end) and _byte(out, last + 1) == 58:
        return end
    return last - 1


@c_abi_export("pcc_url_segments")
def _segments(out: c_ptr, path: i64, end: i64, data: c_ptr, at: i64, stop: i64, kind: i64) -> i64:
    """Append segments to the path that `out` has from `path` to `end`. Each segment follows a slash."""
    while True:
        start: i64 = at
        while at < stop and _byte(data, at) != 47 and not (kind and _byte(data, at) == 92):
            at += 1
        dots: i64 = _dots(data, start, at)
        if dots == 2:
            end = _shorten(out, path, end, kind)
        if dots:
            if at >= stop:
                store_i8(out, end, 47)
                end += 1
        else:
            store_i8(out, end, 47)
            begin: i64 = end + 1
            end = _encoded(out, begin, data, start, at, 4)
            if kind == 2 and begin == path + 1 and _drive(out, begin, end):
                store_i8(out, begin + 1, 58)
        if at >= stop:
            return end
        at += 1


@c_abi_typed_export("pcc_url_parse", "i64", ("ptr", "ptr", "ptr", "i64", "ptr", "ptr"))
def url_parse(out: c_ptr, table: c_ptr, data: c_ptr, size: i64, base: c_ptr, base_table: c_ptr) -> i64:
    """Write the normal form of a URL, and where its parts are.

    The function removes what the standard strips from `data`, in place. `out`
    needs room for three times `data`, the base and 64 bytes. Without a base,
    `base_table` holds 0 as the end of the scheme. Returns the length, -1 for
    what is no URL, or -2 for a host that needs the tables of IDNA.
    """
    at: i64 = 0
    stop: i64 = size
    while at < stop and _byte(data, at) <= 32:
        at += 1
    while stop > at and _byte(data, stop - 1) <= 32:
        stop -= 1
    kept: i64 = 0
    while at < stop:
        c: i64 = _byte(data, at)
        at += 1
        if c != 9 and c != 10 and c != 13:
            store_i8(data, kept, c)
            kept += 1
    stop = kept
    hash_at: i64 = 0
    while hash_at < stop and _byte(data, hash_at) != 35:
        hash_at += 1
    query_at: i64 = 0
    while query_at < hash_at and _byte(data, query_at) != 63:
        query_at += 1
    # the scheme
    at = 0
    if stop > 0 and (_byte(data, 0) | 32) >= 97 and (_byte(data, 0) | 32) <= 122:
        while at < stop and (_alphanumeric(_byte(data, at)) or _byte(data, at) == 43 or _byte(data, at) == 45
                             or _byte(data, at) == 46):
            at += 1
    if at >= stop or _byte(data, at) != 58:
        at = 0
    based: i64 = load_i32(base_table, SCHEME_END)
    end: i64 = 0
    port: i64 = -1
    relative: i64 = 0
    if at > 0:
        while end < at:
            c = _byte(data, end)
            if c >= 65 and c <= 90:
                c += 32
            store_i8(out, end, c)
            end += 1
        store_i8(out, end, 58)
        end += 1
        at += 1
        port = _scheme(out, end - 1)
        if port >= 0 and based == end and not (at + 1 < stop and _slash(data, at) and _slash(data, at + 1)):
            relative = 1  # a special URL with the scheme of its base and no authority
            while based > 0 and relative:
                based -= 1
                if _byte(base, based) != _byte(out, based):
                    relative = 0
            based = load_i32(base_table, SCHEME_END)
    else:
        if based == 0:
            return -1
        end = _copy(out, 0, base, 0, based)
        port = _scheme(out, end - 1)
        relative = 1
    kind: i64 = 0
    if port > 0:
        kind = 1
    elif port == 0:
        kind = 2
    store_i32(table, SCHEME_END, end)
    store_i32(table, KIND, kind)
    store_i32(table, PORT, -1)
    store_i32(table, OPAQUE, 0)
    store_i32(table, QUERY_START, -1)
    store_i32(table, HASH_START, -1)
    first: i64 = _separator(data, at, query_at, kind)
    second: i64 = 0
    if first:
        second = _separator(data, at + 1, query_at, kind)
    keep: i64 = 0  # how much comes from the base: 1 the host, 2 also the path without its end, 3 the path, 4 the query
    if relative:
        if load_i32(base_table, OPAQUE):
            if at != hash_at or hash_at == stop:
                return -1
            keep = 4
        elif not second:
            keep = 1
            if not first:
                keep = 2
                if at == query_at:
                    keep = 3
                    if query_at == hash_at:
                        keep = 4
    if kind == 1 and keep == 0:
        while at < query_at and _slash(data, at):
            at += 1
        second = 1
    elif second:
        at += 2
    if keep:
        end = _copy(out, end, base, based, load_i32(base_table, PATH_START))
        part: i64 = USER_END
        while part <= PORT:
            store_i32(table, part, load_i32(base_table, part))
            part += 4
        store_i32(table, HAS_HOST, load_i32(base_table, HAS_HOST))
        if not load_i32(base_table, HAS_HOST):
            end = load_i32(base_table, HOST_END)
    elif second:
        store_i8(out, end, 47)
        store_i8(out, end + 1, 47)
        end = _authority(out, table, end + 2, data, at, query_at, kind, port)
        if end < 0:
            return end
        at = load_i32(table, PATH_START)
        store_i32(table, HAS_HOST, 1)
    else:
        if kind == 2:
            store_i8(out, end, 47)
            store_i8(out, end + 1, 47)
            end += 2
        store_i32(table, USER_END, end)
        store_i32(table, HOST_START, end)
        store_i32(table, HOST_END, end)
        store_i32(table, HAS_HOST, kind >> 1)
    path: i64 = end
    # the path
    if keep >= 2 or keep == 0 and not _separator(data, at, query_at, kind):
        if keep >= 2:
            from_path: i64 = load_i32(base_table, PATH_START)
            to_path: i64 = load_i32(base_table, QUERY_START)
            if to_path < 0:
                to_path = load_i32(base_table, HASH_START)
            if to_path < 0:
                to_path = load_i32(base_table, LENGTH)
            end = _copy(out, end, base, from_path, to_path)
            store_i32(table, OPAQUE, load_i32(base_table, OPAQUE))
            if keep == 2:
                if kind == 2 and _drive_ahead(data, at, query_at):
                    end = path
                else:
                    end = _shorten(out, path, end, kind)
                end = _segments(out, path, end, data, at, query_at, kind)
        elif kind:
            end = _segments(out, path, end, data, at, query_at, kind)
        elif not second and at < query_at:
            store_i32(table, OPAQUE, 1)
            end = _encoded(out, end, data, at, query_at, 0)
        elif not second:
            store_i32(table, OPAQUE, 1)
    else:
        if kind == 2 and keep and not _drive_ahead(data, at + 1, query_at):
            from_path = load_i32(base_table, PATH_START)
            if _byte(base, from_path) == 47 and _drive(base, from_path + 1, from_path + 3) and (
                    from_path + 3 >= load_i32(base_table, LENGTH) or _byte(base, from_path + 3) == 47):
                end = _copy(out, end, base, from_path, from_path + 3)
        if at < query_at:
            end = _segments(out, path, end, data, at + 1, query_at, kind)
    if not load_i32(table, HAS_HOST) and not load_i32(table, OPAQUE) and end - path > 1 and _byte(out, path + 1) == 47:
        index: i64 = end  # the path must not look like a host
        while index > path:
            index -= 1
            store_i8(out, index + 2, _byte(out, index))
        store_i8(out, path, 47)
        store_i8(out, path + 1, 46)
        end += 2
        path += 2
    store_i32(table, PATH_START, path)
    if query_at < hash_at:
        store_i32(table, QUERY_START, end)
        store_i8(out, end, 63)
        special: i64 = 2
        if kind:
            special = 3
        end = _encoded(out, end + 1, data, query_at + 1, hash_at, special)
    elif keep == 4 and load_i32(base_table, QUERY_START) >= 0:
        store_i32(table, QUERY_START, end)
        to_query: i64 = load_i32(base_table, HASH_START)
        if to_query < 0:
            to_query = load_i32(base_table, LENGTH)
        end = _copy(out, end, base, load_i32(base_table, QUERY_START), to_query)
    if hash_at < stop:
        store_i32(table, HASH_START, end)
        store_i8(out, end, 35)
        end = _encoded(out, end + 1, data, hash_at + 1, stop, 1)
    store_i32(table, LENGTH, end)
    return end


@c_abi_export("pcc_url_separator")
def _separator(data: c_ptr, at: i64, stop: i64, kind: i64) -> i64:
    """Whether a slash is at `at`. Special URLs also take a backslash for one."""
    if at < stop and (_byte(data, at) == 47 or kind and _byte(data, at) == 92):
        return 1
    return 0


@c_abi_export("pcc_url_slash")
def _slash(data: c_ptr, at: i64) -> i64:
    if _byte(data, at) == 47 or _byte(data, at) == 92:
        return 1
    return 0


@c_abi_export("pcc_url_drive_ahead")
def _drive_ahead(data: c_ptr, at: i64, stop: i64) -> i64:
    if at + 2 > stop or not _drive(data, at, at + 2):
        return 0
    if at + 2 == stop or _slash(data, at + 2):
        return 1
    return 0


@c_abi_export("pcc_url_authority")
def _authority(out: c_ptr, table: c_ptr, end: i64, data: c_ptr, at: i64, limit: i64, kind: i64, usual: i64) -> i64:
    """Write the credentials, the host and the port. PATH_START receives where the input goes on."""
    stop: i64 = at
    while stop < limit and _byte(data, stop) != 47 and not (kind and _byte(data, stop) == 92):
        stop += 1
    store_i32(table, PATH_START, stop)
    sign: i64 = stop
    while sign > at and _byte(data, sign - 1) != 64:
        sign -= 1
    store_i32(table, USER_END, end)
    if kind == 2:
        sign = at  # a file has no credentials, and @ cannot be in a host
        if stop - at == 2 and _drive(data, at, stop):
            store_i32(table, PATH_START, at - 1)
            stop = at
    if sign > at:
        colon: i64 = at
        while colon < sign - 1 and _byte(data, colon) != 58:
            colon += 1
        begin: i64 = end
        end = _encoded(out, end, data, at, colon, 5)
        store_i32(table, USER_END, end)
        if colon + 1 < sign - 1:
            store_i8(out, end, 58)
            end = _encoded(out, end + 1, data, colon + 1, sign - 1, 5)
        if end > begin:
            store_i8(out, end, 64)
            end += 1
        if sign == stop:
            return -1
        at = sign
    host_stop: i64 = stop
    index: i64 = stop
    while index > at and _byte(data, index - 1) != 93 and _byte(data, index - 1) != 58:
        index -= 1
    has_port: i64 = 0
    if index > at and _byte(data, index - 1) == 58 and kind != 2:
        host_stop = index - 1
        has_port = 1
        if host_stop == at:
            return -1
    store_i32(table, HOST_START, end)
    begin = end
    if at < host_stop:
        end = _host(out, end, data, at, host_stop, kind)
        if end < 0:
            return end
        if kind == 2 and end - begin == 9 and _localhost(out, begin):
            end = begin
    elif kind == 1:
        return -1
    store_i32(table, HOST_END, end)
    if has_port and index < stop:
        port: i64 = 0
        while index < stop:
            digit: i64 = _byte(data, index) - 48
            if digit < 0 or digit > 9:
                return -1
            port = port * 10 + digit
            if port > 65535:
                return -1
            index += 1
        if port != usual or kind != 1:
            store_i32(table, PORT, port)
            store_i8(out, end, 58)
            end = _decimal(out, end + 1, port)
    return end


@c_abi_export("pcc_url_localhost")
def _localhost(data: c_ptr, at: i64) -> i64:
    if (_byte(data, at) == 108 and _byte(data, at + 1) == 111 and _byte(data, at + 2) == 99 and _byte(data, at + 3) == 97
            and _byte(data, at + 4) == 108 and _byte(data, at + 5) == 104 and _byte(data, at + 6) == 111
            and _byte(data, at + 7) == 115 and _byte(data, at + 8) == 116):
        return 1
    return 0
