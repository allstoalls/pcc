"""C library functions of wasm64 programs, which have no system library.

freestanding_linux_libc and its neighbours have the others. These are the
functions that a Linux program otherwise takes from the system's library:
strings, wide characters, calendar time, streams, directories, signals to
itself, and thread objects in a program with one thread. The locale is "C"
with UTF-8 as its multibyte encoding.

References: C17 7.21 to 7.29; POSIX.1-2017; Linux system calls (host.mjs).
"""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_abi_variadic_export, c_double, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    call_void_ptr0, call_void_ptr1, cstr, define_global_i64, define_global_i64_array, f32_narrow, f32_widen, define_global_null_ptr_array,
    define_global_ptr_null, free, function_addr, global_addr, global_load_ptr, load_i32, load_i64, load_i8, load_ptr,
    malloc, memcpy, memmove, memset, null, ptr_add, ptr_diff, ptr_is_null, realloc, stack_alloc, store_i32, store_i64, store_i8,
    store_ptr, strlen, syscall6, va_end, va_start, wrapping_mul_i64,
)

__pcc_freestanding__ = True
__pcc_wasm64_library__ = True

set_errno = extern("pcc_errno_set", (c_int32,), c_void)
breakdown = extern("pcc_time_breakdown", (c_int64, c_int64, c_int64, c_ptr, c_ptr), c_int64)
localtime_r = extern("localtime_r", (c_ptr, c_ptr), c_ptr)
fgetc = extern("fgetc", (c_ptr,), c_int64)
fseek = extern("fseek", (c_ptr, c_int64, c_int32), c_int32)
ftell = extern("ftell", (c_ptr,), c_int64)
format_core = extern("pcc_stdio_format_core", (c_ptr, c_int64, c_ptr, c_ptr, c_ptr), c_int64)
fwrite = extern("fwrite", (c_ptr, c_int64, c_int64, c_ptr), c_int64)
strnlen = extern("strnlen", (c_ptr, c_int64), c_int64)
strchr = extern("strchr", (c_ptr, c_int32), c_ptr)
strrchr = extern("strrchr", (c_ptr, c_int32), c_ptr)
clearerr = extern("clearerr", (c_ptr,), c_void)
scan_tokens = extern("pcc_stdio_scan_tokens", (c_ptr, c_ptr, c_ptr), c_int64)
vfscanf = extern("vfscanf", (c_ptr, c_ptr, c_ptr), c_int32)
directory_open = extern("pcc_linux_directory_open", (c_ptr,), c_ptr)
directory_next = extern("pcc_linux_directory_next", (c_ptr,), c_ptr)
directory_close = extern("pcc_linux_directory_close", (c_ptr,), c_int64)
parse_integer = extern("pcc_strtoint_parse", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
strtod = extern("strtod", (c_ptr, c_ptr), c_double)
strerror = extern("strerror", (c_int32,), c_ptr)
immediate_exit = extern("_exit", (c_int32,), c_void)
run_first_at_exit = extern("pcc_c_run_first_at_exit", (c_ptr,), c_void)

define_global_i64("pcc_wasm64_random_state", 1)
define_global_ptr_null("pcc_wasm64_token_rest")
define_global_i64_array("pcc_wasm64_calendar", 0, 0, 0, 0, 0, 0, 0)
define_global_i64_array("pcc_wasm64_calendar_text", 0, 0, 0, 0)
define_global_null_ptr_array("pcc_wasm64_thread_values", 128)
define_global_i64("pcc_wasm64_thread_keys", 0)
define_global_null_ptr_array("pcc_wasm64_quick_handlers", 32)
define_global_i64("pcc_wasm64_quick_count", 0)
define_global_ptr_null("pcc_wasm64_thread_exit_head")


@c_abi_export("pcc_wasm64_status")
def status(result: i64) -> i64:
    """A system call's result as C reports it."""
    if result < 0:
        set_errno(0 - result)
        return -1
    return result


@c_abi_export("pcc_wasm64_lower")
def lower(byte: i64) -> i64:
    return byte + 32 if byte >= 65 and byte <= 90 else byte


# Strings


@c_abi_export("strncat")
def strncat(target: c_ptr, source: c_ptr, count: i64) -> c_ptr:
    end: i64 = strlen(target)
    index: i64 = 0
    while index < count and load_i8(source, index) != 0:
        store_i8(target, end + index, load_i8(source, index))
        index = index + 1
    store_i8(target, end + index, 0)
    return target


@c_abi_export("strndup")
def strndup(text: c_ptr, count: i64) -> c_ptr:
    size: i64 = strnlen(text, count)
    copy = malloc(size + 1)
    if ptr_is_null(copy):
        set_errno(12)
        return null()
    memcpy(copy, text, size)
    store_i8(copy, size, 0)
    return copy


@c_abi_export("strdup")
def strdup(text: c_ptr) -> c_ptr:
    return strndup(text, strlen(text))


@c_abi_export("strxfrm")
def strxfrm(target: c_ptr, source: c_ptr, count: i64) -> i64:
    size: i64 = strlen(source)
    if size < count:
        memcpy(target, source, size + 1)
    return size


@c_abi_export("stpcpy")
def stpcpy(target: c_ptr, source: c_ptr) -> c_ptr:
    size: i64 = strlen(source)
    memcpy(target, source, size + 1)
    return ptr_add(target, size)


@c_abi_export("stpncpy")
def stpncpy(target: c_ptr, source: c_ptr, count: i64) -> c_ptr:
    size: i64 = strnlen(source, count)
    memcpy(target, source, size)
    memset(ptr_add(target, size), 0, count - size)
    return ptr_add(target, size)


@c_abi_export("strlcpy")
def strlcpy(target: c_ptr, source: c_ptr, count: i64) -> i64:
    size: i64 = strlen(source)
    if count > 0:
        kept: i64 = size if size < count else count - 1
        memcpy(target, source, kept)
        store_i8(target, kept, 0)
    return size


@c_abi_export("strlcat")
def strlcat(target: c_ptr, source: c_ptr, count: i64) -> i64:
    used: i64 = strnlen(target, count)
    if used == count:
        return count + strlen(source)
    return used + strlcpy(ptr_add(target, used), source, count - used)


@c_abi_export("pcc_wasm64_in_set")
def in_set(byte: i64, members: c_ptr) -> bool:
    index: i64 = 0
    while load_i8(members, index) != 0:
        if load_i8(members, index) == byte:
            return True
        index = index + 1
    return False


@c_abi_export("strsep")
def strsep(rest: c_ptr, separators: c_ptr) -> c_ptr:
    start = load_ptr(rest, 0)
    if ptr_is_null(start):
        return null()
    index: i64 = 0
    while load_i8(start, index) != 0 and not in_set(load_i8(start, index), separators):
        index = index + 1
    if load_i8(start, index) == 0:
        store_ptr(rest, 0, null())
    else:
        store_i8(start, index, 0)
        store_ptr(rest, 0, ptr_add(start, index + 1))
    return start


@c_abi_export("strtok_r")
def strtok_r(text: c_ptr, separators: c_ptr, rest: c_ptr) -> c_ptr:
    start = load_ptr(rest, 0) if ptr_is_null(text) else text
    if ptr_is_null(start):
        return null()
    while load_i8(start, 0) != 0 and in_set(load_i8(start, 0), separators):
        start = ptr_add(start, 1)
    if load_i8(start, 0) == 0:
        store_ptr(rest, 0, null())
        return null()
    store_ptr(rest, 0, start)
    return strsep(rest, separators)


@c_abi_export("strtok")
def strtok(text: c_ptr, separators: c_ptr) -> c_ptr:
    return strtok_r(text, separators, global_addr("pcc_wasm64_token_rest"))


@c_abi_typed_export("strncasecmp", "i32", ("ptr", "ptr", "i64"))
def strncasecmp(left: c_ptr, right: c_ptr, count: i64) -> i64:
    index: i64 = 0
    while index < count:
        a: i64 = lower(load_i8(left, index) & 255)
        b: i64 = lower(load_i8(right, index) & 255)
        if a != b:
            return a - b
        if a == 0:
            return 0
        index = index + 1
    return 0


@c_abi_typed_export("strcasecmp", "i32", ("ptr", "ptr"))
def strcasecmp(left: c_ptr, right: c_ptr) -> i64:
    return strncasecmp(left, right, 9223372036854775807)


@c_abi_export("strcasestr")
def strcasestr(text: c_ptr, part: c_ptr) -> c_ptr:
    size: i64 = strlen(part)
    index: i64 = 0
    while True:
        if strncasecmp(ptr_add(text, index), part, size) == 0:
            return ptr_add(text, index)
        if load_i8(text, index) == 0:
            return null()
        index = index + 1


@c_abi_export("memmem")
def memmem(data: c_ptr, size: i64, part: c_ptr, part_size: i64) -> c_ptr:
    start: i64 = 0
    while start + part_size <= size:
        index: i64 = 0
        while index < part_size and load_i8(data, start + index) == load_i8(part, index):
            index = index + 1
        if index == part_size:
            return ptr_add(data, start)
        start = start + 1
    return null()


@c_abi_typed_export("strerror_r", "ptr", ("i32", "ptr", "i64"))
def strerror_r(number: i64, buffer: c_ptr, size: i64) -> c_ptr:
    return strerror(number)


@c_abi_typed_export("pcc_wasm64_narrow_number", "f32", ("f64",))
def narrow_number(value: float) -> float:
    """A parsed number as binary32. It is rounded twice; one that leaves the
    range of the type reports ERANGE."""
    size: float = f32_widen(f32_narrow(value))
    if size != value:
        if size < 0.0:
            size = -size
        if size < 1.1754943508222875e-38 or size > 3.4028234663852886e+38:
            set_errno(34)
    return f32_narrow(value)


@c_abi_typed_export("strtof", "f32", ("ptr", "ptr"))
def strtof(text: c_ptr, end: c_ptr) -> float:
    return narrow_number(strtod(text, end))


@c_abi_export("atof")
def atof(text: c_ptr) -> float:
    return strtod(text, null())


@c_abi_export("imaxabs")
def imaxabs(value: i64) -> i64:
    return 0 - value if value < 0 else value


@c_abi_typed_export("strtoimax", "i64", ("ptr", "ptr", "i32"))
def strtoimax(text: c_ptr, end: c_ptr, base: i64) -> i64:
    return parse_integer(text, end, base, 0)


@c_abi_typed_export("strtoumax", "i64", ("ptr", "ptr", "i32"))
def strtoumax(text: c_ptr, end: c_ptr, base: i64) -> i64:
    return parse_integer(text, end, base, 1)


@c_abi_typed_export("index", "ptr", ("ptr", "i32"))
def index_of(text: c_ptr, byte: i64) -> c_ptr:
    return strchr(text, byte)


@c_abi_typed_export("rindex", "ptr", ("ptr", "i32"))
def last_index_of(text: c_ptr, byte: i64) -> c_ptr:
    return strrchr(text, byte)


@c_abi_export("bcopy")
def bcopy(source: c_ptr, target: c_ptr, count: i64) -> None:
    memmove(target, source, count)


# Pseudo-random numbers: the 64-bit generator of Knuth's MMIX, high bits.


@c_abi_typed_export("srand", "void", ("u32",))
def srand(seed: i64) -> None:
    store_i64(global_addr("pcc_wasm64_random_state"), 0, seed)


@c_abi_typed_export("rand", "i32", ())
def rand() -> i64:
    state = global_addr("pcc_wasm64_random_state")
    store_i64(state, 0, wrapping_mul_i64(load_i64(state, 0) ^ 7046029254386353131, 6364136223846793005))
    return (load_i64(state, 0) >> 33) & 2147483647


# Wide and multibyte characters. A conversion state keeps the bytes of an
# unfinished character: their number, then the bytes from the first.


@c_abi_export("mbrtowc")
def mbrtowc(target: c_ptr, text: c_ptr, count: i64, state: c_ptr) -> i64:
    if ptr_is_null(state):
        state = global_addr("pcc_wasm64_multibyte_state")
    if ptr_is_null(text):
        return mbrtowc(null(), cstr(""), 1, state)
    held: i64 = load_i32(state, 0)
    value: i64 = load_i32(state, 4)
    index: i64 = 0
    while index < count:
        byte: i64 = load_i8(text, index) & 255
        index = index + 1
        if held == 0:
            if byte < 128:
                if not ptr_is_null(target):
                    store_i32(target, 0, byte)
                return 0 if byte == 0 else index
            if byte < 194 or byte > 244:
                set_errno(84)
                return -1
            held = 1
            value = byte & 31
            if byte >= 224:
                held = 2
                value = byte & 15
            if byte >= 240:
                held = 3
                value = byte & 7
            # The size of the whole character, above the number of bytes left.
            held = held | held << 4
            continue
        size: i64 = held >> 4
        left: i64 = held & 15
        value = value << 6 | byte & 63
        bad: bool = (byte & 192) != 128
        if left == size and size == 2 and (value < 32 or value >= 864 and value < 896):
            bad = True
        if left == size and size == 3 and (value < 16 or value >= 272):
            bad = True
        if bad:
            store_i64(state, 0, 0)
            set_errno(84)
            return -1
        left = left - 1
        if left == 0:
            store_i64(state, 0, 0)
            if not ptr_is_null(target):
                store_i32(target, 0, value)
            return index
        held = size << 4 | left
    store_i32(state, 0, held)
    store_i32(state, 4, value)
    return -2


define_global_i64("pcc_wasm64_multibyte_state", 0)


@c_abi_typed_export("wcrtomb", "i64", ("ptr", "i32", "ptr"))
def wcrtomb(target: c_ptr, value: i64, state: c_ptr) -> i64:
    if ptr_is_null(target):
        return 1
    if value >= 0 and value < 128:
        store_i8(target, 0, value)
        return 1
    if value >= 0 and value < 2048:
        store_i8(target, 0, 192 | value >> 6)
        store_i8(target, 1, 128 | value & 63)
        return 2
    if value >= 0 and value < 65536 and (value < 55296 or value > 57343):
        store_i8(target, 0, 224 | value >> 12)
        store_i8(target, 1, 128 | value >> 6 & 63)
        store_i8(target, 2, 128 | value & 63)
        return 3
    if value >= 65536 and value < 1114112:
        store_i8(target, 0, 240 | value >> 18)
        store_i8(target, 1, 128 | value >> 12 & 63)
        store_i8(target, 2, 128 | value >> 6 & 63)
        store_i8(target, 3, 128 | value & 63)
        return 4
    set_errno(84)
    return -1


@c_abi_typed_export("mbsinit", "i32", ("ptr",))
def mbsinit(state: c_ptr) -> i64:
    return 1 if ptr_is_null(state) or load_i32(state, 0) == 0 else 0


@c_abi_export("mbrlen")
def mbrlen(text: c_ptr, count: i64, state: c_ptr) -> i64:
    if ptr_is_null(state):
        state = global_addr("pcc_wasm64_multibyte_state")
    return mbrtowc(null(), text, count, state)


@c_abi_typed_export("mbtowc", "i32", ("ptr", "ptr", "i64"))
def mbtowc(target: c_ptr, text: c_ptr, count: i64) -> i64:
    if ptr_is_null(text):
        return 0
    state = stack_alloc(8)
    store_i64(state, 0, 0)
    result: i64 = mbrtowc(target, text, count, state)
    return -1 if result < 0 else result


@c_abi_typed_export("mblen", "i32", ("ptr", "i64"))
def mblen(text: c_ptr, count: i64) -> i64:
    return mbtowc(null(), text, count)


@c_abi_typed_export("wctomb", "i32", ("ptr", "i32"))
def wctomb(target: c_ptr, value: i64) -> i64:
    if ptr_is_null(target):
        return 0
    return wcrtomb(target, value, null())


@c_abi_typed_export("btowc", "i32", ("i32",))
def btowc(byte: i64) -> i64:
    return byte if byte >= 0 and byte < 128 else -1


@c_abi_typed_export("wctob", "i32", ("i32",))
def wctob(value: i64) -> i64:
    return value if value >= 0 and value < 128 else -1


@c_abi_export("mbsrtowcs")
def mbsrtowcs(target: c_ptr, source: c_ptr, count: i64, state: c_ptr) -> i64:
    text = load_ptr(source, 0)
    value = stack_alloc(4)
    done: i64 = 0
    while ptr_is_null(target) or done < count:
        used: i64 = mbrtowc(value, text, 4, state)
        if used < 0:
            if not ptr_is_null(target):
                store_ptr(source, 0, text)
            return -1
        if not ptr_is_null(target):
            store_i32(target, done * 4, load_i32(value, 0))
        if used == 0:
            if not ptr_is_null(target):
                store_ptr(source, 0, null())
            return done
        text = ptr_add(text, used)
        done = done + 1
    store_ptr(source, 0, text)
    return done


@c_abi_export("wcsrtombs")
def wcsrtombs(target: c_ptr, source: c_ptr, count: i64, state: c_ptr) -> i64:
    text = load_ptr(source, 0)
    bytes_out = stack_alloc(8)
    done: i64 = 0
    while True:
        value: i64 = load_i32(text, 0)
        used: i64 = wcrtomb(bytes_out, value, state)
        if used < 0:
            if not ptr_is_null(target):
                store_ptr(source, 0, text)
            return -1
        if not ptr_is_null(target):
            if done + used > count:
                store_ptr(source, 0, text)
                return done
            memcpy(ptr_add(target, done), bytes_out, used)
        if value == 0:
            if not ptr_is_null(target):
                store_ptr(source, 0, null())
            return done
        done = done + used
        text = ptr_add(text, 4)


@c_abi_export("mbstowcs")
def mbstowcs(target: c_ptr, text: c_ptr, count: i64) -> i64:
    source = stack_alloc(8)
    store_ptr(source, 0, text)
    state = stack_alloc(8)
    store_i64(state, 0, 0)
    return mbsrtowcs(target, source, count, state)


@c_abi_export("wcstombs")
def wcstombs(target: c_ptr, text: c_ptr, count: i64) -> i64:
    source = stack_alloc(8)
    store_ptr(source, 0, text)
    return wcsrtombs(target, source, count, null())


@c_abi_export("wcslen")
def wcslen(text: c_ptr) -> i64:
    index: i64 = 0
    while load_i32(text, index * 4) != 0:
        index = index + 1
    return index


@c_abi_export("wmemcpy")
def wmemcpy(target: c_ptr, source: c_ptr, count: i64) -> c_ptr:
    memcpy(target, source, count * 4)
    return target


@c_abi_typed_export("wmemset", "ptr", ("ptr", "i32", "i64"))
def wmemset(target: c_ptr, value: i64, count: i64) -> c_ptr:
    index: i64 = 0
    while index < count:
        store_i32(target, index * 4, value)
        index = index + 1
    return target


@c_abi_typed_export("wmemcmp", "i32", ("ptr", "ptr", "i64"))
def wmemcmp(left: c_ptr, right: c_ptr, count: i64) -> i64:
    index: i64 = 0
    while index < count:
        if load_i32(left, index * 4) != load_i32(right, index * 4):
            return -1 if load_i32(left, index * 4) < load_i32(right, index * 4) else 1
        index = index + 1
    return 0


@c_abi_typed_export("wmemchr", "ptr", ("ptr", "i32", "i64"))
def wmemchr(text: c_ptr, value: i64, count: i64) -> c_ptr:
    index: i64 = 0
    while index < count:
        if load_i32(text, index * 4) == value:
            return ptr_add(text, index * 4)
        index = index + 1
    return null()


@c_abi_export("wcscpy")
def wcscpy(target: c_ptr, source: c_ptr) -> c_ptr:
    return wmemcpy(target, source, wcslen(source) + 1)


@c_abi_export("wcsncpy")
def wcsncpy(target: c_ptr, source: c_ptr, count: i64) -> c_ptr:
    index: i64 = 0
    while index < count and load_i32(source, index * 4) != 0:
        store_i32(target, index * 4, load_i32(source, index * 4))
        index = index + 1
    wmemset(ptr_add(target, index * 4), 0, count - index)
    return target


@c_abi_export("wcscat")
def wcscat(target: c_ptr, source: c_ptr) -> c_ptr:
    wcscpy(ptr_add(target, wcslen(target) * 4), source)
    return target


@c_abi_typed_export("wcsncmp", "i32", ("ptr", "ptr", "i64"))
def wcsncmp(left: c_ptr, right: c_ptr, count: i64) -> i64:
    index: i64 = 0
    while index < count:
        a: i64 = load_i32(left, index * 4)
        b: i64 = load_i32(right, index * 4)
        if a != b:
            return -1 if a < b else 1
        if a == 0:
            return 0
        index = index + 1
    return 0


@c_abi_typed_export("wcscmp", "i32", ("ptr", "ptr"))
def wcscmp(left: c_ptr, right: c_ptr) -> i64:
    return wcsncmp(left, right, 9223372036854775807)


@c_abi_typed_export("wcschr", "ptr", ("ptr", "i32"))
def wcschr(text: c_ptr, value: i64) -> c_ptr:
    return wmemchr(text, value, wcslen(text) + 1)


@c_abi_typed_export("wcsrchr", "ptr", ("ptr", "i32"))
def wcsrchr(text: c_ptr, value: i64) -> c_ptr:
    index: i64 = wcslen(text)
    while index >= 0:
        if load_i32(text, index * 4) == value:
            return ptr_add(text, index * 4)
        index = index - 1
    return null()


@c_abi_export("pcc_wasm64_wide_span")
def wide_span(text: c_ptr, members: c_ptr, wanted: bool) -> i64:
    size: i64 = wcslen(members)
    index: i64 = 0
    while load_i32(text, index * 4) != 0:
        if (not ptr_is_null(wmemchr(members, load_i32(text, index * 4), size))) != wanted:
            break
        index = index + 1
    return index


@c_abi_export("wcsspn")
def wcsspn(text: c_ptr, members: c_ptr) -> i64:
    return wide_span(text, members, True)


@c_abi_export("wcscspn")
def wcscspn(text: c_ptr, members: c_ptr) -> i64:
    return wide_span(text, members, False)


@c_abi_export("wcspbrk")
def wcspbrk(text: c_ptr, members: c_ptr) -> c_ptr:
    index: i64 = wcscspn(text, members)
    return null() if load_i32(text, index * 4) == 0 else ptr_add(text, index * 4)


@c_abi_export("wcsstr")
def wcsstr(text: c_ptr, part: c_ptr) -> c_ptr:
    size: i64 = wcslen(part)
    index: i64 = 0
    while True:
        if wcsncmp(ptr_add(text, index * 4), part, size) == 0:
            return ptr_add(text, index * 4)
        if load_i32(text, index * 4) == 0:
            return null()
        index = index + 1


@c_abi_export("pcc_wasm64_narrow")
def narrow(text: c_ptr) -> c_ptr:
    """The leading ASCII characters of a wide string, for the number parsers."""
    size: i64 = 0
    while load_i32(text, size * 4) > 0 and load_i32(text, size * 4) < 128:
        size = size + 1
    copy = malloc(size + 1)
    if ptr_is_null(copy):
        return cstr("")
    index: i64 = 0
    while index < size:
        store_i8(copy, index, load_i32(text, index * 4))
        index = index + 1
    store_i8(copy, size, 0)
    return copy


@c_abi_export("pcc_wasm64_wide_integer")
def wide_integer(text: c_ptr, end: c_ptr, base: i64, unsigned: i64) -> i64:
    copy = narrow(text)
    stop = stack_alloc(8)
    value: i64 = parse_integer(copy, stop, base, unsigned)
    if not ptr_is_null(end):
        store_ptr(end, 0, ptr_add(text, ptr_diff(load_ptr(stop, 0), copy) * 4))
    if load_i8(copy, 0) != 0:
        free(copy)
    return value


@c_abi_typed_export("wcstol", "i64", ("ptr", "ptr", "i32"))
def wcstol(text: c_ptr, end: c_ptr, base: i64) -> i64:
    return wide_integer(text, end, base, 0)


@c_abi_typed_export("wcstoll", "i64", ("ptr", "ptr", "i32"))
def wcstoll(text: c_ptr, end: c_ptr, base: i64) -> i64:
    return wide_integer(text, end, base, 0)


@c_abi_typed_export("wcstoul", "i64", ("ptr", "ptr", "i32"))
def wcstoul(text: c_ptr, end: c_ptr, base: i64) -> i64:
    return wide_integer(text, end, base, 1)


@c_abi_typed_export("wcstoull", "i64", ("ptr", "ptr", "i32"))
def wcstoull(text: c_ptr, end: c_ptr, base: i64) -> i64:
    return wide_integer(text, end, base, 1)


@c_abi_export("wcstod")
def wcstod(text: c_ptr, end: c_ptr) -> float:
    copy = narrow(text)
    stop = stack_alloc(8)
    value: float = strtod(copy, stop)
    if not ptr_is_null(end):
        store_ptr(end, 0, ptr_add(text, ptr_diff(load_ptr(stop, 0), copy) * 4))
    if load_i8(copy, 0) != 0:
        free(copy)
    return value


@c_abi_typed_export("wcstof", "f32", ("ptr", "ptr"))
def wcstof(text: c_ptr, end: c_ptr) -> float:
    return narrow_number(wcstod(text, end))


@c_abi_export("wmemmove")
def wmemmove(target: c_ptr, source: c_ptr, count: i64) -> c_ptr:
    memmove(target, source, count * 4)
    return target


@c_abi_export("wcsncat")
def wcsncat(target: c_ptr, source: c_ptr, count: i64) -> c_ptr:
    end = ptr_add(target, wcslen(target) * 4)
    wcsncpy(end, source, count)
    size: i64 = wcslen(source)
    store_i32(end, (size if size < count else count) * 4, 0)
    return target


@c_abi_typed_export("wcscoll", "i32", ("ptr", "ptr"))
def wcscoll(left: c_ptr, right: c_ptr) -> i64:
    return wcscmp(left, right)


@c_abi_export("wcstok")
def wcstok(text: c_ptr, separators: c_ptr, rest: c_ptr) -> c_ptr:
    start = load_ptr(rest, 0) if ptr_is_null(text) else text
    if ptr_is_null(start):
        return null()
    start = ptr_add(start, wcsspn(start, separators) * 4)
    if load_i32(start, 0) == 0:
        store_ptr(rest, 0, null())
        return null()
    end = ptr_add(start, wcscspn(start, separators) * 4)
    if load_i32(end, 0) == 0:
        store_ptr(rest, 0, null())
    else:
        store_i32(end, 0, 0)
        store_ptr(rest, 0, ptr_add(end, 4))
    return start


@c_abi_typed_export("fputwc", "i32", ("i32", "ptr"))
def fputwc(value: i64, stream: c_ptr) -> i64:
    encoded = stack_alloc(8)
    size: i64 = wcrtomb(encoded, value, null())
    if size < 0 or fwrite(encoded, 1, size, stream) != size:
        return -1
    return value


@c_abi_typed_export("putwc", "i32", ("i32", "ptr"))
def putwc(value: i64, stream: c_ptr) -> i64:
    return fputwc(value, stream)


@c_abi_typed_export("putwchar", "i32", ("i32",))
def putwchar(value: i64) -> i64:
    return fputwc(value, global_load_ptr("stdout"))


@c_abi_typed_export("fputws", "i32", ("ptr", "ptr"))
def fputws(text: c_ptr, stream: c_ptr) -> i64:
    index: i64 = 0
    while load_i32(text, index * 4) != 0:
        if fputwc(load_i32(text, index * 4), stream) < 0:
            return -1
        index = index + 1
    return 0


# Calendar time


@c_abi_export("gmtime_r")
def gmtime_r(clock: c_ptr, output: c_ptr) -> c_ptr:
    if breakdown(load_i64(clock, 0), 0, 0, cstr("GMT"), output) != 0:
        set_errno(75)
        return null()
    return output


@c_abi_export("gmtime")
def gmtime(clock: c_ptr) -> c_ptr:
    return gmtime_r(clock, global_addr("pcc_wasm64_calendar"))


@c_abi_export("pcc_wasm64_seconds")
def seconds_of(fields: c_ptr) -> i64:
    """The seconds since 1970 of a date and time in UTC; fields may overflow."""
    month: i64 = load_i32(fields, 16)
    year: i64 = load_i32(fields, 20) + 1900 + month // 12
    month = month % 12
    # Days since 1 March of year 0: the leap day then ends a year.
    shifted: i64 = (month + 10) % 12
    if month < 2:
        year = year - 1
    days: i64 = 365 * year + year // 4 - year // 100 + year // 400
    days = days + (153 * shifted + 2) // 5 + load_i32(fields, 12) - 1 - 719468
    return ((days * 24 + load_i32(fields, 8)) * 60 + load_i32(fields, 4)) * 60 + load_i32(fields, 0)


@c_abi_export("timegm")
def timegm(fields: c_ptr) -> i64:
    clock = stack_alloc(8)
    store_i64(clock, 0, seconds_of(fields))
    if ptr_is_null(gmtime_r(clock, fields)):
        return -1
    return load_i64(clock, 0)


@c_abi_export("mktime")
def mktime(fields: c_ptr) -> i64:
    wanted: i64 = seconds_of(fields)
    daylight: i64 = load_i32(fields, 32)
    clock = stack_alloc(8)
    store_i64(clock, 0, wanted)
    local = stack_alloc(56)
    # The offset of the zone depends on the time that is being looked for.
    turn: i64 = 0
    while turn < 3:
        if ptr_is_null(localtime_r(clock, local)):
            return -1
        store_i64(clock, 0, wanted - load_i64(local, 40))
        turn = turn + 1
    if ptr_is_null(localtime_r(clock, local)):
        return -1
    if daylight >= 0 and (daylight > 0) != (load_i32(local, 32) > 0):
        store_i64(clock, 0, load_i64(clock, 0) + (3600 if load_i32(local, 32) > 0 else -3600))
        if ptr_is_null(localtime_r(clock, local)):
            return -1
    memcpy(fields, local, 56)
    return load_i64(clock, 0)


@c_abi_export("pcc_wasm64_digits")
def digits(target: c_ptr, value: i64, width: i64, fill: i64) -> None:
    index: i64 = width - 1
    first: bool = True
    while index >= 0:
        store_i8(target, index, 48 + value % 10 if value > 0 or first else fill)
        value = value // 10
        first = False
        index = index - 1


@c_abi_export("asctime")
def asctime(fields: c_ptr) -> c_ptr:
    text = global_addr("pcc_wasm64_calendar_text")
    memcpy(text, cstr("??? ???  0 00:00:00 0000\n"), 26)
    day: i64 = load_i32(fields, 24)
    month: i64 = load_i32(fields, 16)
    year: i64 = load_i32(fields, 20) + 1900
    if day >= 0 and day < 7:
        memcpy(text, ptr_add(cstr("SunMonTueWedThuFriSat"), day * 3), 3)
    if month >= 0 and month < 12:
        memcpy(ptr_add(text, 4), ptr_add(cstr("JanFebMarAprMayJunJulAugSepOctNovDec"), month * 3), 3)
    if year < 0 or year > 9999:
        set_errno(75)
        return null()
    digits(ptr_add(text, 8), load_i32(fields, 12), 2, 32)
    digits(ptr_add(text, 11), load_i32(fields, 8), 2, 48)
    digits(ptr_add(text, 14), load_i32(fields, 4), 2, 48)
    digits(ptr_add(text, 17), load_i32(fields, 0), 2, 48)
    digits(ptr_add(text, 20), year, 4, 48)
    return text


@c_abi_export("ctime")
def ctime(clock: c_ptr) -> c_ptr:
    fields = localtime_r(clock, global_addr("pcc_wasm64_calendar"))
    return null() if ptr_is_null(fields) else asctime(fields)


@c_abi_typed_export("clock_gettime", "i32", ("i32", "ptr"))
def clock_gettime(clock: i64, output: c_ptr) -> i64:
    return status(syscall6(228, clock, output, 0, 0, 0, 0))


@c_abi_typed_export("clock_getres", "i32", ("i32", "ptr"))
def clock_getres(clock: i64, output: c_ptr) -> i64:
    return status(syscall6(229, clock, output, 0, 0, 0, 0))


@c_abi_typed_export("sleep", "u32", ("u32",))
def sleep(seconds: i64) -> i64:
    length = stack_alloc(16)
    store_i64(length, 0, seconds)
    store_i64(length, 8, 0)
    syscall6(35, length, 0, 0, 0, 0, 0)
    return 0


# Streams


@c_abi_typed_export("getchar", "i32", ())
def getchar() -> i64:
    return fgetc(global_load_ptr("stdin"))


@c_abi_typed_export("scanf", "i32", ("ptr",))
@c_abi_variadic_export("scanf")
def scanf(form: c_ptr) -> i64:
    cursor = va_start()
    result: i64 = scan_tokens(global_load_ptr("stdin"), form, cursor)
    va_end(cursor)
    return result


@c_abi_typed_export("vscanf", "i32", ("ptr", "ptr"))
def vscanf(form: c_ptr, arguments: c_ptr) -> i64:
    return vfscanf(global_load_ptr("stdin"), form, arguments)


@c_abi_typed_export("dprintf", "i32", ("i32", "ptr"))
@c_abi_variadic_export("dprintf")
def dprintf(descriptor: i64, form: c_ptr) -> i64:
    cursor = va_start()
    size: i64 = format_core(null(), 0, null(), form, cursor)
    va_end(cursor)
    if size < 0:
        return -1
    text = malloc(size + 1)
    if ptr_is_null(text):
        set_errno(12)
        return -1
    cursor = va_start()
    format_core(text, size + 1, null(), form, cursor)
    va_end(cursor)
    done: i64 = 0
    while done < size:
        written: i64 = syscall6(1, descriptor, ptr_add(text, done), size - done, 0, 0, 0)
        if written < 0:
            done = status(written)
            break
        done = done + written
    free(text)
    return done


@c_abi_typed_export("rewind", "void", ("ptr",))
def rewind(stream: c_ptr) -> None:
    fseek(stream, 0, 0)
    clearerr(stream)


@c_abi_typed_export("fseeko", "i32", ("ptr", "i64", "i32"))
def fseeko(stream: c_ptr, offset: i64, whence: i64) -> i64:
    return fseek(stream, offset, whence)


@c_abi_export("ftello")
def ftello(stream: c_ptr) -> i64:
    return ftell(stream)


@c_abi_typed_export("fgetpos", "i32", ("ptr", "ptr"))
def fgetpos(stream: c_ptr, position: c_ptr) -> i64:
    place: i64 = ftell(stream)
    if place < 0:
        return -1
    store_i64(position, 0, place)
    return 0


@c_abi_typed_export("fsetpos", "i32", ("ptr", "ptr"))
def fsetpos(stream: c_ptr, position: c_ptr) -> i64:
    return fseek(stream, load_i64(position, 0), 0)


@c_abi_typed_export("setvbuf", "i32", ("ptr", "ptr", "i32", "i64"))
def setvbuf(stream: c_ptr, buffer: c_ptr, mode: i64, size: i64) -> i64:
    # The standard lets a stream keep its own way of buffering.
    return 0 if mode >= 0 and mode <= 2 else -1


@c_abi_typed_export("setbuf", "void", ("ptr", "ptr"))
def setbuf(stream: c_ptr, buffer: c_ptr) -> None:
    return


@c_abi_typed_export("getdelim", "i64", ("ptr", "ptr", "i32", "ptr"))
def getdelim(line: c_ptr, capacity: c_ptr, delimiter: i64, stream: c_ptr) -> i64:
    buffer = load_ptr(line, 0)
    room: i64 = 0 if ptr_is_null(buffer) else load_i64(capacity, 0)
    used: i64 = 0
    while True:
        byte: i64 = fgetc(stream)
        if byte < 0:
            if used == 0:
                return -1
            break
        if used + 2 > room:
            room = room * 2 + 120
            buffer = realloc(buffer, room)
            if ptr_is_null(buffer):
                set_errno(12)
                return -1
            store_ptr(line, 0, buffer)
            store_i64(capacity, 0, room)
        store_i8(buffer, used, byte)
        used = used + 1
        if byte == delimiter:
            break
    store_i8(buffer, used, 0)
    return used


@c_abi_export("getline")
def getline(line: c_ptr, capacity: c_ptr, stream: c_ptr) -> i64:
    return getdelim(line, capacity, 10, stream)


# Files and directories


@c_abi_typed_export("rename", "i32", ("ptr", "ptr"))
def rename(source: c_ptr, target: c_ptr) -> i64:
    return status(syscall6(82, source, target, 0, 0, 0, 0))


@c_abi_typed_export("chdir", "i32", ("ptr",))
def chdir(path: c_ptr) -> i64:
    return status(syscall6(80, path, 0, 0, 0, 0, 0))


@c_abi_typed_export("dup", "i32", ("i32",))
def dup(descriptor: i64) -> i64:
    return status(syscall6(32, descriptor, 0, 0, 0, 0, 0))


@c_abi_typed_export("dup2", "i32", ("i32", "i32"))
def dup2(descriptor: i64, wanted: i64) -> i64:
    return status(syscall6(33, descriptor, wanted, 0, 0, 0, 0))


@c_abi_typed_export("getentropy", "i32", ("ptr", "i64"))
def getentropy(target: c_ptr, size: i64) -> i64:
    if size > 256:
        set_errno(5)
        return -1
    return 0 if status(syscall6(318, target, size, 0, 0, 0, 0)) == size else -1


@c_abi_export("pcc_wasm64_temporary_name")
def temporary_name(name: c_ptr) -> bool:
    """Replace the six X at the end of a name."""
    size: i64 = strlen(name)
    chosen = stack_alloc(8)
    syscall6(318, chosen, 8, 0, 0, 0, 0)
    index: i64 = 0
    while index < 6:
        if size < 6 or load_i8(name, size - 6 + index) != 88:
            return False
        store_i8(name, size - 6 + index, 97 + (load_i8(chosen, index) & 255) % 26)
        index = index + 1
    return True


@c_abi_export("pcc_wasm64_temporary")
def temporary(name: c_ptr, directory: bool) -> i64:
    size: i64 = strlen(name)
    turn: i64 = 0
    while turn < 100:
        if not temporary_name(name):
            set_errno(22)
            return -1
        # O_RDWR | O_CREAT | O_EXCL
        result: i64 = syscall6(83, name, 448, 0, 0, 0, 0) if directory else syscall6(2, name, 194, 384, 0, 0, 0)
        if result != -17:
            return status(result)
        memset(ptr_add(name, size - 6), 88, 6)
        turn = turn + 1
    set_errno(17)
    return -1


@c_abi_typed_export("mkstemp", "i32", ("ptr",))
def mkstemp(name: c_ptr) -> i64:
    return temporary(name, False)


@c_abi_export("mkdtemp")
def mkdtemp(name: c_ptr) -> c_ptr:
    return null() if temporary(name, True) < 0 else name


@c_abi_typed_export("getppid", "i32", ())
def getppid() -> i64:
    return 0


@c_abi_typed_export("getuid", "u32", ())
def getuid() -> i64:
    return syscall6(102, 0, 0, 0, 0, 0, 0)


@c_abi_typed_export("getgid", "u32", ())
def getgid() -> i64:
    return syscall6(104, 0, 0, 0, 0, 0, 0)


# DIR: the owned stream, then the current struct dirent (inode, offset,
# record size, type at 18, name at 19).


@c_abi_export("opendir")
def opendir(path: c_ptr) -> c_ptr:
    stream = directory_open(path)
    if ptr_is_null(stream):
        return null()
    directory = malloc(296)
    if ptr_is_null(directory):
        directory_close(stream)
        set_errno(12)
        return null()
    store_ptr(directory, 0, stream)
    return directory


@c_abi_export("readdir")
def readdir(directory: c_ptr) -> c_ptr:
    name = directory_next(load_ptr(directory, 0))
    if ptr_is_null(name):
        return null()
    # The kernel's record has the layout of struct dirent.
    entry = ptr_add(directory, 8)
    size: i64 = strlen(name)
    memcpy(entry, ptr_add(name, -19), 19 + (size if size < 255 else 255))
    store_i8(entry, 19 + (size if size < 255 else 255), 0)
    return entry


@c_abi_typed_export("closedir", "i32", ("ptr",))
def closedir(directory: c_ptr) -> i64:
    result: i64 = directory_close(load_ptr(directory, 0))
    free(directory)
    return 0 if result == 0 else -1


# Signals that the program sends itself


@c_abi_typed_export("raise", "i32", ("i32",))
def raise_signal(number: i64) -> i64:
    return status(syscall6(234, 1, 1, number, 0, 0, 0))


@c_abi_typed_export("kill", "i32", ("i32", "i32"))
def kill(process: i64, number: i64) -> i64:
    return status(syscall6(62, process, number, 0, 0, 0, 0))


@c_abi_typed_export("sigprocmask", "i32", ("i32", "ptr", "ptr"))
def sigprocmask(how: i64, wanted: c_ptr, old: c_ptr) -> i64:
    if not ptr_is_null(old):
        memset(old, 0, 128)
    return status(syscall6(14, how, wanted, old, 8, 0, 0))


@c_abi_typed_export("pthread_sigmask", "i32", ("i32", "ptr", "ptr"))
def pthread_sigmask(how: i64, wanted: c_ptr, old: c_ptr) -> i64:
    return 0 if sigprocmask(how, wanted, old) == 0 else 22


@c_abi_typed_export("sigpending", "i32", ("ptr",))
def sigpending(pending: c_ptr) -> i64:
    memset(pending, 0, 128)
    return status(syscall6(127, pending, 8, 0, 0, 0, 0))


# The end of the program


@c_abi_typed_export("at_quick_exit", "i32", ("ptr",))
def at_quick_exit(handler: c_ptr) -> i64:
    count = global_addr("pcc_wasm64_quick_count")
    if load_i64(count, 0) == 32:
        return -1
    store_ptr(global_addr("pcc_wasm64_quick_handlers"), load_i64(count, 0) * 8, handler)
    store_i64(count, 0, load_i64(count, 0) + 1)
    return 0


@c_abi_typed_export("quick_exit", "void", ("i32",))
def quick_exit(code: i64) -> None:
    count = global_addr("pcc_wasm64_quick_count")
    while load_i64(count, 0) > 0:
        store_i64(count, 0, load_i64(count, 0) - 1)
        call_void_ptr0(load_ptr(global_addr("pcc_wasm64_quick_handlers"), load_i64(count, 0) * 8))
    immediate_exit(code)


@c_abi_typed_export("system", "i32", ("ptr",))
def system(command: c_ptr) -> i64:
    # There is no command processor.
    if ptr_is_null(command):
        return 0
    set_errno(38)
    return -1


# Thread objects of a program with one thread


@c_abi_export("pcc_wasm64_thread_objects_end")
def thread_objects_end() -> None:
    head = global_addr("pcc_wasm64_thread_exit_head")
    while not ptr_is_null(load_ptr(head, 0)):
        node = load_ptr(head, 0)
        store_ptr(head, 0, load_ptr(node, 0))
        call_void_ptr1(load_ptr(node, 8), load_ptr(node, 16))
        free(node)


@c_abi_typed_export("__cxa_thread_atexit_impl", "i32", ("ptr", "ptr", "ptr"))
def thread_atexit(destructor: c_ptr, value: c_ptr, library: c_ptr) -> i64:
    """End a thread_local object: before any object of static storage ends."""
    node = malloc(24)
    if ptr_is_null(node):
        return -1
    head = global_addr("pcc_wasm64_thread_exit_head")
    store_ptr(node, 0, load_ptr(head, 0))
    store_ptr(node, 8, destructor)
    store_ptr(node, 16, value)
    store_ptr(head, 0, node)
    run_first_at_exit(function_addr("pcc_wasm64_thread_objects_end"))
    return 0


@c_abi_typed_export("pthread_self", "i64", ())
def pthread_self() -> i64:
    return 1


@c_abi_typed_export("pthread_equal", "i32", ("i64", "i64"))
def pthread_equal(left: i64, right: i64) -> i64:
    return 1 if left == right else 0


@c_abi_typed_export("pthread_key_create", "i32", ("ptr", "ptr"))
def pthread_key_create(key: c_ptr, destructor: c_ptr) -> i64:
    # The program's only thread ends with the program, which runs no destructor.
    count = global_addr("pcc_wasm64_thread_keys")
    if load_i64(count, 0) == 128:
        return 11
    store_i32(key, 0, load_i64(count, 0))
    store_i64(count, 0, load_i64(count, 0) + 1)
    return 0


@c_abi_typed_export("pthread_key_delete", "i32", ("u32",))
def pthread_key_delete(key: i64) -> i64:
    if key >= 128:
        return 22
    store_ptr(global_addr("pcc_wasm64_thread_values"), key * 8, null())
    return 0


@c_abi_typed_export("pthread_getspecific", "ptr", ("u32",))
def pthread_getspecific(key: i64) -> c_ptr:
    return null() if key >= 128 else load_ptr(global_addr("pcc_wasm64_thread_values"), key * 8)


@c_abi_typed_export("pthread_setspecific", "i32", ("u32", "ptr"))
def pthread_setspecific(key: i64, value: c_ptr) -> i64:
    if key >= 128:
        return 22
    store_ptr(global_addr("pcc_wasm64_thread_values"), key * 8, value)
    return 0


@c_abi_typed_export("pthread_once", "i32", ("ptr", "ptr"))
def pthread_once(state: c_ptr, function: c_ptr) -> i64:
    if load_i32(state, 0) == 0:
        store_i32(state, 0, 1)
        call_void_ptr0(function)
    return 0


# A read-write lock at 0: the number of readers, or -1 for a writer. What
# would wait for another thread can never go on.


@c_abi_typed_export("pthread_rwlock_init", "i32", ("ptr", "ptr"))
def pthread_rwlock_init(lock: c_ptr, attributes: c_ptr) -> i64:
    store_i64(lock, 0, 0)
    return 0


@c_abi_typed_export("pthread_rwlock_destroy", "i32", ("ptr",))
def pthread_rwlock_destroy(lock: c_ptr) -> i64:
    return 0 if load_i64(lock, 0) == 0 else 16


@c_abi_typed_export("pthread_rwlock_tryrdlock", "i32", ("ptr",))
def pthread_rwlock_tryrdlock(lock: c_ptr) -> i64:
    if load_i64(lock, 0) < 0:
        return 16
    store_i64(lock, 0, load_i64(lock, 0) + 1)
    return 0


@c_abi_typed_export("pthread_rwlock_trywrlock", "i32", ("ptr",))
def pthread_rwlock_trywrlock(lock: c_ptr) -> i64:
    if load_i64(lock, 0) != 0:
        return 16
    store_i64(lock, 0, -1)
    return 0


@c_abi_typed_export("pthread_rwlock_rdlock", "i32", ("ptr",))
def pthread_rwlock_rdlock(lock: c_ptr) -> i64:
    return 0 if pthread_rwlock_tryrdlock(lock) == 0 else 35


@c_abi_typed_export("pthread_rwlock_wrlock", "i32", ("ptr",))
def pthread_rwlock_wrlock(lock: c_ptr) -> i64:
    return 0 if pthread_rwlock_trywrlock(lock) == 0 else 35


@c_abi_typed_export("pthread_rwlock_unlock", "i32", ("ptr",))
def pthread_rwlock_unlock(lock: c_ptr) -> i64:
    held: i64 = load_i64(lock, 0)
    if held == 0:
        return 1
    store_i64(lock, 0, 0 if held < 0 else held - 1)
    return 0
