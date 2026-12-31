"""Variable templates that are not constexpr, and the symbol names of member templates.

N4659 [temp], [basic.start.dynamic]/1. Itanium C++ ABI 5.1.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are only linked, not run: their library functions trap.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'strcpy', 'strlen'))

PROGRAMS = (
    ('t1-0', 21, r'''
#include <type_traits>
struct M {
  template <class T>
  using Has = std::bool_constant<(sizeof(T) > 4)>;
};
template <class V, typename std::enable_if_t<M::Has<V>::value>* = nullptr>
int f(V) {
  return 1;
}
template <class V, typename std::enable_if_t<!M::Has<V>::value>* = nullptr>
int f(V) {
  return 2;
}
int cpp_test_entry() { return f(1) * 10 + f(2L); }
'''),
    ('t1-1', 21, r'''
#include <type_traits>
struct M {
  template <class T>
  using Has = std::bool_constant<(sizeof(T) > 4)>;
  template <class V, typename std::enable_if_t<Has<V>::value>* = nullptr>
  int f(V) {
    return 1;
  }
  template <class V, typename std::enable_if_t<!Has<V>::value>* = nullptr>
  int f(V) {
    return 2;
  }
};
int cpp_test_entry() {
  M m;
  return m.f(1) * 10 + m.f(2L);
}
'''),
    ('t1-2', 21, r'''
#include <type_traits>
struct M {
  template <class T>
  using Has = std::bool_constant<(sizeof(T) > 4)>;
};
struct R {
  template <class V, typename std::enable_if_t<M::Has<V>::value>* = nullptr>
  R(V) : v(1) {}
  template <class V, typename std::enable_if_t<!M::Has<V>::value>* = nullptr>
  R(V) : v(2) {}
  int v;
};
int cpp_test_entry() { return R(1).v * 10 + R(2L).v; }
'''),
    ('t1-3', 21, r'''
#include <type_traits>
struct M {
  template <class T>
  struct Has {
    static constexpr bool value = sizeof(T) > 4;
  };
};
struct R {
  template <class V, typename std::enable_if_t<M::Has<V>::value>* = nullptr>
  R(V) : v(1) {}
  template <class V, typename std::enable_if_t<!M::Has<V>::value>* = nullptr>
  R(V) : v(2) {}
  int v;
};
int cpp_test_entry() { return R(1).v * 10 + R(2L).v; }
'''),
    ('t1-4', 21, r'''
#include <type_traits>
#include <utility>
struct M {
  template <class T, class X>
  using dt = decltype(std::declval<T>().operator X());
  template <class T>
  static std::false_type p(...);
  template <class T, class = decltype(std::declval<const T &>().go())>
  static std::true_type p(int);
  template <class T>
  using Has = decltype(p<T>(0));
};
struct R {
  template <class V, typename std::enable_if_t<M::Has<V>::value> * = nullptr>
  R(V) : v(1) {}
  template <class V, typename std::enable_if_t<!M::Has<V>::value> * = nullptr>
  R(V) : v(2) {}
  int v;
};
struct G {
  void go() const;
};
int cpp_test_entry() { return R(1).v * 10 + R(G()).v; }
'''),
    ('t3-0', 7, r'''
template <class T>
struct HB {
  HB() = default;
  int operator()(const T &t) const { return sizeof(t); }
};
template <class T, class = void>
struct HS : HB<T> {};
template <class T>
struct Ha : HS<T> {};
struct U {
  Ha<int> h;
  int k;
  U(const Ha<int> &x, int j) : h(x), k(j) {}
};
struct V {
  U u;
  V() : u(Ha<int>(), 3) {}
};
int cpp_test_entry() {
  V v;
  return v.u.h(3) + v.u.k;
}
'''),
    ('t3-1', 18, r'''
template <class T>
struct HB {
  HB() = default;
  int operator()(const T &t) const { return sizeof(t); }
};
template <class T>
struct Ha : HB<T> {};
struct B0 {
  int z = 7;
};
struct D0 : B0 {};
struct D1 : B0 {
  int q;
};
int cpp_test_entry() { return Ha<int>()(3) + D0().z + D1().q + D1{}.z; }
'''),
    ('t3-2', 333, r'''
struct A {
  A() = default;
  int f() const { return 3; }
};
struct B : A {};
struct C : B {};
int g(const C &c) { return c.f(); }
int cpp_test_entry() { return g(C()) + C().f() * 10 + g(C{}) * 100; }
'''),
    ('t3-3', 5634, r'''
struct A {
  A() = default;
  explicit A(int x) : v(x) {}
  int v;
};
struct W {
  A a;
  int k;
};
struct Q : A {
  int j;
};
int cpp_test_entry() {
  W w = W();
  W u{};
  W t{A(3), 4};
  Q q = Q();
  Q r{A(5), 6};
  Q s{};
  return w.a.v + w.k + u.a.v + t.a.v * 10 + t.k + q.v + q.j + r.v * 1000 + r.j * 100 + s.v + s.j;
}
'''),
    ('t3-4', 3333, r'''
struct A {
  constexpr A() = default;
  int v = 3;
};
struct W {
  A a;
  int k;
};
struct Q : A {
  int j;
};
constexpr Q cq{};
int cpp_test_entry() {
  W w = W();
  Q q = Q();
  Q r{};
  return w.a.v * 1000 + w.k + q.v * 100 + q.j + r.v * 10 + cq.v;
}
'''),
)
VALID = (
    '#include <type_traits>\n'
    'struct M { template <class T> using Has = std::bool_constant<(sizeof(T) > 4)>; };  template <class V, '
    'typename std::enable_if_t<M::Has<V>::value> * = nullptr> int f(V) { return 1; } template <class V, '
    'typename std::enable_if_t<!M::Has<V>::value> * = nullptr> int f(V) { return 2; } int cpp_test_entry() '
    '{ return f(1) * 10 + f(2L); }',
    '#include <type_traits>\n'
    'struct M { template <class T> using Has = std::bool_constant<(sizeof(T) > 4)>; template <class V, '
    'typename std::enable_if_t<Has<V>::value> * = nullptr> int f(V) { return 1; } template <class V, '
    'typename std::enable_if_t<!Has<V>::value> * = nullptr> int f(V) { return 2; } }; int cpp_test_entry() '
    '{ M m; return m.f(1) * 10 + m.f(2L); }',
    '#include <type_traits>\n'
    'struct M { template <class T> using Has = std::bool_constant<(sizeof(T) > 4)>; }; struct R { template '
    '<class V, typename std::enable_if_t<M::Has<V>::value> * = nullptr> R(V) : v(1) {}  template <class V, '
    'typename std::enable_if_t<!M::Has<V>::value> * = nullptr> R(V) : v(2) {} int v; }; int '
    'cpp_test_entry() { return R(1).v * 10 + R(2L).v; }',
    '#include <type_traits>\n'
    'struct M { template <class T> struct Has { static constexpr bool value = sizeof(T) > 4; }; }; struct '
    'R { template <class V, typename std::enable_if_t<M::Has<V>::value> * = nullptr> R(V) : v(1) {}  '
    'template <class V, typename std::enable_if_t<!M::Has<V>::value> * = nullptr> R(V) : v(2) {} int v; }; '
    'int cpp_test_entry() { return R(1).v * 10 + R(2L).v; }',
    '#include <type_traits>\n'
    '#include <utility>\n'
    'struct M { template <class T, class X> using dt = decltype(std::declval<T>().operator X()); template '
    '<class T> static std::false_type p(...); template <class T, class = decltype(std::declval<const T '
    '&>().go())> static std::true_type p(int); template <class T> using Has = decltype(p<T>(0)); }; struct '
    'R { template <class V, typename std::enable_if_t<M::Has<V>::value> * = nullptr> R(V) : v(1) {}  '
    'template <class V, typename std::enable_if_t<!M::Has<V>::value> * = nullptr> R(V) : v(2) {} int v; }; '
    'struct G { void go() const; }; int cpp_test_entry() { return R(1).v * 10 + R(G()).v; }',
    'template <class T> struct HB { HB() = default; int operator()(const T &t) const { return sizeof(t); } '
    '}; template <class T, class = void> struct HS : HB<T> {}; template <class T> struct Ha : HS<T> {}; '
    'struct U { Ha<int> h; int k; U(const Ha<int> &x, int j) : h(x), k(j) {} }; struct V { U u; V() : '
    'u(Ha<int>(), 3) {} }; int cpp_test_entry() { V v; return v.u.h(3) + v.u.k; }',
    'template <class T> struct HB { HB() = default; int operator()(const T &t) const { return sizeof(t); } '
    '}; template <class T> struct Ha : HB<T> {}; struct B0 { int z = 7; }; struct D0 : B0 {}; struct D1 : '
    'B0 { int q; }; int cpp_test_entry() { return Ha<int>()(3) + D0().z + D1().q + D1{}.z; }',
    'struct A { A() = default; int f() const { return 3; } }; struct B : A {}; struct C : B {}; int '
    'g(const C &c) { return c.f(); } int cpp_test_entry() { return g(C()) + C().f() * 10 + g(C{}) * 100; }',
    'struct A { A() = default; explicit A(int x) : v(x) {} int v; }; struct W { A a; int k; }; struct Q : '
    'A { int j; }; int cpp_test_entry() { W w = W(); W u{}; W t{A(3), 4}; Q q = Q(); Q r{A(5), 6}; Q s{}; '
    'return w.a.v + w.k + u.a.v + t.a.v * 10 + t.k + q.v + q.j + r.v * 1000 + r.j * 100 + s.v + s.j; }',
    'struct A { constexpr A() = default; int v = 3; }; struct W { A a; int k; }; struct Q : A { int j; }; '
    'constexpr Q cq{}; int cpp_test_entry() { W w = W(); Q q = Q(); Q r{}; return w.a.v * 1000 + w.k + q.v '
    '* 100 + q.j + r.v * 10 + cq.v; }',
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected


def test_valid_forms_are_accepted():
    refused = []
    for source in VALID:
        try:
            parse(source)
        except CppDiagnostic as error:
            refused.append((str(error), source))
    assert not refused


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_accepts_the_same_forms(tmp_path):
    forms = [(str(index) + '.cpp', source) for index, source in enumerate(VALID)]
    rejected, message = reference_rejects(forms, tmp_path)
    assert not rejected, message
