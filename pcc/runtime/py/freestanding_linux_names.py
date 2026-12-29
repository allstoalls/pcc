"""C calls about names on static Linux programs: file name patterns, the user
database and the characters of the C locale.

They are apart from the other C modules so that a C program with a function
of one of these names, such as its own fnmatch, links those without a
duplicate.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_int32, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr, define_global_i64_array, define_global_ptr_null, global_addr, global_load_ptr, global_store_ptr,
    load_i8, malloc, null, ptr_add, ptr_is_null, stack_alloc, store_i8, store_i32, store_ptr, syscall6,
    target_platform_machine,
)

__pcc_freestanding__ = True

pcc_errno_set = extern("pcc_errno_set", (c_int32,), c_void)

# struct passwd: name, password, uid and gid, comment, directory, shell. The
# caller reads it until the next call, as POSIX allows.
define_global_i64_array("pcc_linux_passwd_entry", 0, 0, 0, 0, 0, 0)
define_global_ptr_null("pcc_linux_passwd_line")


@c_abi_export("pcc_linux_name_byte")
def _byte(text: c_ptr, index: i64) -> i64:
    return load_i8(text, index) & 255


@c_abi_export("pcc_linux_name_fold")
def _fold(value: i64, flags: i64) -> i64:
    # FNM_CASEFOLD.
    if flags & 16 != 0 and value >= 65 and value <= 90:
        return value + 32
    return value


@c_abi_export("pcc_linux_name_in_class")
def _in_class(name: c_ptr, value: i64) -> i64:
    """Whether the class at name, such as ``alpha:]``, has the character."""
    lower = value >= 97 and value <= 122
    upper = value >= 65 and value <= 90
    digit = value >= 48 and value <= 57
    if _starts(name, cstr("alpha:]")) != 0:
        return 1 if lower or upper else 0
    if _starts(name, cstr("digit:]")) != 0:
        return 1 if digit else 0
    if _starts(name, cstr("alnum:]")) != 0:
        return 1 if lower or upper or digit else 0
    if _starts(name, cstr("upper:]")) != 0:
        return 1 if upper else 0
    if _starts(name, cstr("lower:]")) != 0:
        return 1 if lower else 0
    if _starts(name, cstr("space:]")) != 0:
        return 1 if value == 32 or (value >= 9 and value <= 13) else 0
    if _starts(name, cstr("blank:]")) != 0:
        return 1 if value == 32 or value == 9 else 0
    if _starts(name, cstr("punct:]")) != 0:
        return 1 if value > 32 and value < 127 and not (lower or upper or digit) else 0
    if _starts(name, cstr("print:]")) != 0:
        return 1 if value >= 32 and value < 127 else 0
    if _starts(name, cstr("graph:]")) != 0:
        return 1 if value > 32 and value < 127 else 0
    if _starts(name, cstr("cntrl:]")) != 0:
        return 1 if value < 32 or value == 127 else 0
    if _starts(name, cstr("xdigit:]")) != 0:
        return 1 if digit or (value >= 65 and value <= 70) or (value >= 97 and value <= 102) else 0
    return -1


@c_abi_export("pcc_linux_name_starts")
def _starts(text: c_ptr, prefix: c_ptr) -> i64:
    index: i64 = 0
    while _byte(prefix, index) != 0:
        if _byte(text, index) != _byte(prefix, index):
            return 0
        index += 1
    return 1


@c_abi_export("pcc_linux_name_bracket")
def _bracket(pattern: c_ptr, start: i64, value: i64, flags: i64) -> i64:
    """Compare a character with the set after ``[``.

    The result is twice the index after ``]``, plus one for a match, or -1
    when the bracket has no end and stands for itself.
    """
    index: i64 = start
    negated: i64 = 0
    if _byte(pattern, index) == 33 or _byte(pattern, index) == 94:
        negated = 1
        index += 1
    first: i64 = index
    matched: i64 = 0
    wanted: i64 = _fold(value, flags)
    while True:
        low: i64 = _byte(pattern, index)
        if low == 93 and index != first:
            break
        if low == 91 and _byte(pattern, index + 1) == 58:
            found: i64 = _in_class(ptr_add(pattern, index + 2), value)
            if found == 0 and flags & 16 != 0:
                # Either case of a letter is in [:upper:] and [:lower:].
                if value >= 65 and value <= 90:
                    found = _in_class(ptr_add(pattern, index + 2), value + 32)
                elif value >= 97 and value <= 122:
                    found = _in_class(ptr_add(pattern, index + 2), value - 32)
            if found >= 0:
                index += 2
                while _byte(pattern, index) != 93:
                    index += 1
                index += 1
                if found == 1:
                    matched = 1
                continue
        if low == 92 and flags & 2 == 0:
            index += 1
            low = _byte(pattern, index)
        if low == 0:
            return -1
        index += 1
        high: i64 = low
        after: i64 = 0
        if _byte(pattern, index) == 45:
            after = _byte(pattern, index + 1)
        if after != 93 and after != 0:
            index += 1
            if after == 92 and flags & 2 == 0:
                index += 1
            high = _byte(pattern, index)
            if high == 0:
                return -1
            index += 1
        if _fold(low, flags) <= wanted and wanted <= _fold(high, flags):
            matched = 1
    return (index + 1) * 2 + (matched ^ negated)


@c_abi_typed_export("fnmatch", "i32", ("ptr", "ptr", "i32"))
def fnmatch_c(pattern: c_ptr, text: c_ptr, flags: i64) -> i64:
    # FNM_PATHNAME 1, FNM_NOESCAPE 2, FNM_PERIOD 4, FNM_LEADING_DIR 8,
    # FNM_CASEFOLD 16. After a mismatch the last * takes one character more.
    # An earlier * need not: it already ended at the first possible place.
    at: i64 = 0
    position: i64 = 0
    star: i64 = -1
    star_position: i64 = 0
    while True:
        wanted: i64 = _byte(pattern, at)
        value: i64 = _byte(text, position)
        slash = value == 47 and flags & 1 != 0
        period: i64 = 0
        if value == 46 and flags & 4 != 0:
            if position == 0 or (flags & 1 != 0 and _byte(text, position - 1) == 47):
                period = 1
        literal: i64 = 1
        if wanted == 0:
            if value == 0 or (value == 47 and flags & 8 != 0):
                return 0
            literal = 0
        elif wanted == 42:
            if period != 0:
                return 1
            at += 1
            star = at
            star_position = position
            continue
        elif wanted == 63:
            literal = 0
            if value != 0 and not slash and period == 0:
                at += 1
                position += 1
                continue
        elif wanted == 91:
            if value == 0 or slash or period != 0:
                literal = 0
            else:
                end: i64 = _bracket(pattern, at + 1, value, flags)
                if end >= 0:
                    literal = 0
                    if end & 1 != 0:
                        at = end >> 1
                        position += 1
                        continue
        elif wanted == 92 and flags & 2 == 0:
            wanted = _byte(pattern, at + 1)
            if wanted == 0:
                return 1
            if value != 0 and _fold(wanted, flags) == _fold(value, flags):
                at += 2
                position += 1
                continue
            literal = 0
        if literal != 0 and value != 0 and _fold(wanted, flags) == _fold(value, flags):
            at += 1
            position += 1
            continue
        if star < 0:
            return 1
        value = _byte(text, star_position)
        if value == 0 or (value == 47 and flags & 1 != 0):
            return 1
        star_position += 1
        position = star_position
        at = star


@c_abi_export("pcc_linux_passwd_number")
def _number_field(text: c_ptr) -> i64:
    value: i64 = 0
    index: i64 = 0
    while _byte(text, index) != 0:
        digit: i64 = _byte(text, index) - 48
        if digit < 0 or digit > 9 or index >= 10:
            return -1
        value = value * 10 + digit
        index += 1
    return value if index != 0 else -1


@c_abi_export("pcc_linux_passwd_parse")
def _parse(line: c_ptr, entry: c_ptr) -> i64:
    """Fill the entry from one line and return its user, or -1."""
    field: i64 = 0
    start: i64 = 0
    index: i64 = 0
    user: i64 = -1
    while True:
        byte: i64 = _byte(line, index)
        if byte == 58 or byte == 0:
            store_i8(line, index, 0)
            text = ptr_add(line, start)
            if field == 2 or field == 3:
                number: i64 = _number_field(text)
                if number < 0:
                    return -1
                store_i32(entry, 8 + field * 4, number)
                if field == 2:
                    user = number
            elif field < 2:
                store_ptr(entry, field * 8, text)
            elif field < 7:
                store_ptr(entry, field * 8 - 8, text)
            field += 1
            start = index + 1
        if byte == 0:
            return user if field == 7 else -1
        index += 1


@c_abi_typed_export("getpwuid", "ptr", ("u32",))
def getpwuid_c(user: i64) -> c_ptr:
    line = global_load_ptr("pcc_linux_passwd_line")
    if ptr_is_null(line):
        line = malloc(4096)
        if ptr_is_null(line):
            return null()
        global_store_ptr("pcc_linux_passwd_line", line)
    arm = load_i8(target_platform_machine(), 0) == 97
    # openat with AT_FDCWD and O_CLOEXEC, then read and close.
    fd: i64 = syscall6(56 if arm else 257, -100, cstr("/etc/passwd"), 524288, 0, 0, 0)
    if fd < 0:
        pcc_errno_set(0 - fd)
        return null()
    entry = global_addr("pcc_linux_passwd_entry")
    chunk = stack_alloc(1024)
    used: i64 = 0
    found: i64 = 0
    size: i64 = 1
    while size > 0 and found == 0:
        size = syscall6(63 if arm else 0, fd, chunk, 1024, 0, 0, 0)
        index: i64 = 0
        # The end of the file also ends a last line without a newline.
        while found == 0 and (index < size or (size <= 0 and index == 0 and used > 0)):
            byte: i64 = 10 if size <= 0 else _byte(chunk, index)
            index += 1
            if byte != 10:
                if used < 4096:
                    store_i8(line, used, byte)
                used += 1
                continue
            if used < 4096:
                store_i8(line, used, 0)
                if _parse(line, entry) == user:
                    found = 1
            used = 0
    syscall6(57 if arm else 3, fd, 0, 0, 0, 0, 0)
    if size < 0:
        pcc_errno_set(0 - size)
    return entry if found != 0 else null()


@c_abi_typed_export("endpwent", "void", ())
def endpwent_c() -> None:
    # getpwuid leaves no file open.
    return


@c_abi_typed_export("mbrtowc", "i64", ("ptr", "ptr", "u64", "ptr"))
def mbrtowc_c(output: c_ptr, text: c_ptr, size: i64, state: c_ptr) -> i64:
    # setlocale offers the C locale alone, where every byte is a character.
    if ptr_is_null(text):
        return 0
    if size == 0:
        return -2
    value: i64 = _byte(text, 0)
    if not ptr_is_null(output):
        store_i32(output, 0, value)
    return 1 if value != 0 else 0


@c_abi_typed_export("mbrlen", "i64", ("ptr", "u64", "ptr"))
def mbrlen_c(text: c_ptr, size: i64, state: c_ptr) -> i64:
    return mbrtowc_c(null(), text, size, state)
