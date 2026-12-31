"""noexcept, cv- and ref-qualifiers as parts of function types.

N4659 [dcl.fct]/6-8, [conv.fctptr], [except.spec].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are only linked, not run: their library functions trap.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'strcpy', 'strlen'))

PROGRAMS = (
    ('noexcept-conversions', 12714724, r'''
using M = void(int *, int) noexcept(true);
using N = int(int) noexcept;
typedef int P(int) noexcept(false);
struct S {
  M *m;
  N *n;
  P *p;
};
static void addx(int *p, int v) noexcept { *p += v; }
static int inc(int v) noexcept { return v + 1; }
static int dec(int v) { return v - 1; }
template <class R, class... A>
using I = R(int *, A...) noexcept(true);
static int mul(int *p, int b) noexcept { return *p * b; }
int (*q)(int) noexcept = inc;
static int run(int (&f)(int) noexcept, int v) { return f(v); }
int cpp_test_entry() {
  S s{addx, inc, dec};
  int v = 3;
  s.m(&v, 4);
  I<int, int> *f = mul;
  return v * 100 + s.n(1) * 10 + s.p(5) + f(&v, 2) * 1000 + q(6) * 100000 + run(inc, 1) * 1000000 +
         (noexcept(s.n(1)) ? 10000000 : 0) + (noexcept(s.p(1)) ? 20000000 : 0);
}
'''),
    ('deduction-from-noexcept', 12121267, r'''
template <class T, class U>
constexpr bool same = false;
template <class T>
constexpr bool same<T, T> = true;
template <class T>
struct K {
  static constexpr int v = 0;
};
template <class R, class... P>
struct K<R(P...)> {
  static constexpr int v = 1;
};
template <class R, class... P>
struct K<R(P...) noexcept> {
  static constexpr int v = 2;
};
template <class R, class... P>
struct K<R(P...) const> {
  static constexpr int v = 3;
};
template <class R, class... P>
struct K<R(P...) const & noexcept(true)> {
  static constexpr int v = 4;
};
template <class R, class... P>
struct K<R(P...) &&> {
  static constexpr int v = 5;
};
template <class R, class... P>
struct K<R(P...) volatile> {
  static constexpr int v = 6;
};
using Q = int(int) const &;
typedef void W(char) const;
using X = int() const volatile && noexcept;
static int a(int x) noexcept { return x + 1; }
static int b(int x) { return x + 2; }
template <class R, class A>
static int call(R (*f)(A), A v) {
  return f(v);
}
template <class F>
static int which(F *) {
  return K<F>::v;
}
static int pick(int (*)(int)) { return 1; }
static int pick(int (*)(int) noexcept) { return 2; }
struct M {
  int f(int x) const noexcept { return x * 2; }
  int g(int x) { return x * 3; }
  int h(int x) const { return x * 4; }
};
template <class T, class C>
static int member(T C::*) {
  return K<T>::v;
}
template <class T>
void name(T) {}
template <int (*F)(int)>
static int viaplain() {
  return F(1);
}
template <int (*F)(int) noexcept>
static int vianoex() {
  return F(1);
}
static int ov(int x) noexcept { return x; }
static int ov(char) { return 7; }
int cpp_test_entry() {
  static_assert(K<int(int)>::v == 1 && K<int(int) noexcept>::v == 2 && K<W>::v == 3 &&
                K<int(char) const & noexcept>::v == 4 && K<int() &&>::v == 5 && K<int() volatile>::v == 6 &&
                K<Q>::v == 0 && K<X>::v == 0);
  static_assert(same<decltype(a), int(int) noexcept> && !same<decltype(a), int(int)> &&
                same<decltype(&a), int (*)(int) noexcept> && same<decltype(true ? &a : &b), int (*)(int)> &&
                same<int(int) noexcept(false), int(int)>);
  int (M::*p)(int) const = &M::f;
  int (M::*n)(int) const noexcept = &M::f;
  name(&a);
  name(&b);
  name(p);
  name(n);
  int (*l)(int) noexcept = [](int v) noexcept { return v * 5; };
  int (*l2)(int) = l;
  int (*o)(int) noexcept = ov;
  M m;
  name(&M::g);
  return call(a, 1) + call(b, 1) * 10 + which(a) * 100 + which(b) * 1000 + pick(a) * 10000 + pick(b) * 100000 +
         member(&M::f) + member(&M::g) + member(&M::h) + (m.*p)(3) + (m.*n)(4) + l2(2) + o(1) + viaplain<a>() +
         vianoex<a>() * 1000000 + (p == n) * 10000000 + noexcept((m.*n)(1)) + noexcept(o(1)) * 3 +
         noexcept(l2(1)) * 5;
}
'''),
    ('qualified-function-types', 10321598, r'''
#include <functional>
#include <type_traits>
#include <utility>
#include <exception>
#include <typeinfo>
static int a(int x) noexcept { return x + 1; }
struct M {
  int v;
  int f(int x) const noexcept { return v + x; }
  int g() & { return v; }
};
static void t() noexcept {}
static void u() {}
template <class Sig>
struct Any;
template <class R, class... P>
struct Any<R(P...) const> {
  static constexpr int k = 1;
  template <class F>
  using Ok = std::enable_if_t<std::is_invocable_r<R, std::decay_t<F>, P...>::value>;
};
template <class R, class... P>
struct Any<R(P...) const noexcept> {
  static constexpr int k = 2;
};
template <bool N, class R, class... P>
using Inv = R(void *, P...) noexcept(N);
template <bool N, class R, class... P>
struct Core {
  Inv<N, R, P...> *p;
  static R run(void *, P... x) noexcept(N) { return (R() + ... + x) + N * 100; }
  R go(P... x) {
    p = run;
    return p(nullptr, x...);
  }
};
int cpp_test_entry() {
  std::function<int(int)> f = a, g = &a;
  f = a;
  int r = f(1) + g(2);
  M m{5};
  r += std::invoke(&M::f, m, 3) * 10 + std::invoke(a, 4) * 100;
  static_assert(std::is_function_v<int(int) const noexcept> && std::is_function<decltype(a)>::value &&
                !std::is_const_v<int() const>);
  static_assert(std::is_invocable_v<decltype(&a), int> && std::is_nothrow_invocable_v<decltype(&a), int> &&
                !std::is_nothrow_invocable_v<int (*)(int), int> &&
                std::is_nothrow_invocable_v<decltype(&M::f), M &, int>);
  static_assert(std::is_same_v<std::decay_t<decltype(a)>, int (*)(int) noexcept> &&
                std::is_convertible_v<int (*)(int) noexcept, int (*)(int)> &&
                !std::is_convertible_v<int (*)(int), int (*)(int) noexcept> &&
                !std::is_assignable_v<int (*&)(int) noexcept, int (*)(int)>);
  r += Any<int() const>::k * 1000 + Any<int() const noexcept>::k * 10000;
  Core<true, int, int, int> c;
  Core<false, long, int> d;
  r += c.go(1, 2) * 100000 + int(d.go(7));
  try {
    throw &t;
  } catch (void (*p)()) { r += 1; }
  try {
    try {
      throw &u;
    } catch (void (*p)() noexcept) { r += 1000; }
  } catch (void (*p)()) { r += 2; }
  r += typeid(&t) == typeid(&u) ? 5000 : 0;
  auto h = &t;
  h = t;
  std::pair<void (*)(), int> q(t, 1);
  void (*const *w)() = &q.first;
  return r + (*w == t) + (h != u) * 2;
}
'''),
    ('results-by-reference', 82123460, r'''
template <class T> struct Name { static constexpr int id = 1; };
template <class R, class A> struct Name<R &(*)(A)> { static constexpr int id = 2; };
template <class R, class A> struct Name<R &&(*)(A)> { static constexpr int id = 3; };
template <class R, class A> struct Name<R *&(*)(A)> { static constexpr int id = 4; };
template <class R, class A> struct Name<R &(A)> { static constexpr int id = 5; };
template <class T> int size(T) { return sizeof(T); }
template <class T> T *null() { return 0; }
struct C { int &get(int); const int &both(int) const; };
template <class T> struct Member { static constexpr int id = 0; };
template <class R, class A> struct Member<R &(C::*)(A)> { static constexpr int id = 1; };
template <class R, class A> struct Member<R &(C::*)(A) const> { static constexpr int id = 2; };
template <class T> using Ref = Name<T &(*)(T)>;
int value = 7;
const int &pick(int) { return value; }
int cpp_test_entry() {
  Name<const int &(*)(int)> a; Name<int &&(*)(int)> b; Name<int *&(*)(int)> c; Name<int &(int)> d;
  const int &(*f)(int) = static_cast<const int &(*)(int)>(pick);
  int total = a.id * 10000 + b.id * 1000 + c.id * 100 + d.id * 10 + Ref<long>::id;
  total += Member<int &(C::*)(int)>::id * 100000 + Member<decltype(&C::both)>::id * 1000000;
  return total + size<const int &(*)(int)>(pick) * 10000000 + (null<int &(*[3])(int)>() == 0) + f(1);
}
'''),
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
