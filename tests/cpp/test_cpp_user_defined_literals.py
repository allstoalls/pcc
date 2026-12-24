"""User-defined literals and literal operator functions.

N4659 [lex.ext], [over.literal]. The suffix can follow a number, a character or
a string, also in constant expressions and in templates.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('numbers-characters-and-text', 1223202282, r'''
#include <cstddef>
''' + RECORDER + r'''
namespace units {
struct Length { long mm; };
inline Length operator+(Length a, Length b) { return {a.mm + b.mm}; }
inline namespace literals {
Length operator""_mm(unsigned long long n) { return {static_cast<long>(n)}; }
Length operator "" _m(unsigned long long n) { return {static_cast<long>(n * 1000)}; }
Length operator""_m(long double n) { return {static_cast<long>(n * 1000)}; }
}
}
constexpr unsigned long long operator""_KiB(unsigned long long n) { return n * 1024; }
constexpr int operator""_code(char c) { return c - 'a'; }
constexpr int operator""_code(wchar_t c) { return c - L'a' + 100; }
static_assert(4_KiB == 4096 && 'd'_code == 3, "constants");
int operator""_digits(const char *spelling) { int n = 0; while (spelling[n]) ++n; return n; }
size_t operator""_size(const char *text, size_t n) { return text[n] ? 0 : n; }
size_t operator""_size(const wchar_t *text, size_t n) { return text[n] ? 0 : n + 1000; }
struct Name { const char *text; size_t size; friend Name operator""_name(const char *text, size_t n); };
Name operator""_name(const char *text, size_t n) { return {text, n}; }
template<class T> inline T twice(T v) { using namespace units; Length more = 1_mm; return {(v + v).mm + more.mm}; }
template<int N> struct Buffer { char data[N * 1_KiB]; };
int cpp_test_entry() {
    using namespace units;
    printf("%ld %ld %ld\n", (2_m + 5_mm).mm, (1.5_m).mm, twice(3_m).mm);
    printf("%d %d %d\n", 0x1F_digits, 12.50e3_digits, 0b101_digits);
    printf("%zu %zu %zu\n", "a\0b"_size, "ab" "cd"_size, L"wide"_size);
    printf("%s %zu %d %d\n", "name"_name.text, ""_name.size, 'c'_code, L'b'_code);
    printf("%llu %zu\n", 0x10_KiB, sizeof(Buffer<2>));
    printf("%zu %llu\n", operator""_size("abc", 3), operator""_KiB(3));
  return recorded();
}
'''),
)
INVALID = (
    'struct S { int operator""_x(char); };',
    'int operator""_x(int);',
    'int operator""_x(const wchar_t *);',
    'int operator""_x(char c = \'a\');',
    'extern "C" int operator""_x(char c);',
    'int operator"a"_x(char c);',
    'int f() { return 5_x; }',
    'int operator""_x(const char *, unsigned long); int f() { return 5_x; }',
    'int operator""_x(const char *, unsigned long); int operator""_y(const char *, unsigned long);\nint f() { return "a"_x "b"_y; }',
    'int operator""_x(unsigned long long c); int f() { return 99999999999999999999999_x; }',
)
GAPS = (
    ('template<char... C> int operator""_x() { return sizeof...(C); }', 'cpp.unsupported.user-defined-literals'),
    ('int operator""_x(char c); int (*p)(char) = operator""_x;', 'cpp.unsupported.class-operators'),
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, expected, source, tmp_path, monkeypatch):
    assert run_owned_cpp(units(source), tmp_path, monkeypatch) == expected


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, expected, source, tmp_path):
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
