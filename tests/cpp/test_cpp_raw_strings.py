"""Raw string literals and digit separators, N4659 [lex.string]/2-4, [lex.phases]/1.3, [lex.icon], [lex.fcon].

The preprocessor keeps the text between the parentheses, with its line ends and backslashes.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY + '.globl strlen\nstrlen:\n  ud2\n'
PROGRAMS = (
    ('first-look', 740832373, r'''
''' + RECORDER + r'''
static const char *usage = R"(usage: tool [options]
  -n "name"   a \ in the text
)";
static const char *nested = R"x(a )" b)x" " joined";
int cpp_test_entry() {
  printf("%s", usage);
  printf("%s %d\n", nested, 1'000'000 / 0x1'0);
  return recorded();
}
'''),
    ('separators', 323122206, r'''
''' + RECORDER + r'''
static const int top = __LINE__;
#define TEXT(x) #x
#define BIG 1'000'000
#define JOIN(a, b) a##b
#if BIG == 1000000 && 0x1'0 == 16 && 1'0 > 9
constexpr long big = BIG * 1'000LL;
#else
constexpr long big = 0;
#endif
int entry() {
    char c = 'a', d = 'b', q = '\'';  // don't mind 1'0
    double e = 1'0.2'5e1'0, h = 0x1.8p1'0; int b = 0b1010'1010, o = 01'7; unsigned long long w = 0xFFFF'FFFF'FFFF'FFFFull;
    /* it's 1'000 */ int s = JOIN(1'0, 00'5);
    printf("%ld %c%c%c %.1f %g %d %d %llx %s %d %d\n", big, c, d, q, e, h, b, o, w, TEXT(1'000 + 'x' + 0xA'B), s, 1'2+3'4);
    return __LINE__ - top;
}
int cpp_test_entry() {
  printf(" %d\n", entry());
  return recorded();
}
'''),
    ('raw-strings', 1263363509, r'''
#include <cstring>
#include <string>
''' + RECORDER + r'''
static const int top = __LINE__;
#define TWICE(x) x x
#define PATH R"(C:\new\"x")"
const char *one = R"(a "quoted" \n (text) it's // no comment /* nor this */)";
const char *two = R"msg(first
  second )" still
)msg";
int after = __LINE__ - top;
const wchar_t *wide = LR"(w\
x)"; const char *utf = R"x(é\u00e9)x"; int beside = __LINE__ - top;
using namespace std::string_literals;
int fooR(const char *s) { return (int)strlen(s); }
int entry() {
    std::string s = R"(raw)"s + TWICE(R"(<
>)") + PATH "tail" R"()";
    printf("[%s]\n[%s]\n[%s]\n%d %d %d\n%ls|%s\n", one, two, s.c_str(), after, beside, (int)s.size(), wide, utf);
    printf("%d %d\n", fooR("abc"), __LINE__ - top);
    return sizeof(R"(four)");
}
int cpp_test_entry() {
  printf(" %d\n", entry());
  return recorded();
}
'''),
    ('quotes-in-the-delimiter', 614327763, r'''
''' + RECORDER + r'''
constexpr const char *message = R"''(two '' quotes " here)''" " and" R"(\n)";
constexpr const char *wrapped = R"""(Error converting %s to "binary" (expected %d bytes))""";
int cpp_test_entry() {
  printf("%s|%s|%d\n", message, wrapped, __LINE__ > 0);
  return recorded();
}
'''),
)
INVALID = (
    'const char*s=R"abcdefghijklmnopq(a)abcdefghijklmnopq";',
    'const char*s=R"a b(x)a b";',
    "int n=1''0;",
    "int n=1'0';",
    "int n=0x'1;",
)
GAPS = (
    ('const char16_t*s=uR"(a)";', 'cpp.unsupported.string-literals'),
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


def test_a_raw_string_without_its_end_is_diagnosed():
    with pytest.raises(RuntimeError, match='unterminated raw string'):
        units('const char *s = R"x(a)y";\n')
