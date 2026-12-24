"""Wide string literals, character literals with a prefix, and static arrays from strings.

N4659 [lex.string], [lex.ccon]/3-5, [dcl.init.string].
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
    ('wide-text-and-characters', 953550094, r'''
#include <type_traits>
''' + RECORDER + r'''

const wchar_t *global = L"glo" L"bal";
const wchar_t table[] = L"t\x41" "bcd\101";
wchar_t filled[8] = L"x";
struct Named { const wchar_t *text; wchar_t tag[4]; };
Named named = {L"named", L"abc"};

static int length(const wchar_t *s) { int n = 0; while (s[n]) ++n; return n; }
template<class T> int unit(T) { return static_cast<int>(sizeof(T)); }
template<class C> inline int counted(const C *s) { int n = 0; for (; *s != C(); ++s) ++n; return n + unit(L'x'); }

int cpp_test_entry() {
    const wchar_t local[] = L"\u00e9\u4e2d\"\\\n";
    static_assert(sizeof(table) == 7 * sizeof(wchar_t));
    static_assert(std::is_same_v<decltype(L"ab"[0]), const wchar_t &>);
    static_assert(std::is_same_v<decltype(L'a'), wchar_t> && std::is_same_v<decltype(u'a'), char16_t>
                  && std::is_same_v<decltype(U'a'), char32_t>);
    static_assert(L'\x263a' == 0x263a && u'\xffff' == 0xffff && U'\xffffffff' == 0xffffffffu);
    printf("%d %d %d %d\n", length(global), length(table), length(filled), length(named.text));
    printf("%d %d %d\n", table[1], table[5], named.tag[2]);
    for (int i = 0; local[i]; ++i) printf("%x ", static_cast<unsigned>(local[i]));
    printf("%zu\n", sizeof(local) / sizeof(wchar_t));
    printf("%d %d %d\n", counted(L"abc"), counted("abcd"), L"wide"[2]);
    switch (local[0]) { case L'\u00e9': printf("accent\n"); }
  return recorded();
}
'''),
)
INVALID = (
    'const wchar_t a[4] = "abc";',
    'const char a[4] = L"abc";',
    'const char a[2] = "abc";',
    'const char *p = L"abc";',
    "char16_t c = u'\\U0001F600';",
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
