"""static_assert in function templates, and specializations among constrained overloads.

N4659 [dcl.dcl]p6, [temp.res]p8, [temp.deduct.decl]. An assertion that depends on
a template parameter is checked in each instantiation. The expected values
come from the reference compiler.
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
    ('assertions', 295053197, r'''
#include <type_traits>
''' + RECORDER + r'''
template <typename T> T mask(unsigned n) { static_assert(std::is_unsigned_v<T>, "Invalid type!"); const unsigned bits = 8 * sizeof(T); return n == 0 ? 0 : (T(-1) >> (bits - n)); }
template <int N> int value() { static_assert(N > 0); return N; }
template <class T> struct No { static const bool value = false; };
template <class T> int never() { static_assert(No<T>::value, "never"); return 1; }
struct S {
    int n;
    template <class T> S(T x) : n(int(x)) { static_assert(sizeof(T) >= 4); }
    template <class T> int f(T x) { static_assert(sizeof(T) == 4); return x; }
};
template <class T> struct Box {
    static_assert(sizeof(T) == 4, "");
    int f() { static_assert(sizeof(T) == 4); return 5; }
    template <class U> int g(U u) { static_assert(sizeof(T) == sizeof(U)); return u; }
};
template <class T> int width(T) { if constexpr (sizeof(T) == 8) { static_assert(sizeof(T) == 8); return 8; } else { static_assert(sizeof(T) != 8); return 4; } }
template <class T> int block(T x) { if (x) { static_assert(sizeof(T) == 4, "a" "b"); return 1; } return 2; }
template <int N> int local() { const int m = N * 2; static_assert(m == 6); constexpr int k = m + 1; static_assert(k == 7, "k"); return k; }
template <class T> int one() { static_assert(sizeof(T) == 1); return 1; }
template <> int one<int>() { static_assert(true); return 2; }
template <int N> constexpr int constant() { static_assert(N > 1); return N; }
static_assert(constant<4>() == 4);
template <class T> int parameter(T x) { static_assert(sizeof(x) == 4); static_assert(sizeof x == sizeof(T)); return 1; }
int cpp_test_entry() {
    printf("%u %d %d\n", mask<unsigned>(3), int(mask<unsigned char>(2)), value<3>());
    S s(5); Box<int> b; printf("%d %d %d %d\n", s.n, s.f(4), b.f(), b.g(4u));
    printf("%d %d %d %d\n", width(1), width(1L), block(1), block(0));
    printf("%d %d %d %d %d\n", local<3>(), one<char>(), one<int>(), constant<2>(), parameter(1));
  return recorded();
}
'''),
    ('overloads', 516611495, r'''
#include <type_traits>
''' + RECORDER + r'''
template <class T> std::enable_if_t<std::is_integral<T>::value, int> kind(T) { return 1; }
template <class T> std::enable_if_t<!std::is_integral<T>::value, int> kind(T) { return 2; }
template <> int kind<double>(double) { return 3; }
template <> int kind(char) { return 4; }
template <class T> std::enable_if_t<std::is_integral<T>::value, int> whole(T) { return 5; }
template <class T> std::enable_if_t<!std::is_integral<T>::value, int> whole(T) { return 6; }
template int whole<double>(double);
template <class T> struct Empty { Empty self() const { return Empty(); } int k() { return 3; } };
template <class T> struct Table { template <class U, class... A> void add(U *, A &&...) {} Table self() const { return Table(); } int k() { return 7; } };
struct Plain { template <class U> void c(U *) {} Plain self() const { return Plain(); } int k() { return 8; } };
int cpp_test_entry() {
    printf("%d %d %d %d\n", kind(1), kind(1.5f), kind(2.5), kind('a'));
    printf("%d %d\n", whole(1), whole(2.5));
    Empty<int> e; Table<int> t; Plain p; printf("%d %d %d\n", e.self().k(), t.self().k(), p.self().k());
  return recorded();
}
'''),
)
INVALID = (
    'template <typename T> T f(T x) { static_assert(sizeof(T) == 4, "size"); return x; } int g() { return int(f(3L)); }',
    'template <int N> int f() { static_assert(N > 0); return N; } int g() { return f<0>(); }',
    'template <class T> auto f(T x) -> decltype(x + 1) { static_assert(sizeof(T) < 4); return x; } int f(...) { return 7; } int g() { return f(2); }',
    '#include <type_traits>\ntemplate <class T> std::enable_if_t<std::is_integral<T>::value, int> f(T) { return 1; } template <> int f<double>(double) { return 3; }',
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
