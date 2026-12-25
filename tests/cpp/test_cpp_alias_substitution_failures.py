"""An invalid expression in an alias template removes a candidate.

N4659 [temp.deduct]/8: the alias can be a result type, a default template
argument or the type of a template parameter.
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
    ('candidates-without-a-type', 1381614041, r'''
#include <utility>
''' + RECORDER + r'''

struct Call { template<class T> constexpr auto operator()(T &&t) const -> decltype(t.x) { return t.x; } };
inline constexpr Call call{};
template<class T> constexpr auto read(T &t) -> decltype(t.x) { return t.x; }

template<class T> using Called = decltype(call(std::declval<T &>()));
template<class T> using Read = decltype(read(std::declval<T &>()));
template<class T> using Member = decltype(std::declval<T &>().x);
template<class T> using Pointed = decltype(*std::declval<T &>());

template<class T, class = Called<T>> constexpr int a(T &&) { return 1; }
constexpr int a(long) { return 2; }
template<class T, class = Read<T>> constexpr int b(T &&) { return 1; }
constexpr int b(long) { return 2; }
template<class T, Member<T> = 0> constexpr int c(T &&) { return 1; }
constexpr int c(long) { return 2; }
template<class T> constexpr Member<T> d(T &&t) { return t.x + 10; }
constexpr int d(long) { return 2; }
template<class T, class = Pointed<T>> constexpr int e(T &&) { return 1; }
template<class T, class... Rest> constexpr int e(T &&, Rest &&...) { return 2; }
struct S {
    template<class T, class = decltype(std::declval<T &>().x)> int f(T &&) const { return 1; }
    int f(long) const { return 2; }
};

struct X { int x; };
struct Deref { int n; int &operator*() { return n; } };
struct Pointer { int *p; operator int *() const { return p; } };
struct Plain { int n; };

int cpp_test_entry() {
    X x{5};
    int n = 0;
    printf("%d %d\n", a(x), a(3));
    printf("%d %d\n", b(x), b(3));
    printf("%d %d\n", c(x), c(3));
    printf("%d %d\n", d(x), d(3));
    printf("%d %d %d %d %d\n", e(&n), e(Deref{1}), e(Pointer{&n}), e(Plain{1}, 0), e(7, 0));
    printf("%d %d\n", S().f(x), S().f(3));
  return recorded();
}
'''),
    ('default-template-arguments', 1541615170, r'''
#include <type_traits>
#include <utility>
''' + RECORDER + r'''
struct Data { static const int k = 3; int *data() const { return nullptr; } };
struct Empty {};
template <class T> struct View {
  template <class C, class U = decltype(std::declval<C>().data()), class = std::enable_if_t<std::is_same_v<U, T *>>>
  View(const C &) {}
};
template <class C, int N = C::k> int constant(const C &) { return N; }
template <class C> int constant(C *) { return 5; }
int callee(int);
template <class C, class U = decltype(callee(std::declval<C>()))> int called(C) { return 1; }
template <class C, class... X> int called(C, X...) { return 2; }
int cpp_test_entry() {
  printf("%d %d %d\n", std::is_constructible_v<View<int>, Data>, std::is_constructible_v<View<int>, Empty>, std::is_constructible_v<View<long>, Data>);
  Empty e;
  printf("%d %d\n", constant(Data()), constant(&e));
  printf("%d %d\n", called(1), called(Empty()));
  return recorded();
}
'''),
)
INVALID = (
    'template<class T> T &&v(); template<class T> using M = decltype(v<T &>().x); template<class T> constexpr M<T> f(T &&t) { return t.x; } int g() { return f(1); }',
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
