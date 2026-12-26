"""C++ extension queries must agree with the primary expressions that PCC lowers."""

import pytest

from pcc.frontends.c.preprocessor import preprocess
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import UNAVAILABLE, run_owned_cpp
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only


LINUX = "x86_64-unknown-linux-gnu"
ARM = "aarch64-unknown-linux-gnu"
DARWIN = "arm64-apple-darwin"
WINDOWS = "x86_64-pc-windows-msvc"

PROGRAM = r"""
#if !defined(__PCC_CXX__) || defined(__clang__) || defined(_MSC_VER)
#error wrong C++ compiler
#endif
#if !defined(__GNUG__) || __GNUG__ != __GNUC__ || !defined(__GNUC_MINOR__) || !defined(__GNUC_PATCHLEVEL__)
#error missing GNU extension compatibility level
#endif
#if !__has_builtin(__builtin_clz) || !__has_builtin(__builtin_clzll) || !__has_builtin(__builtin_popcount)
#error missing bit operations
#endif
#if !__has_builtin(__builtin_expect) || !__has_builtin(__builtin_memcpy) || !__has_builtin(__builtin_offsetof)
#error missing expression
#endif
#if !__has_builtin(__is_destructible) || __has_builtin(__has_trivial_destructor)
#error wrong type query
#endif
#if __has_builtin(__builtin_not_supported_by_pcc)
#error nonexistent operation advertised
#endif
#define NOT_A_BUILTIN __builtin_popcount
#if __has_builtin(NOT_A_BUILTIN)
#error builtin operand was expanded
#endif
struct Row { unsigned first; unsigned second; };
static_assert(__is_destructible(Row));
static_assert(__builtin_offsetof(Row, second) == 4);
static_assert(__builtin_clz(8U) == 28 && __builtin_clzll(8ULL) == 60);

static int highest(unsigned long long value) {
    if (__builtin_expect(value != 0, 1)) return 63 - __builtin_clzll(value);
    return 0;
}
int cpp_test_entry() {
    Row row = {7, 9};
    Row copy = {0, 0};
    __builtin_memcpy(&copy, &row, sizeof(row));
    return highest(1ULL << 40) + highest(0) + __builtin_popcount(copy.second);
}
"""


def units(target):
    text = preprocess_cpp(PROGRAM, target_triple=target, source_name="extensions.cpp")
    return (("extensions.cpp", text),)


@pytest.mark.parametrize("target", [LINUX, ARM, DARWIN, WINDOWS])
@pytest.mark.parametrize("dialect", ["c++17", "c++20"])
def test_target_and_language_own_the_builtin_answers(target, dialect):
    control = """
#ifdef __GNUC__
gnu_extensions
#endif
#if __has_builtin(__builtin_va_start)
target_va_list
#endif
#if __has_builtin(__builtin_popcount)
can_popcount
#endif
"""
    answer = preprocess_cpp(control, target_triple=target, cpp_args=["-std=" + dialect],
                            line_markers=False)
    assert ("gnu_extensions" in answer) == (target != WINDOWS)
    assert ("target_va_list" in answer) == (target != WINDOWS)
    assert "can_popcount" in answer
    assert not preprocess(control, target_triple=target).strip()


def test_command_line_undefines_still_take_precedence():
    answer = preprocess_cpp("#ifdef __GNUC__\n#error still defined\n#endif\nint ok;",
                            target_triple=LINUX, cpp_args=["-U__GNUC__"])
    assert "int ok;" in answer


def test_selected_builtin_branches_compile_and_link_without_external_tools(owned_only):
    source = units(LINUX)
    assert compile_host_cpp(source) == compile_host_cpp(source)


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_source_group(legacy="cpp-darwin-native", name="cpp-darwin-owned")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_selected_builtin_branches_execute(tmp_path, monkeypatch):
    assert run_owned_cpp(units(DARWIN), tmp_path, monkeypatch) == 42
