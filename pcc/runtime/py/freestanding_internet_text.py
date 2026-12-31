"""Internet addresses as text, for Darwin and Linux: the conversions of POSIX <arpa/inet.h>.

No name is looked up. The systems differ in the texts they accept: Darwin
takes leading zeros in every number and lets a number of inet_aton wrap at 64
bits, and glibc does neither.

References: POSIX.1-2017 inet_addr and inet_ntop; RFC 4291, section 2.2.
"""
from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_int32, c_ptr, c_void, extern
from pcc.unsafe import (
    define_global_i64_array, global_addr, load_i8, memcpy, memset, null, ptr_add, ptr_is_null, stack_alloc, store_i8,
    target_sys_platform,
)

__pcc_freestanding__ = True
__pcc_c_library__ = True

set_errno = extern("pcc_errno_set", (c_int32,), c_void)
interface_index = extern("if_nametoindex", (c_ptr,), c_int32)

# Both words are little-endian, so the last byte of ::1 is the highest of the second.
define_global_i64_array("in6addr_any", 0, 0)
define_global_i64_array("in6addr_loopback", 0, 72057594037927936)
define_global_i64_array("pcc_internet_address_text", 0, 0)


@c_abi_export("pcc_internet_byte")
def _byte(text: c_ptr, index: i64) -> i64:
    return load_i8(text, index) & 255


@c_abi_export("pcc_internet_is_darwin")
def _is_darwin() -> i64:
    return 1 if (load_i8(target_sys_platform(), 0) == 100 or load_i8(target_sys_platform(), 0) == 105) else 0


@c_abi_export("pcc_internet_digit")
def _digit(byte: i64, base: i64) -> i64:
    """The value of a digit, or -1."""
    value: i64 = -1
    if byte >= 48 and byte <= 57:
        value = byte - 48
    elif byte >= 97 and byte <= 102:
        value = byte - 87
    elif byte >= 65 and byte <= 70:
        value = byte - 55
    return value if value < base else -1


@c_abi_export("pcc_internet_read_four")
def _read_four(text: c_ptr, index: i64, out: c_ptr, place: i64, length: i64) -> i64:
    """Four decimal numbers that end the text of this length: 1, or 0 for another text."""
    zeros: i64 = _is_darwin()
    part: i64 = 0
    while part < 4:
        number: i64 = 0
        digits: i64 = 0
        while True:
            value: i64 = _digit(_byte(text, index), 10)
            if value < 0:
                break
            if digits > 0 and number == 0 and zeros == 0:
                return 0
            number = number * 10 + value
            if number > 255:
                return 0
            digits = digits + 1
            index = index + 1
        if digits == 0:
            return 0
        store_i8(out, place + part, number)
        part = part + 1
        if part < 4:
            if _byte(text, index) != 46:
                return 0
            index = index + 1
    return 1 if index == length else 0


@c_abi_export("pcc_internet_read_six")
def _read_six(text: c_ptr, out: c_ptr, length: i64) -> i64:
    """Eight groups of hexadecimal digits, where "::" stands for groups of zeros."""
    zeros: i64 = _is_darwin()
    index: i64 = 0
    count: i64 = 0
    gap: i64 = -1
    if _byte(text, 0) == 58:
        if _byte(text, 1) != 58:
            return 0
        index = 1
    while True:
        if _byte(text, index) == 58:
            if gap >= 0:
                return 0
            gap = count
            index = index + 1
            if index == length:
                break
            continue
        start: i64 = index
        number: i64 = 0
        digits: i64 = 0
        while True:
            value: i64 = _digit(_byte(text, index), 16)
            if value < 0:
                break
            # More than four digits cannot be a group, but may start an IPv4 address.
            if digits > 0 or value > 0 or zeros == 0:
                digits = digits + 1
            if digits <= 4:
                number = number * 16 + value
            index = index + 1
        if _byte(text, index) == 46:
            if count > 6 or _read_four(text, start, out, count * 2, length) == 0:
                return 0
            count = count + 2
            break
        if index == start or digits > 4 or count == 8:
            return 0
        store_i8(out, count * 2, number >> 8)
        store_i8(out, count * 2 + 1, number & 255)
        count = count + 1
        if index == length:
            break
        if _byte(text, index) != 58:
            return 0
        index = index + 1
    if gap < 0:
        return 1 if count == 8 else 0
    if count == 8:
        return 0
    moved: i64 = (count - gap) * 2
    while moved > 0:
        moved = moved - 1
        store_i8(out, 16 - (count - gap) * 2 + moved, load_i8(out, gap * 2 + moved))
    memset(ptr_add(out, gap * 2), 0, (8 - count) * 2)
    return 1


@c_abi_export("pcc_internet_find")
def _find(text: c_ptr, index: i64, mark: i64) -> i64:
    """The place of this byte, or the end of the text."""
    while _byte(text, index) != 0 and _byte(text, index) != mark:
        index = index + 1
    return index


@c_abi_typed_export("inet_pton", "i32", ("i32", "ptr", "ptr"))
def inet_pton(family: i64, text: c_ptr, address: c_ptr) -> i64:
    out: c_ptr = stack_alloc(16)
    length: i64 = _find(text, 0, 0)
    if family == 2:
        if _read_four(text, 0, out, 0, length) == 0:
            return 0
        memcpy(address, out, 4)
        return 1
    if family == (30 if _is_darwin() != 0 else 10):
        # Darwin takes `address%interface`, and keeps the interface of a link-local
        # address in its second group: 0 if there is none with the name.
        zone: i64 = _find(text, 0, 37) if _is_darwin() != 0 else length
        if _read_six(text, out, zone) == 0:
            return 0
        if zone < length:
            if _find(text, zone + 1, 37) < length:
                return 0
            if _byte(out, 0) == 254 and _byte(out, 1) & 192 == 128:
                number: i64 = interface_index(ptr_add(text, zone + 1))
                store_i8(out, 2, number >> 8 & 255)
                store_i8(out, 3, number & 255)
        memcpy(address, out, 16)
        return 1
    set_errno(47 if _is_darwin() != 0 else 97)
    return -1


@c_abi_export("pcc_internet_write_number")
def _write_number(out: c_ptr, place: i64, number: i64, base: i64) -> i64:
    """Write a number without leading zeros. The result is the place after it."""
    unit: i64 = 1
    while unit * base <= number:
        unit = unit * base
    while unit > 0:
        digit: i64 = number // unit % base
        store_i8(out, place, digit + 48 if digit < 10 else digit + 87)
        place = place + 1
        unit = unit // base
    return place


@c_abi_export("pcc_internet_write_four")
def _write_four(address: c_ptr, start: i64, out: c_ptr, place: i64) -> i64:
    part: i64 = 0
    while part < 4:
        if part > 0:
            store_i8(out, place, 46)
            place = place + 1
        place = _write_number(out, place, _byte(address, start + part), 10)
        part = part + 1
    store_i8(out, place, 0)
    return place


@c_abi_export("pcc_internet_group")
def _group(address: c_ptr, index: i64) -> i64:
    return (_byte(address, index * 2) << 8) | _byte(address, index * 2 + 1)


@c_abi_export("pcc_internet_write_six")
def _write_six(address: c_ptr, out: c_ptr) -> i64:
    """The first longest run of two or more zero groups becomes "::"."""
    start: i64 = 8
    end: i64 = 8
    index: i64 = 0
    while index < 8:
        stop: i64 = index
        while stop < 8 and _group(address, stop) == 0:
            stop = stop + 1
        if stop - index > 1 and stop - index > end - start:
            start = index
            end = stop
        index = stop + 1
    place: i64 = 0
    index = 0
    while index < 8:
        if index == start:
            store_i8(out, place, 58)
            place = place + 1
            index = end
            if index == 8:
                store_i8(out, place, 58)
                place = place + 1
            continue
        if index > 0:
            store_i8(out, place, 58)
            place = place + 1
        if index == 6 and start == 0 and (end == 6 or (end == 5 and _group(address, 5) == 65535)):
            return _write_four(address, 12, out, place)
        place = _write_number(out, place, _group(address, index), 16)
        index = index + 1
    store_i8(out, place, 0)
    return place


@c_abi_typed_export("inet_ntop", "ptr", ("i32", "ptr", "ptr", "u32"))
def inet_ntop(family: i64, address: c_ptr, text: c_ptr, size: i64) -> c_ptr:
    out: c_ptr = stack_alloc(48)
    length: i64 = 0
    if family == 2:
        length = _write_four(address, 0, out, 0)
    elif family == (30 if _is_darwin() != 0 else 10):
        length = _write_six(address, out)
    else:
        set_errno(47 if _is_darwin() != 0 else 97)
        return null()
    if length >= size:
        # ENOSPC
        set_errno(28)
        return null()
    memcpy(text, out, length + 1)
    return text


@c_abi_typed_export("inet_ntoa", "ptr", ("u32",))
def inet_ntoa(address: i64) -> c_ptr:
    """The next call overwrites the text, in every thread."""
    packed: c_ptr = stack_alloc(4)
    index: i64 = 0
    while index < 4:
        store_i8(packed, index, (address >> (index * 8)) & 255)
        index = index + 1
    text: c_ptr = global_addr("pcc_internet_address_text")
    _write_four(packed, 0, text, 0)
    return text


@c_abi_export("pcc_internet_read_loose")
def _read_loose(text: c_ptr) -> i64:
    """One to four numbers in base 8, 10 or 16, of which the last fills what is left.

    The result is the address in the order of the host, or -1.
    """
    darwin: i64 = _is_darwin()
    index: i64 = 0
    parts: i64 = 0
    address: i64 = 0
    while True:
        base: i64 = 10
        digits: i64 = 0
        # The number is kept in two halves of 32 bits.
        high: i64 = 0
        low: i64 = 0
        if _byte(text, index) == 48:
            base = 8
            digits = 1
            index = index + 1
            if _byte(text, index) == 120 or _byte(text, index) == 88:
                base = 16
                digits = 0
                index = index + 1
        while True:
            value: i64 = _digit(_byte(text, index), base)
            if value < 0:
                break
            low = low * base + value
            high = high * base + (low >> 32)
            low = low & 4294967295
            if high > 4294967295:
                high = high & 4294967295 if darwin != 0 else 4294967295
            digits = digits + 1
            index = index + 1
        ending: i64 = _byte(text, index)
        if ending == 46:
            # Darwin reads "0x" before a dot as zero.
            if digits == 0 and (darwin == 0 or base != 16):
                return -1
            parts = parts + 1
            if parts > 3 or high != 0 or low > 255:
                return -1
            address = (address << 8) | low
            index = index + 1
            continue
        if digits == 0 or not (ending == 0 or ending == 32 or (ending >= 9 and ending <= 13)):
            return -1
        if darwin != 0 and parts == 0:
            high = 0
        bits: i64 = 8 * (4 - parts)
        if high != 0 or (low >> bits) != 0:
            return -1
        return (address << bits) | low


@c_abi_export("pcc_internet_store")
def _store(out: c_ptr, address: i64) -> None:
    index: i64 = 0
    while index < 4:
        store_i8(out, index, (address >> (24 - index * 8)) & 255)
        index = index + 1


@c_abi_typed_export("inet_aton", "i32", ("ptr", "ptr"))
def inet_aton(text: c_ptr, address: c_ptr) -> i64:
    value: i64 = _read_loose(text)
    if value < 0:
        return 0
    if not ptr_is_null(address):
        _store(address, value)
    return 1


@c_abi_typed_export("inet_addr", "u32", ("ptr",))
def inet_addr(text: c_ptr) -> i64:
    value: i64 = _read_loose(text)
    if value < 0:
        # INADDR_NONE, which is also 255.255.255.255.
        return 4294967295
    return ((value & 255) << 24) | ((value & 65280) << 8) | ((value >> 8) & 65280) | ((value >> 24) & 255)
