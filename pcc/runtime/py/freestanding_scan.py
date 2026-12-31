"""Owned C-locale string scanning, separate from the FILE/formatting owner.

The qualified slice covers narrow strings and numeric conversions; wide
characters, scansets, a long double that is wider than double and full
scanf-family behavior are not claimed.
"""
from pcc import i64
from pcc.extern import (
    c_abi_export, c_abi_typed_export, c_abi_variadic_export,
    c_ptr, c_double, c_int32, c_int64, c_void, extern,
)
from pcc.unsafe import (
    f32_narrow, free, int_to_ptr, load_i8, load_ptr, malloc, memcpy,
    null, ptr_add, ptr_diff, ptr_is_null, stack_alloc,
    store_i8, store_i32, store_i64, store_f32, store_f64, store_ptr,
    target_platform_machine, target_sys_platform, va_arg_ptr, va_cursor, va_end, va_start,
)

__pcc_freestanding__ = True

_scan_integer = extern("pcc_strtoint_parse", (c_ptr, c_ptr, c_int64, c_int64, c_int64), c_int64)
_scan_strtod = extern("pcc_numeric_scan_double", (c_ptr, c_ptr), c_double)
pcc_errno_set = extern("pcc_errno_set", (c_int32,), c_void)


# C-locale string scanning. Numeric conversion is owned by strtoint/strtod;
# this layer handles the format, input position, assignment count and exact
# destination ABI. Wide characters, scansets and a wider long double are not
# admitted.
@c_abi_export("pcc_stdio_long_double_is_double")
def long_double_is_double() -> i64:
    """Whether the C ``long double`` of the target has the format of ``double``."""
    system: i64 = load_i8(target_sys_platform(), 0)
    machine: i64 = load_i8(target_platform_machine(), 0)
    # win32, wasm64, and darwin and ios on arm64.
    return 1 if system == 119 or machine == 119 or ((system == 100 or system == 105) and machine == 97) else 0


@c_abi_export("pcc_stdio_scan_space")
def _scan_space(ch: i64) -> bool:
    return ch == 32 or (ch >= 9 and ch <= 13)


@c_abi_export("pcc_stdio_scan_store_integer")
def _scan_store_integer(out, size: i64, value: i64) -> None:
    if size == 1:
        store_i8(out, 0, value)
    elif size == 2:
        # The supported target ABIs are little endian.
        store_i8(out, 0, value & 255)
        store_i8(out, 1, (value >> 8) & 255)
    elif size == 4:
        store_i32(out, 0, value)
    else:
        store_i64(out, 0, value)


@c_abi_export("pcc_stdio_scan_string")
def _scan_string(text, format, cursor) -> i64:
    pos: i64 = 0
    fmt: i64 = 0
    assigned: i64 = 0
    converted: i64 = 0
    end = stack_alloc(8)
    while True:
        directive: i64 = load_i8(format, fmt) & 255
        if directive == 0:
            return assigned
        if _scan_space(directive):
            while _scan_space(load_i8(text, pos) & 255):
                pos = pos + 1
            fmt = fmt + 1
            continue
        if directive != 37:
            ch: i64 = load_i8(text, pos) & 255
            if ch == 0:
                return -1 if converted == 0 else assigned
            if ch != directive:
                return assigned
            pos = pos + 1
            fmt = fmt + 1
            continue
        fmt = fmt + 1
        directive = load_i8(format, fmt) & 255
        if directive == 37:
            if load_i8(text, pos) == 0:
                return -1 if converted == 0 else assigned
            if load_i8(text, pos) != 37:
                return assigned
            pos = pos + 1
            fmt = fmt + 1
            continue
        suppress: i64 = 0
        if directive == 42:
            suppress = 1
            fmt = fmt + 1
            directive = load_i8(format, fmt) & 255
        width: i64 = 0
        while directive >= 48 and directive <= 57:
            if width > 214748364:
                return assigned
            width = width * 10 + directive - 48
            fmt = fmt + 1
            directive = load_i8(format, fmt) & 255

        length: i64 = 0  # none, hh, h, l, ll, j/z/t, L
        size: i64 = 4
        if directive == 104:
            length = 2
            size = 2
            fmt = fmt + 1
            directive = load_i8(format, fmt) & 255
            if directive == 104:
                length = 1
                size = 1
                fmt = fmt + 1
                directive = load_i8(format, fmt) & 255
        elif directive == 108:
            length = 3
            size = 4 if load_i8(target_sys_platform(), 0) == 119 else 8
            fmt = fmt + 1
            directive = load_i8(format, fmt) & 255
            if directive == 108:
                length = 4
                size = 8
                fmt = fmt + 1
                directive = load_i8(format, fmt) & 255
        elif directive == 106 or directive == 122 or directive == 116:
            length = 5
            size = 8
            fmt = fmt + 1
            directive = load_i8(format, fmt) & 255
        elif directive == 76 and long_double_is_double() != 0:
            length = 6
            size = 8
            fmt = fmt + 1
            directive = load_i8(format, fmt) & 255
        if directive == 110:
            if suppress != 0 or width != 0:
                return assigned
            _scan_store_integer(va_arg_ptr(cursor), size, pos)
            converted = 1
            fmt = fmt + 1
            continue
        if directive != 99:
            while _scan_space(load_i8(text, pos) & 255):
                pos = pos + 1
        if load_i8(text, pos) == 0:
            return -1 if converted == 0 else assigned

        if directive == 99 or directive == 115:
            if length != 0:
                return assigned
            if directive == 99 and width == 0:
                width = 1
            consumed: i64 = 0
            while width == 0 or consumed < width:
                ch = load_i8(text, pos + consumed) & 255
                if ch == 0 or (directive == 115 and _scan_space(ch)):
                    break
                consumed = consumed + 1
            if consumed == 0 or (directive == 99 and consumed != width):
                return -1 if converted == 0 else assigned
            if suppress == 0:
                out = va_arg_ptr(cursor)
                memcpy(out, ptr_add(text, pos), consumed)
                if directive == 115:
                    store_i8(out, consumed, 0)
                assigned = assigned + 1
            pos = pos + consumed
            converted = 1
            fmt = fmt + 1
            continue

        base: i64 = 10
        integer: i64 = 0
        floating: i64 = 0
        signed: i64 = 0
        if directive == 100 or directive == 105:
            integer = 1
            signed = 1
            if directive == 105:
                base = 0
        elif directive == 117 or directive == 111 or directive == 120 or directive == 88 or directive == 112:
            integer = 1
            if directive == 111:
                base = 8
            elif directive != 117:
                base = 16
        elif directive == 97 or directive == 65 or directive == 101 or directive == 69 or directive == 102 or directive == 70 or directive == 103 or directive == 71:
            floating = 1
            if length != 0 and length != 3 and length != 6:
                return assigned
        else:
            return assigned
        if directive == 112 and length != 0:
            return assigned
        # Only allocate a terminated bounded copy when a field width actually
        # cuts the input. No unbounded stack allocation from the format.
        source = ptr_add(text, pos)
        scratch = null()
        if width != 0:
            available: i64 = 0
            while available < width and load_i8(source, available) != 0:
                available = available + 1
            if available == width and load_i8(source, available) != 0:
                scratch = malloc(available + 1)
                if ptr_is_null(scratch):
                    pcc_errno_set(12)
                    return -1 if converted == 0 else assigned
                memcpy(scratch, source, available)
                store_i8(scratch, available, 0)
                source = scratch
        store_ptr(end, 0, source)
        number: i64 = 0
        fraction: float = 0.0
        if integer != 0:
            number = _scan_integer(source, end, base, 1 - signed, 0)
        elif floating != 0:
            fraction = _scan_strtod(source, end)
        used: i64 = ptr_diff(load_ptr(end, 0), source)
        if not ptr_is_null(scratch):
            free(scratch)
        if used == 0:
            return assigned
        if suppress == 0:
            destination = va_arg_ptr(cursor)
            if floating != 0:
                if length == 3 or length == 6:
                    store_f64(destination, 0, fraction)
                else:
                    store_f32(destination, f32_narrow(fraction))
            elif directive == 112:
                store_ptr(destination, 0, int_to_ptr(number))
            else:
                _scan_store_integer(destination, size, number)
            assigned = assigned + 1
        pos = pos + used
        converted = 1
        fmt = fmt + 1


@c_abi_typed_export("sscanf", "i32", ("ptr", "ptr"))
@c_abi_variadic_export("sscanf")
def sscanf(text, format) -> i64:
    cursor = va_start()
    result = _scan_string(text, format, cursor)
    va_end(cursor)
    return result


@c_abi_typed_export("vsscanf", "i32", ("ptr", "ptr", "ptr"))
def vsscanf(text, format, ap) -> i64:
    return _scan_string(text, format, va_cursor(ap))
