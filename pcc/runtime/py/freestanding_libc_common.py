"""Standard C functions Linux and Windows programs take from the runtime.

Owned links on these targets use no host C library. The locale is fixed to
"C": every classification covers ASCII, and other characters map to
themselves.
"""

from pcc import i64
from pcc.extern import (
    c_abi_export, c_abi_typed_export, c_double, c_int32, c_int64, c_ptr, extern,
)
from pcc.unsafe import (
    call_c_abi, cstr, define_global_null_ptr_array, f32_narrow, f32_widen,
    global_addr, load_i32, load_i8, null, ptr_add, ptr_is_null, stack_alloc,
    store_i64, store_i8, store_ptr, target_platform_machine,
    target_sys_platform,
)

__pcc_freestanding__ = True

pcc_platform_getpid = extern("pcc_platform_getpid", (), c_int64)
pcc_platform_setenv = extern("pcc_platform_setenv", (c_ptr, c_ptr, c_int64), c_int64)
pcc_platform_sleep_ns = extern("pcc_platform_sleep_ns", (c_int64,), c_int64)
pcc_platform_unsetenv = extern("pcc_platform_unsetenv", (c_ptr,), c_int64)
pcc_platform_wall_time_ns = extern("pcc_platform_wall_time_ns", (), c_int64)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
strtoll = extern("strtoll", (c_ptr, c_ptr, c_int32), c_int64)
ceil = extern("ceil", (c_double,), c_double)
fabs = extern("fabs", (c_double,), c_double)
trunc = extern("trunc", (c_double,), c_double)

# struct lconv: ten string pointers, then fourteen chars.
define_global_null_ptr_array("pcc_c_locale_conventions", 12)


@c_abi_typed_export("setenv", "i32", ("ptr", "ptr", "i32"))
def setenv_c(name: c_ptr, value: c_ptr, overwrite: i64) -> i64:
    return pcc_platform_setenv(name, value, overwrite)


@c_abi_typed_export("unsetenv", "i32", ("ptr",))
def unsetenv_c(name: c_ptr) -> i64:
    return pcc_platform_unsetenv(name)


@c_abi_typed_export("getpid", "i32", ())
def getpid_c() -> i64:
    return pcc_platform_getpid()


@c_abi_typed_export("time", "i64", ("ptr",))
def time_c(result: c_ptr) -> i64:
    seconds: i64 = pcc_platform_wall_time_ns() // 1000000000
    if not ptr_is_null(result):
        store_i64(result, 0, seconds)
    return seconds


@c_abi_typed_export("difftime", "f64", ("i64", "i64"))
def difftime_c(end: i64, beginning: i64) -> float:
    return float(end - beginning)


@c_abi_typed_export("usleep", "i32", ("i32",))
def usleep_c(microseconds: i64) -> i64:
    # useconds_t is unsigned.
    pcc_platform_sleep_ns((microseconds & 4294967295) * 1000)
    return 0


@c_abi_typed_export("abs", "i32", ("i32",))
def abs_c(value: i64) -> i64:
    return -value if value < 0 else value


@c_abi_typed_export("llabs", "i64", ("i64",))
def llabs_c(value: i64) -> i64:
    return -value if value < 0 else value


@c_abi_export("pcc_c_compare_elements")
def _compare(comparison: c_ptr, left: c_ptr, right: c_ptr) -> i64:
    result = stack_alloc(4)
    call_c_abi(comparison, "i32", ("ptr", "ptr"), (left, right), result)
    return load_i32(result, 0)


@c_abi_export("pcc_c_swap_elements")
def _swap(left: c_ptr, right: c_ptr, size: i64) -> None:
    index: i64 = 0
    while index < size:
        byte: i64 = load_i8(left, index)
        store_i8(left, index, load_i8(right, index))
        store_i8(right, index, byte)
        index = index + 1


@c_abi_export("pcc_c_sift_down")
def _sift_down(base: c_ptr, root: i64, count: i64, size: i64, comparison: c_ptr) -> None:
    while root * 2 + 1 < count:
        child: i64 = root * 2 + 1
        if child + 1 < count and _compare(
            comparison, ptr_add(base, child * size), ptr_add(base, (child + 1) * size),
        ) < 0:
            child = child + 1
        if _compare(comparison, ptr_add(base, root * size), ptr_add(base, child * size)) >= 0:
            return
        _swap(ptr_add(base, root * size), ptr_add(base, child * size), size)
        root = child


@c_abi_typed_export("qsort", "void", ("ptr", "u64", "u64", "ptr"))
def qsort_c(base: c_ptr, count: i64, size: i64, comparison: c_ptr) -> None:
    # Heapsort: in place, and O(n log n) comparisons for every input order.
    root: i64 = count // 2 - 1
    while root >= 0:
        _sift_down(base, root, count, size, comparison)
        root = root - 1
    last: i64 = count - 1
    while last > 0:
        _swap(base, ptr_add(base, last * size), size)
        _sift_down(base, 0, last, size, comparison)
        last = last - 1


@c_abi_typed_export("bsearch", "ptr", ("ptr", "ptr", "u64", "u64", "ptr"))
def bsearch_c(key: c_ptr, base: c_ptr, count: i64, size: i64, comparison: c_ptr) -> c_ptr:
    first: i64 = 0
    while first < count:
        middle: i64 = first + (count - first) // 2
        element = ptr_add(base, middle * size)
        order: i64 = _compare(comparison, key, element)
        if order == 0:
            return element
        if order < 0:
            count = middle
        else:
            first = middle + 1
    return null()


@c_abi_typed_export("atoll", "i64", ("ptr",))
def atoll_c(text: c_ptr) -> i64:
    return strtoll(text, null(), 10)


@c_abi_export("strspn")
def strspn(text, accepted) -> i64:
    length: i64 = 0
    while _is_member(accepted, load_i8(text, length)) != 0:
        length = length + 1
    return length


@c_abi_export("strcspn")
def strcspn(text, rejected) -> i64:
    length: i64 = 0
    while load_i8(text, length) != 0 and _is_member(rejected, load_i8(text, length)) == 0:
        length = length + 1
    return length


@c_abi_export("pcc_c_string_has_byte")
def _is_member(members, value: i64) -> i64:
    """Whether ``members`` holds the byte; its end never matches."""
    index: i64 = 0
    while load_i8(members, index) != 0:
        if load_i8(members, index) == value:
            return 1
        index = index + 1
    return 0


@c_abi_export("strpbrk")
def strpbrk(text, accepted) -> c_ptr:
    found = ptr_add(text, strcspn(text, accepted))
    return null() if load_i8(found, 0) == 0 else found


@c_abi_export("strstr")
def strstr(text, wanted) -> c_ptr:
    start: i64 = 0
    while True:
        index: i64 = 0
        while load_i8(wanted, index) != 0 and load_i8(text, start + index) == load_i8(wanted, index):
            index = index + 1
        if load_i8(wanted, index) == 0:
            return ptr_add(text, start)
        if load_i8(text, start) == 0:
            return null()
        start = start + 1


@c_abi_typed_export("strcoll", "i32", ("ptr", "ptr"))
def strcoll(left: c_ptr, right: c_ptr) -> i64:
    return strcmp(left, right)


@c_abi_typed_export("setlocale", "ptr", ("i32", "ptr"))
def setlocale(category: i64, name: c_ptr) -> c_ptr:
    if (ptr_is_null(name) or load_i8(name, 0) == 0 or strcmp(name, cstr("C")) == 0
            or strcmp(name, cstr("POSIX")) == 0):
        return cstr("C")
    return null()


@c_abi_typed_export("localeconv", "ptr", ())
def localeconv() -> c_ptr:
    # Every call stores the same values, so concurrent calls agree.
    conventions = global_addr("pcc_c_locale_conventions")
    store_ptr(conventions, 0, cstr("."))
    offset: i64 = 8
    while offset < 80:
        store_ptr(conventions, offset, cstr(""))
        offset = offset + 8
    # CHAR_MAX means "not available"; plain char is unsigned on arm64 Linux.
    unavailable: i64 = 127
    if load_i8(target_sys_platform(), 0) == 108 and load_i8(target_platform_machine(), 0) == 97:
        unavailable = 255
    while offset < 94:
        store_i8(conventions, offset, unavailable)
        offset = offset + 1
    return conventions


@c_abi_export("round")
def round_c(value: float) -> float:
    # Halfway cases go away from zero. Both operands of the difference are
    # exact, and trunc keeps the sign of a zero result.
    whole: float = trunc(value)
    if value - whole >= 0.5:
        return whole + 1.0
    if whole - value >= 0.5:
        return whole - 1.0
    return whole


@c_abi_typed_export("roundf", "f32", ("f32",))
def roundf_c(value: float) -> float:
    return f32_narrow(round_c(f32_widen(value)))


@c_abi_typed_export("truncf", "f32", ("f32",))
def truncf(value: float) -> float:
    return f32_narrow(trunc(f32_widen(value)))


@c_abi_typed_export("ceilf", "f32", ("f32",))
def ceilf(value: float) -> float:
    return f32_narrow(ceil(f32_widen(value)))


@c_abi_typed_export("fabsf", "f32", ("f32",))
def fabsf(value: float) -> float:
    return f32_narrow(fabs(f32_widen(value)))


@c_abi_typed_export("isdigit", "i32", ("i32",))
def isdigit(value: i64) -> i64:
    return 1 if value >= 48 and value <= 57 else 0


@c_abi_typed_export("isupper", "i32", ("i32",))
def isupper(value: i64) -> i64:
    return 1 if value >= 65 and value <= 90 else 0


@c_abi_typed_export("islower", "i32", ("i32",))
def islower(value: i64) -> i64:
    return 1 if value >= 97 and value <= 122 else 0


@c_abi_typed_export("isalpha", "i32", ("i32",))
def isalpha(value: i64) -> i64:
    return isupper(value) | islower(value)


@c_abi_typed_export("isalnum", "i32", ("i32",))
def isalnum(value: i64) -> i64:
    return isalpha(value) | isdigit(value)


@c_abi_typed_export("isxdigit", "i32", ("i32",))
def isxdigit(value: i64) -> i64:
    if value >= 97 and value <= 102 or value >= 65 and value <= 70:
        return 1
    return isdigit(value)


@c_abi_typed_export("isblank", "i32", ("i32",))
def isblank(value: i64) -> i64:
    return 1 if value == 32 or value == 9 else 0


@c_abi_typed_export("isspace", "i32", ("i32",))
def isspace(value: i64) -> i64:
    return 1 if value == 32 or value >= 9 and value <= 13 else 0


@c_abi_typed_export("isprint", "i32", ("i32",))
def isprint(value: i64) -> i64:
    return 1 if value >= 32 and value <= 126 else 0


@c_abi_typed_export("isgraph", "i32", ("i32",))
def isgraph(value: i64) -> i64:
    return 1 if value >= 33 and value <= 126 else 0


@c_abi_typed_export("ispunct", "i32", ("i32",))
def ispunct(value: i64) -> i64:
    if isalnum(value) != 0:
        return 0
    return isgraph(value)


@c_abi_typed_export("iscntrl", "i32", ("i32",))
def iscntrl(value: i64) -> i64:
    return 1 if value >= 0 and value < 32 or value == 127 else 0


@c_abi_typed_export("tolower", "i32", ("i32",))
def tolower(value: i64) -> i64:
    return value + 32 if value >= 65 and value <= 90 else value


@c_abi_typed_export("iswdigit", "i32", ("i32",))
def iswdigit(value: i64) -> i64:
    return isdigit(value)


@c_abi_typed_export("iswupper", "i32", ("i32",))
def iswupper(value: i64) -> i64:
    return isupper(value)


@c_abi_typed_export("iswlower", "i32", ("i32",))
def iswlower(value: i64) -> i64:
    return islower(value)


@c_abi_typed_export("iswalpha", "i32", ("i32",))
def iswalpha(value: i64) -> i64:
    return isalpha(value)


@c_abi_typed_export("iswalnum", "i32", ("i32",))
def iswalnum(value: i64) -> i64:
    return isalnum(value)


@c_abi_typed_export("iswspace", "i32", ("i32",))
def iswspace(value: i64) -> i64:
    return isspace(value)


@c_abi_typed_export("iswprint", "i32", ("i32",))
def iswprint(value: i64) -> i64:
    return isprint(value)


@c_abi_typed_export("iswgraph", "i32", ("i32",))
def iswgraph(value: i64) -> i64:
    return isgraph(value)


@c_abi_typed_export("iswcntrl", "i32", ("i32",))
def iswcntrl(value: i64) -> i64:
    return iscntrl(value)


@c_abi_typed_export("towlower", "i32", ("i32",))
def towlower(value: i64) -> i64:
    return tolower(value)


@c_abi_typed_export("towupper", "i32", ("i32",))
def towupper(value: i64) -> i64:
    return value - 32 if islower(value) != 0 else value


@c_abi_typed_export("wcwidth", "i32", ("i32",))
def wcwidth(value: i64) -> i64:
    if value == 0:
        return 0
    return 1 if isprint(value) != 0 else -1
