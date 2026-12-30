"""Numeric Internet address conversion in PCC.

Names are bytes, packed addresses are bytes in network order.
"""


def read_ipv4(name, padded=False):
    """inet_pton(AF_INET): four decimal numbers, or None."""
    parts = name.split(b".")
    if len(parts) != 4:
        return None
    packed = []
    for part in parts:
        # Darwin accepts leading zeros in decimal components, including
        # the IPv4 tail of an IPv6 address. Empty components remain invalid.
        if padded and part:
            part = part.lstrip(b"0") or b"0"
        if not 1 <= len(part) <= 3 or len(part) > 1 and part[0] == 48:
            return None
        for digit in part:
            if not 48 <= digit <= 57:
                return None
        number = int(part)
        if number > 255:
            return None
        packed.append(number)
    return bytes(packed)


def _group(text, padded=False):
    if padded and text:
        text = text.lstrip(b"0") or b"0"
    if not 1 <= len(text) <= 4:
        return -1
    for digit in text:
        if digit not in b"0123456789abcdefABCDEF":
            return -1
    return int(text, 16)


def read_ipv6(name, padded=False):
    """inet_pton(AF_INET6), or None."""
    groups = []
    gap = -1
    if name[:1] == b":":
        if name[1:2] != b":":
            return None
        name = name[1:]
    parts = name.split(b":")
    for place in range(len(parts)):
        part = parts[place]
        last = place == len(parts) - 1
        if not part:
            if last and place and gap == len(groups):
                break  # the text ends with "::"
            if gap >= 0 or last:
                return None
            gap = len(groups)
        elif last and b"." in part:
            packed = read_ipv4(part, padded)
            if packed is None:
                return None
            groups.append(packed[0] << 8 | packed[1])
            groups.append(packed[2] << 8 | packed[3])
        else:
            number = _group(part, padded)
            if number < 0:
                return None
            groups.append(number)
    if gap < 0:
        if len(groups) != 8:
            return None
    elif len(groups) > 7:
        return None
    else:
        groups[gap:gap] = [0] * (8 - len(groups))
    packed = bytearray()
    for number in groups:
        packed.append(number >> 8)
        packed.append(number & 255)
    return bytes(packed)


def write_ipv4(packed):
    return ".".join([str(number) for number in packed])


def write_ipv6(packed):
    groups = [packed[place] << 8 | packed[place + 1] for place in range(0, 16, 2)]
    start = end = 0  # the first longest run of zeros
    place = 0
    while place < 8:
        stop = place
        while stop < 8 and groups[stop] == 0:
            stop += 1
        if stop - place > end - start:
            start = place
            end = stop
        place = stop + 1
    if end - start < 2:
        start = end = 8
    if start == 0 and (end == 6 or end == 5 and groups[5] == 0xFFFF):
        # An address that holds an IPv4 one.
        return ("::ffff:" if end == 5 else "::") + write_ipv4(packed[12:])
    text = ":".join([hex(number)[2:] for number in groups[:start]])
    if start < 8:
        text += "::" + ":".join([hex(number)[2:] for number in groups[end:]])
    return text


def _number(text, darwin=False):
    """A number in decimal, octal or hexadecimal digits, or -1."""
    base = 10
    digits = b"0123456789"
    if text[:2] in (b"0x", b"0X"):
        text = text[2:]
        base = 16
        digits = b"0123456789abcdefABCDEF"
    elif len(text) > 1 and text[0] == 48:
        base = 8
        digits = b"01234567"
    if not text:
        return -1
    number = 0
    for digit in text:
        if digit not in digits:
            return -1
        if darwin:
            # BSD accumulates in an unsigned long before checking the
            # width of each part. Do not use the host's integer text limit.
            value = digit - 48 if digit <= 57 else (digit | 32) - 87
            number = (number * base + value) & 0xffffffffffffffff
    if darwin:
        return number
    return int(text, base)


def read_loose(name, rest=True, darwin=False):
    """inet_aton(): up to four numbers, the last of which fills what is left.
    With ``rest``, anything may follow a white space."""
    if rest:
        for place in range(len(name)):
            if name[place] in b" \t\n\v\f\r":
                name = name[:place]
                break
    parts = name.split(b".")
    if len(parts) > 4:
        return None
    value = 0
    for part in parts[:-1]:
        # BSD accepts an empty hexadecimal prefix only before a dot.
        number = 0 if darwin and part in (b"0x", b"0X") else _number(part, darwin)
        if not 0 <= number <= 255:
            return None
        value = value << 8 | number
    number = _number(parts[-1], darwin)
    if darwin and len(parts) == 1 and number >= 0:
        number &= 0xffffffff
    bits = 8 * (5 - len(parts))
    if not 0 <= number < 1 << bits:
        return None
    return (value << bits | number).to_bytes(4, "big")
