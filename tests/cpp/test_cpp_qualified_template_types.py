"""cv-qualified, array and wide character types as template arguments.

N4659 [basic.type.qualifier], [temp.class.spec.match], [basic.fundamental]/5.
A volatile type has an identity in templates and mangled names. Volatile
objects and accesses have no lowering, so each of them stays diagnosed.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

TARGETS = ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu')

PROGRAMS = (
    ('partial-specializations-match-arrays-and-volatile', 1111, '''
template <class T, class U> struct Same { static constexpr int value = 0; };
template <class T> struct Same<T, T> { static constexpr int value = 1; };
template <class T> struct Plain { using type = T; };
template <class T> struct Plain<const T> { using type = T; };
template <class T> struct Plain<volatile T> { using type = T; };
template <class T> struct Plain<const volatile T> { using type = T; };
template <class T> struct Array { enum { value = 0 }; };
template <class T> struct Array<T[]> { enum { value = 1 }; };
template <class T, unsigned long N> struct Array<T[N]> { enum { value = N }; };
static_assert(Same<Plain<const volatile int>::type, int>::value, "");
static_assert(Same<Plain<volatile int *>::type, volatile int *>::value, "");
static_assert(!Same<volatile int, int>::value && sizeof(volatile int) == 4, "");
static_assert(Array<int>::value == 0 && Array<int[]>::value == 1 && Array<const int[7]>::value == 7, "");
int cpp_test_entry() {
    return Same<Plain<volatile char>::type, char>::value * 1000 + Array<char[]>::value * 100 + Array<int[11]>::value;
}
'''),
    ('a-chain-of-empty-bases', 11, '''
#include <type_traits>
template <class T> struct Yes : std::is_integral<T> {};
template <class T> struct Again : Yes<T> {};
int pick(const std::true_type &) { return 1; }
int pick(const std::false_type &) { return 2; }
static_assert(std::is_unsigned<volatile unsigned>::value && std::is_floating_point<volatile float>::value, "");
static_assert(sizeof(Again<int>) == 1 && Again<const volatile int>::value, "");
int cpp_test_entry() { return pick(Again<volatile int>{}) * 10 + pick(Again<float>{}) - 1; }
'''),
    ('wide-characters-are-distinct-types', 0, '''
int f(char16_t) { return 1; } int f(char32_t) { return 2; } int f(unsigned short) { return 3; }
int f(unsigned) { return 4; } int f(int) { return 5; } int f(wchar_t) { return 6; }
char16_t a = 0xFFFF; char32_t b = 0xFFFFFFFF;
template <class T> T identity(T x) { return x; }
int cpp_test_entry() {
    char16_t *p = &a;
    a += 2; b += 3;
    return !(f(a) == 1 && f(b) == 2 && f(+a) == 5 && f(+b) == 4 && *p == 1 && b == 2 && identity(a) == 1
             && identity(b) == 2 && char16_t(-1) > 0 && sizeof(char16_t) == 2 && sizeof(char32_t) == 4);
}
'''),
)
VALID = (
    'template<class T> struct R{using type=T;}; template<class T> struct R<volatile T*>{using type=T;}; '
    'R<volatile int*>::type x=1;',
    '#include <type_traits>\nstatic_assert(!std::is_same<char16_t,unsigned short>::value,"");',
)
VOLATILE = 'cpp.unsupported.volatile'
INVALID = (
    ('void f(void*); void g(const char*p){f(p);}', 'cpp.no-viable-overload'),
)
GAPS = (
    ('volatile int x;', VOLATILE),
    ('int f(){volatile int x=0;return x;}', VOLATILE),
    ('void f(volatile int*p){*p=1;}', VOLATILE),
    ('int f(int x){return *(volatile int*)&x;}', VOLATILE),
    ('struct S{volatile int v;};', VOLATILE),
    ('template<class T> int f(){T x=0;return x;} int g(){return f<volatile int>();}',
     'cpp.unsupported.template-type-arguments'),
)
# The names that a reference compiler gives these functions.
NAMES = (
    ('int f(Tag<volatile int>*){return 0;}', '_Z1fP3TagIViE'),
    ('int f(Tag<const volatile int>*){return 0;}', '_Z1fP3TagIVKiE'),
    ('int f(Tag<const char*const volatile*>*){return 0;}', '_Z1fP3TagIPVKPKcE'),
    ('int f(Tag<volatile char*>*,Tag<volatile char*>*,Tag<char>*){return 0;}', '_Z1fP3TagIPVcES3_PS_IcE'),
    ('int f(Tag<int[]>*){return 0;}', '_Z1fP3TagIA_iE'),
    ('int f(Tag<volatile int[4]>*){return 0;}', '_Z1fP3TagIA4_ViE'),
    ('int f(Tag<int[2][3]>*){return 0;}', '_Z1fP3TagIA2_A3_iE'),
    ('int f(char16_t,char16_t*,char32_t,const char16_t*){return 0;}', '_Z1fDsPDsDiPKDs'),
)


@pytest.mark.parametrize('source,name', NAMES)
def test_mangled_names_encode_the_qualified_type(source, name):
    assert parse('template<class T> struct Tag{int v;};' + source).scope.names['f'].overloads[0].c_name == name


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


def parse(source, target='arm64-apple-darwin'):
    parser = CppParser(target_triple=target)
    parser.parse(units(source, target)[0][1], 'unit.cpp')
    return parser


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(linux) == compile_host_cpp(linux)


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected


@pytest.mark.parametrize('target', TARGETS)
@pytest.mark.parametrize('source', VALID)
def test_constant_assertions_hold(source, target):
    parse(source, target)


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in VALID] + [(source, True) for source, _ in GAPS]
                         + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
