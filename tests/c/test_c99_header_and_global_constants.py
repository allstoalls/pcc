"""C99 integer headers and composed global-address constants use owned emission."""

import platform
import subprocess
import sys

import pytest

from pcc.backend import BackendUnavailable, self_backend_parse as parser
from pcc.backend.owned_elf_link import link_inputs
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator


TARGETS = (
    "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
    "arm64-apple-darwin", "x86_64-pc-windows-msvc",
)

STDINT_SOURCE = r"""
#include <stdint.h>
#include <stdint.h>
#if INT8_MIN != -128 || INT16_MAX != 32767 || UINT32_MAX != 4294967295U
#error invalid C99 preprocessor limits
#endif
#if INT64_C(9223372036854775807) != INT64_MAX || UINT64_C(18446744073709551615) != UINT64_MAX
#error invalid C99 preprocessor constants
#endif
int main(void) {
"""
STDINT_SOURCE += r"""
    if (INT8_MIN != (-127 - 1)) return 1;
    if (INT8_MAX != 127) return 2;
    if (UINT8_MAX != 255) return 3;
    if (INT16_MIN != (-32767 - 1)) return 1;
    if (INT16_MAX != 32767) return 2;
    if (UINT16_MAX != 65535) return 3;
    if (INT32_MIN != (-2147483647 - 1)) return 1;
    if (INT32_MAX != 2147483647) return 2;
    if (UINT32_MAX != 4294967295U) return 3;
    if (INT64_MIN != (-9223372036854775807LL - 1)) return 1;
    if (INT64_MAX != 9223372036854775807LL) return 2;
    if (UINT64_MAX != 18446744073709551615ULL) return 3;
    if (INT_LEAST8_MIN != (-127 - 1)) return 1;
    if (INT_LEAST8_MAX != 127) return 2;
    if (UINT_LEAST8_MAX != 255) return 3;
    if (INT_LEAST16_MIN != (-32767 - 1)) return 1;
    if (INT_LEAST16_MAX != 32767) return 2;
    if (UINT_LEAST16_MAX != 65535) return 3;
    if (INT_LEAST32_MIN != (-2147483647 - 1)) return 1;
    if (INT_LEAST32_MAX != 2147483647) return 2;
    if (UINT_LEAST32_MAX != 4294967295U) return 3;
    if (INT_LEAST64_MIN != (-9223372036854775807LL - 1)) return 1;
    if (INT_LEAST64_MAX != 9223372036854775807LL) return 2;
    if (UINT_LEAST64_MAX != 18446744073709551615ULL) return 3;
    if (INT_FAST8_MIN != (-127 - 1)) return 1;
    if (INT_FAST8_MAX != 127) return 2;
    if (UINT_FAST8_MAX != 255) return 3;
#if defined(__linux__)
    /* glibc's 16- and 32-bit fast types are long. */
    if (INT_FAST16_MIN != (-9223372036854775807LL - 1)) return 1;
    if (INT_FAST16_MAX != 9223372036854775807LL) return 2;
    if (UINT_FAST16_MAX != 18446744073709551615ULL) return 3;
    if (INT_FAST32_MIN != (-9223372036854775807LL - 1)) return 1;
    if (INT_FAST32_MAX != 9223372036854775807LL) return 2;
    if (UINT_FAST32_MAX != 18446744073709551615ULL) return 3;
#else
    if (INT_FAST16_MIN != (-32767 - 1)) return 1;
    if (INT_FAST16_MAX != 32767) return 2;
    if (UINT_FAST16_MAX != 65535) return 3;
    if (INT_FAST32_MIN != (-2147483647 - 1)) return 1;
    if (INT_FAST32_MAX != 2147483647) return 2;
    if (UINT_FAST32_MAX != 4294967295U) return 3;
#endif
    if (INT_FAST64_MIN != (-9223372036854775807LL - 1)) return 1;
    if (INT_FAST64_MAX != 9223372036854775807LL) return 2;
    if (UINT_FAST64_MAX != 18446744073709551615ULL) return 3;
    if (INTPTR_MIN != INT64_MIN || INTPTR_MAX != INT64_MAX || UINTPTR_MAX != UINT64_MAX) return 4;
    if (INTMAX_MIN != INT64_MIN || INTMAX_MAX != INT64_MAX || UINTMAX_MAX != UINT64_MAX) return 5;
    if (PTRDIFF_MIN != INT64_MIN || PTRDIFF_MAX != INT64_MAX || SIZE_MAX != UINT64_MAX) return 6;
    if (SIG_ATOMIC_MIN != INT32_MIN || SIG_ATOMIC_MAX != INT32_MAX) return 7;
    if ((__WINT_TYPE__)WINT_MIN != WINT_MIN || (__WINT_TYPE__)WINT_MAX != WINT_MAX) return 8;
    if ((__WINT_TYPE__)(WINT_MAX + 1u) != (__WINT_TYPE__)WINT_MIN) return 8;
    if ((wchar_t)WCHAR_MIN != WCHAR_MIN || (wchar_t)WCHAR_MAX != WCHAR_MAX) return 9;
    if (_Generic(INT8_C(1), int: 1, default: 0) != 1 || _Generic(UINT8_C(1), int: 1, default: 0) != 1) return 10;
    if (_Generic(INT16_C(1), int: 1, default: 0) != 1 || _Generic(UINT16_C(1), int: 1, default: 0) != 1) return 11;
    if (_Generic(INT32_C(1), int: 1, default: 0) != 1 || _Generic(UINT32_C(1), unsigned int: 1, default: 0) != 1) return 12;
    if (_Generic(INT64_C(1), int64_t: 1, default: 0) != 1 || _Generic(UINT64_C(1), uint64_t: 1, default: 0) != 1) return 13;
    if (_Generic(INTMAX_C(1), intmax_t: 1, default: 0) != 1 || _Generic(UINTMAX_C(1), uintmax_t: 1, default: 0) != 1) return 14;
    if (sizeof(INT64_MIN) != 8 || sizeof(UINT64_MAX) != 8 || sizeof(INT8_MIN) != sizeof(int)) return 15;
    return 0;
}
"""


# Constant-construction suffixes must match target typedefs at compile time.
STDINT_SOURCE = STDINT_SOURCE.replace("int main(void)", r"""
/* N1570 7.20.3p2: the limits have the promoted corresponding type.
 * AArch64 unsigned-32 wchar_t must not receive an int-valued zero minimum;
 * Windows unsigned-16 wchar_t, in contrast, promotes to int. */
#if __WCHAR_MAX__ == __UINT32_MAX__
_Static_assert(_Generic(WCHAR_MIN, unsigned int: 1, default: 0), "unsigned wchar minimum type");
_Static_assert(_Generic(WCHAR_MAX, unsigned int: 1, default: 0), "unsigned wchar maximum type");
#else
_Static_assert(_Generic(WCHAR_MIN, int: 1, default: 0), "promoted wchar minimum type");
_Static_assert(_Generic(WCHAR_MAX, int: 1, default: 0), "promoted wchar maximum type");
#endif
#if __WCHAR_MAX__ == __UINT16_MAX__ || __WCHAR_MAX__ == __UINT32_MAX__
#if WCHAR_MIN != 0
#error unsigned wchar minimum is not zero
#endif
#else
#if WCHAR_MIN != (-WCHAR_MAX - 1)
#error signed wchar minimum is incorrect
#endif
#endif
/* wint_t is int on Darwin, unsigned short on Windows and unsigned int on Linux. */
#if defined(__APPLE__)
_Static_assert(WINT_MIN == INT32_MIN && WINT_MAX == INT32_MAX, "Darwin wint_t limits");
#elif defined(_WIN32)
_Static_assert(WINT_MIN == 0 && WINT_MAX == 65535 && _Generic(WINT_MIN, int: 1, default: 0), "Windows wint_t limits");
#else
_Static_assert(WINT_MIN == 0 && WINT_MAX == UINT32_MAX, "Linux wint_t limits");
_Static_assert(_Generic(WINT_MIN, unsigned int: 1, default: 0), "Linux wint_t minimum type");
_Static_assert(_Generic(WINT_MAX, unsigned int: 1, default: 0), "Linux wint_t maximum type");
#endif
_Static_assert(_Generic(INT64_C(1), int64_t: 1, default: 0), "int64 constant type");
_Static_assert(_Generic(UINT64_C(1), uint64_t: 1, default: 0), "uint64 constant type");
_Static_assert(_Generic(INTMAX_C(1), intmax_t: 1, default: 0), "intmax constant type");
_Static_assert(_Generic(UINTMAX_C(1), uintmax_t: 1, default: 0), "uintmax constant type");
int main(void)""")

GLOBAL_GEP_SOURCE = r"""
struct Row { char tag; int cells[3]; };
static struct Row rows[2] = {{1, {11, 12, 13}}, {2, {21, 22, 23}}};
static int *last = &rows[1].cells[2];
static int *first = &rows[0].cells[0];
static int *middle = &rows[1].cells[1];
int main(void) { return *last != 23 || *first != 11 || *middle != 22; }
"""


def _compile(source, target):
    evaluator = CEvaluator(target_triple=target, backend="self")
    unit = TranslationUnit("constant_contract.c", "constant_contract.c", source)
    compiled = evaluator.compile_translation_units(
        [unit], use_system_cpp=False, frontend_opt_level=0,
    )
    return emit_owned_object(compiled[0][1], target)


@pytest.mark.parametrize("source", [STDINT_SOURCE, GLOBAL_GEP_SOURCE], ids=["stdint", "global_gep"])
@pytest.mark.parametrize("target", TARGETS)
def test_c99_constants_emit_owned_target_objects(monkeypatch, source, target):
    def forbidden(*args, **kwargs):
        raise AssertionError("owned compilation attempted an external process")
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    assert _compile(source, target)


WIDE_TYPES_SOURCE = r"""
#include <inttypes.h>
#if defined(__APPLE__) || defined(_WIN64)
#define EXACT(value) value ## LL
#define UEXACT(value) value ## ULL
#define EXACT_FORMAT "ll"
#else
#define EXACT(value) value ## L
#define UEXACT(value) value ## UL
#define EXACT_FORMAT "l"
#endif
#ifdef _WIN64
#define WIDEST(value) value ## LL
#define UWIDEST(value) value ## ULL
#define WIDEST_FORMAT "ll"
#else
#define WIDEST(value) value ## L
#define UWIDEST(value) value ## UL
#define WIDEST_FORMAT "l"
#endif
#define IS(value, type) _Static_assert(_Generic(value, type: 1, default: 0), #type)
IS(EXACT(0), int64_t); IS(EXACT(0), int_least64_t); IS(EXACT(0), int_fast64_t);
IS(UEXACT(0), uint64_t); IS(UEXACT(0), uint_least64_t); IS(UEXACT(0), uint_fast64_t);
IS(INT64_MAX, int64_t); IS(UINT64_MAX, uint64_t);
IS(WIDEST(0), intmax_t); IS(UWIDEST(0), uintmax_t); IS(WIDEST(0), intptr_t); IS(UWIDEST(0), uintptr_t);
IS(INTMAX_MAX, intmax_t); IS(INTPTR_MAX, intptr_t);
_Static_assert(sizeof(PRId64) == sizeof(EXACT_FORMAT "d"), "PRId64");
_Static_assert(sizeof(SCNxLEAST64) == sizeof(EXACT_FORMAT "x"), "SCNxLEAST64");
_Static_assert(sizeof(PRIdPTR) == sizeof(WIDEST_FORMAT "d"), "PRIdPTR");
_Static_assert(sizeof(PRIuPTR) == sizeof(WIDEST_FORMAT "u"), "PRIuPTR");
int main(void) { return 0; }
"""


@pytest.mark.parametrize("target", TARGETS)
def test_64_bit_types_follow_the_target_abi(target):
    assert _compile(WIDE_TYPES_SOURCE, target)


SIGNED_SHIFT_SOURCE = r"""
#include <stdalign.h>
#if !defined(__alignas_is_defined) || !defined(__alignof_is_defined)
#error missing C11 stdalign macros
#endif
static const int SIGN_BIT = (1 << 31);
static const long long WIDE_SIGN_BIT = (1LL << 63);
static const int NEGATIVE = -3 << 2;
enum { ENUM_SIGN_BIT = 1 << 31 };
struct aligned_box { char first; alignas(16) char second; };
int main(void) {
    volatile int one = 1;
    if (SIGN_BIT != (-2147483647 - 1) || SIGN_BIT != (one << 31)) return 1;
    if (WIDE_SIGN_BIT != (-9223372036854775807LL - 1)) return 2;
    if (NEGATIVE != -12) return 3;
    if (ENUM_SIGN_BIT != SIGN_BIT) return 4;
    if (alignof(struct aligned_box) != 16 || sizeof(struct aligned_box) != 32) return 5;
    return 0;
}
"""


@pytest.mark.parametrize("target", TARGETS)
def test_signed_shift_constants_and_stdalign_emit_owned_object(target):
    assert _compile(SIGNED_SHIFT_SOURCE, target)


def test_signed_shift_constants_match_runtime_shift():
    # GCC and Clang both give the two's-complement bits for a signed left
    # shift whose count is in range. NumPy 2.4.4 initializes flags this way.
    from tests.owned_c_execution import compile_and_run_owned_c

    result = compile_and_run_owned_c(SIGNED_SHIFT_SOURCE)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def test_negative_shift_count_stays_nonconstant():
    with pytest.raises(Exception, match="compile-time constant"):
        _compile("static const int bad = (1 << -1);\nint main(void) { return bad; }\n", TARGETS[0])


# native x86_64 Linux boundary
@pytest.mark.pcc_gate(probe=lambda: not (sys.platform != "linux" or platform.machine() != "x86_64"))
@pytest.mark.parametrize("source", [STDINT_SOURCE, GLOBAL_GEP_SOURCE], ids=["stdint", "global_gep"])
def test_c99_constants_execute_owned_linux(tmp_path, monkeypatch, source):
    target = TARGETS[0]
    obj = tmp_path / "control.o"
    start = tmp_path / "start.s"
    binary = tmp_path / "control"
    start.write_text(".intel_syntax noprefix\n.text\n.globl _start\n_start:\n  call main\n  mov edi, eax\n  mov eax, 60\n  syscall\n")
    def forbidden(*args, **kwargs):
        raise AssertionError("owned compilation attempted an external process")
    with monkeypatch.context() as guard:
        guard.setattr(subprocess, "Popen", forbidden)
        obj.write_bytes(_compile(source, target))
        link_inputs(target=target, output=str(binary), objects=[str(obj)], assembly=[str(start)])
    result = subprocess.run([str(binary)], capture_output=True, timeout=10)
    assert result.returncode == 0, result
    assert result.stdout == result.stderr == b""


def test_nested_constant_gep_keeps_layout_and_signed_addends():
    expression = "getelementptr (i8, ptr bitcast (ptr getelementptr (%T, ptr @storage, i32 0, i32 1) to ptr), i64 -1)"
    a = parser.parse_self_backend_module('target triple = "x86_64-unknown-linux-gnu"\n' + "%T = type { i8, i64 }\n@storage = global %T zeroinitializer\n")
    b = parser.parse_self_backend_module('target triple = "x86_64-unknown-linux-gnu"\n' + "%T = type { i16, i16 }\n@storage = global %T zeroinitializer\n")
    assert parser.parse_constant_gep(expression, type_context=a.type_context) == ("storage", 7)
    assert parser.parse_constant_gep(expression, type_context=b.type_context) == ("storage", 1)
    with pytest.raises(BackendUnavailable, match="global pointer base"):
        parser.parse_constant_gep("getelementptr (i8, ptr %local, i64 1)")


# The extension ABI uses this for the address of an object header inside a
# static aggregate. The expression denotes the slot itself, even after
# designator ordering, padding, array indexing and native relocation.
INITIALIZER_ADDRESS_SOURCE = r'''
#include <stdint.h>
#if !__has_builtin(__builtin_pcc_initializer_address)
#error missing initializer address
#endif
#define HERE __builtin_pcc_initializer_address()
typedef struct { char pad; int64_t here; } Item;
static int64_t single = HERE;
static struct Outer { int pad; Item entries[3]; } table =
    {.entries = {[2] = {.here = HERE}, [0] = {'a', HERE}}};
int main(void) {
    static Item local = {'b', HERE};
    if (single != (int64_t)&single || local.here != (int64_t)&local.here) return 1;
    if (table.entries[0].here != (int64_t)&table.entries[0].here) return 2;
    if (table.entries[1].here) return 3;
    if (table.entries[2].here != (int64_t)&table.entries[2].here) return 4;
    Item copy = table.entries[2];
    return copy.here == (int64_t)&copy.here;
}
'''


@pytest.mark.parametrize("target", TARGETS)
def test_initialized_slot_emits_a_relocation(target):
    assert _compile(INITIALIZER_ADDRESS_SOURCE, target)


def test_initialized_slot_address_survives_linking():
    from tests.owned_c_execution import compile_and_run_owned_c

    run = compile_and_run_owned_c(INITIALIZER_ADDRESS_SOURCE)
    assert (run.returncode, run.stdout, run.stderr) == (0, "", "")


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_darwin_byte_order_conversions_preserve_width_and_evaluate_once():
    from tests.owned_c_execution import compile_and_run_owned_c

    source = r"""
    #include <libkern/OSByteOrder.h>
    #include <libkern/OSByteOrder.h>
    #if _BYTE_ORDER != _LITTLE_ENDIAN || _BIG_ENDIAN == _LITTLE_ENDIAN
    #error Unexpected Darwin byte order
    #endif
    int main(void) {
        uint32_t value = 0x12345678;
        if (OSSwapHostToBigInt32(value++) != 0x78563412U || value != 0x12345679U) return 1;
        if (OSSwapBigToHostInt16(0x12abU) != 0xab12U || sizeof(OSSwapInt16(value)) != 2) return 2;
        if (OSSwapLittleToHostInt16(0x123456U) != 0x3456U) return 3;
        uint64_t wide = 0x1122334455667788ULL;
        if (OSSwapHostToBigInt64(wide) != 0x8877665544332211ULL) return 4;
        if (OSSwapHostToLittleInt64(wide) != wide) return 5;
        return 0;
    }
    """
    run = compile_and_run_owned_c(source)
    assert (run.returncode, run.stdout, run.stderr) == (0, "", "")


@pytest.mark.parametrize("declaration", [
    "static int bad = __builtin_pcc_initializer_address();",
    "static long long bad = __builtin_pcc_initializer_address(1);",
    "int main(void) { return __builtin_pcc_initializer_address(); }",
])
def test_initialized_slot_rejects_nonstatic_or_wrong_shape(declaration):
    with pytest.raises(Exception, match="__builtin_pcc_initializer_address requires a static"):
        _compile(declaration, TARGETS[0])
