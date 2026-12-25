"""Plain function templates that are called with classes, enumerations, arrays or functions.

Such a template is bound once to a typed Pattern, which has no rules for these
arguments. The call moves it to the lane that binds its tokens for each
specialization (`retained_templates.bind_tokens`), and so does a body that a
Pattern cannot hold. The names still mean what they meant at the definition.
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
    ('classes-and-numbers', 577431511, r'''
''' + RECORDER + r'''
struct Money { long cents; Money operator+(Money o) const { return Money{cents + o.cents}; } };
bool operator<(Money a, Money b) { return a.cents < b.cents; }
template <class T> T sum(T a, T b) { return a + b; }
template <class T> T least(T a, T b) { if (b < a) return b; return a; }
template <class T> T both(T a, T b) { return sum(least(a, b), sum(a, b)); }
int cpp_test_entry() {
  printf("%d %.2f %ld", both(1, 2), both(1.5, 0.25), both(Money{250}, Money{199}).cents);
  const char *names[] = {"b", "a"};
  printf(" %s %d\n", least(names, names + 1)[0], *least("x", "x"));
  return recorded();
}
'''),
    ('by-value', 5141243, r'''
struct V { int a, b; V operator+(const V &o) const { return V{a + o.a, b + o.b}; }
  bool operator<(const V &o) const { return a < o.a; } };
template <class T> T plus(T x, T y) { return x + y; } template <class T> T twice(T x) { return plus(x, x); }
  template <class T> T largest(T a, T b) { if (a < b) return b; return a; }
int cpp_test_entry() { V v = plus(V{1, 2}, V{3, 4}); V w = twice(v);
  return plus(1, 2) + v.a * 10 + w.b * 100 + twice(7) * 10000 + largest(V{5, 0}, V{4, 1}).a * 1000000; }
'''),
    ('enums', 984356, r'''
enum Color { red, green = 5 }; enum class Q : char { a = 3, b }; template <class T> int code(T t) {
  return int(t) + 1; } template <class T> T same(T t) { T u = t; return u; }
int cpp_test_entry() {
  return code(green) + code(Q::b) * 10 + int(same(Q::a)) * 100 + code(3) * 1000 + code('a') * 10000; }
'''),
    ('pointers', 353, r'''
struct N { int v; N *next; }; template <class T> T last(T p) { T q = p; while (q->next) q = q->next; return q; }
  template <class T> int count(T b, T e) { int n = 0; while (b != e) { ++b; ++n; } return n; }
int cpp_test_entry() { N c{3, nullptr}, b{2, &c}, a{1, &b}; int x[5] = {}; N y[3];
  return last(&a)->v + count(x, x + 5) * 10 + count(y + 0, y + 3) * 100; }
'''),
    ('iterators', 4955096, r'''
#include <vector>
#include <string>
template <class It> int total(It from, It to) { int s = 0; for (; from != to; ++from) s += *from; return s; }
  template <class T> T join(T a, T b) { a += b; return a; }
int cpp_test_entry() { std::vector<int> v{1, 2, 3}; std::string s = join(std::string("ab"), std::string("cde"));
  int a[] = {4, 5};
  return total(v.begin(), v.end()) + total(a, a + 2) * 10 + int(s.size()) * 1000 + total(s.begin(), s.end()) * 10000; }
'''),
    ('references', 976, r'''
struct C { int n; C(int a) : n(a) {} C(const C &o) : n(o.n + 1) {} ~C() { n = 0; } };
  template <class T> void put(T &a, T b) { a = b; } template <class T> int look(T a) { T b = a; return b.n; }
int cpp_test_entry() { C a(1), b(5); put(a, b); int x = 1; put(x, 9); return a.n + look(b) * 10 + x * 100; }
'''),
    ('functions', 212155, r'''
int inc(int a) { return a + 1; } template <class F> int run(F f, int a) { return f(a); }
  template <class T> T pick(T a, T b) { return b; } struct S { int operator()(int a) const { return a * 3; } };
int cpp_test_entry() { int k = 2; auto l = [k](int a) { return a * k; }; auto p = pick(&inc, inc);
  return run(inc, 4) + run(S{}, 5) * 10 + run(l, 6) * 1000 + p(1) * 100000; }
'''),
    ('explicit-arguments', 1412, r'''
enum E { e0, e1 = 4 }; struct Z { int v[3]; }; template <class T> int size() { return sizeof(T); }
  template <class T> T make() { return T(); }
int cpp_test_entry() { return size<Z>() + size<E>() * 100 + int(make<E>()) + [] { Z z = make<Z>(); return z.v[1];
  }() + size<char>() * 1000; }
'''),
    ('mixed-order', 80541, r'''
struct P { int a; }; template <class T> int g(T t); template <class T> int f(T t) { return g(t) + 1; }
  int early(P p) { return f(p); } template <class T> int g(T) { return sizeof(T); } int g(P p) { return p.a; }
int cpp_test_entry() { P p{40}; return early(p) + f(2) * 100 + f(P{7}) * 10000; }
'''),
    ('statics', 123, r'''
struct T1 { int v; }; template <class T> int hits(T) { static int n; return ++n; } int cpp_test_entry() { hits(1);
  hits(T1{1}); hits(T1{2}); return hits(1) * 10 + hits(T1{0}) + hits(2.0) * 100; }
'''),
    ('definition-context', 159041, r'''
struct S { int v; };
int k(long) { return 1; }
template <class T> int f(T a) { return k(1) + h(a); }
int k(int) { return 100; }
int h(S s) { return s.v * 10; }
template <class T> T kept(T a) { return a; }
template <> S kept(S a) { a.v = 9; return a; }
template <class T> T made(T a) { a.v++; return a; }
template S made(S);
int (*pointer)(S) = f;
int cpp_test_entry() { S s{4}; return f(s) + kept(s).v * 1000 + made(s).v * 10000 + (pointer(s) == f(s)) * 100000; }
'''),
    ('bodies-beyond-patterns', 13422, r'''
struct N { int v; N *next; };
template <class T> int length(T p) { int n = 0; T q = p; while (q) { q = q->next; ++n; } return n; }
template <class T> int local(T t) { struct L { T held; } l{t}; return l.held + l.held; }
template <class T> int label(T t) { again: if (t > 3) { --t; goto again; } return t; }
template <class T> struct B { int r(T t) { return length(t); } };
int cpp_test_entry() { N b{2, nullptr}, a{1, &b}; B<N *> c;
  return length(&a) + local(21) * 10 + label(9) * 1000 + c.r(&b) * 10000; }
'''),
    ('value-initialized-function-pointers', 1115541, r'''
typedef int (*F)(int); int inc(int a) { return a + 1; } double dec(double a) { return a - 1; } double dec(int a) {
  return a - 2; }
template <class T> bool null() { return T() == nullptr && T{} == nullptr; } struct H { F f; H(F g = F()) : f(g) {}
  };
int cpp_test_entry() { F f = F(); F g = F(inc); F h = F(&inc); typedef double (*D)(int); D d = D(dec); H e, k(inc);
  return (f == nullptr) + g(3) * 10 + h(4) * 100 + int(d(7)) * 1000 + null<F>() * 10000 + (e.f == nullptr) * 100000 + (k.f == inc) * 1000000; }
'''),
    ('bodies-that-patterns-cannot-hold', 206303, r'''
int text(const char *s) { return *s; }
struct S { enum E { A = 7 }; int a; };
enum E { zero, three = 3 };
enum class Q { a, b };
E get() { return three; }
Q scoped() { return Q::b; }
E *none() { return nullptr; }
struct R { int v; R(int x) : v(x) {} R(const R &o) : v(o.v + 1) {} ~R() {} };
template <class T> int nested(T x) { return S::A + x; }
template <class T> T literal(T x) { return text("") + x; }
template <class T> int allocated() { T *p = new T[2]; p[1] = 5; int r = p[1]; delete[] p; return r; }
template <class T> int aligned(T t) { return alignof(T) * 10 + sizeof t; }
template <class T> int added(T x) { return get() + x; }
template <class T> bool compared(T x) { return scoped() == scoped() && none() == nullptr; }
template <class T> int cast(T x) { return int(scoped()) + three; }
template <int N> int chosen(int x) { switch (x) { case N: return 1; default: return 0; } }
template <class T> int size() { return sizeof(T); }
template <class T> int stored() { T x = 6; return x; }
template <class T> long distance(T first, T last) { return last - first; }
template <class T> T made(int x) { return T(x); }
template <class T> T copied(const T &x) { return x; }
int cpp_test_entry() {
  int a[4]{}, trace = 0;
  R r(3);
  int classes = made<R>(1).v * 100 + copied(r).v * 10 + made<int>(3);
  int values[] = {
      nested(1), literal(2), allocated<int>(), aligned(S{1}), added(1), int(compared(1)), cast(1),
      chosen<4>(4) * 10 + chosen<4>(5), size<int[3]>() + size<const int>() + size<int *>(),
      stored<volatile int>(), int(distance(a, a + 4)) * 10 + int(distance(7, 4)),
      classes};
  for (int value : values)
    trace = (trace * 31 + value) % 1000003;
  return trace;
}
'''),
    ('packs-for-fixed-parameters', 736042, r'''
template <class A, class B = char> struct V { A a; };
  template <class A, class B, class C = int, class D = long> struct M { A a; B b; };
  template <class A, int N> struct W { A a[N]; };
template <class... T> int f(const V<T...> &v) { return sizeof...(T); }
  template <class... T> int f(const M<T...> &m) { return sizeof...(T) * 10; }
  template <class... T> int g(M<int, T...> *m) { return sizeof...(T); }
  template <class A, int... N> int h(W<A, N...> &w) { return (N + ... + 0); }
int cpp_test_entry() { M<int, int> m{1, 2}; M<int, char, char> n{}; V<int> v{1}; V<int, int> w{1}; W<int, 7> x{};
  return f(m) + f(v) + f(n) * 100 + f(w) * 1000 + g(&m) * 10000 + h(x) * 100000; }
'''),
    ('statements-that-patterns-cannot-hold', 442427, r'''
struct Counter { int n; int next() { return ++n; } static int zero() { return 40; } };
struct Empty {};
int value = 42, made = 0;
Counter make() { ++made; return Counter{made}; }
template <class T> int written(T x) { return (int)x; }
template <class T> int declared(T x) { int later(int); return later(x); }
template <class T> int copied(T x) { Counter s{1}; Counter t = s; t.next(); return t.n * 10 + s.n + x; }
template <class T> T named(T x) { return value + x; }
template <class T> int discarded(T x) { make(); make(); return made + x; }
template <class T> T nothing() { return {}; }
template <class T> T listed(T x) { return {x}; }
template <class T> int member(T n) { return Counter::zero() + n; }
template <class T> int selected(T n) { switch (n) { case 1: return 5; case 2: n = 9; } return n; }
template <class T> int typed(T x) { using U = decltype(x); U y = x; return sizeof(y); }
template <class T> T same(T x) { return x; }
int later(int x) { return x * 3; }
int cpp_test_entry() {
  same(Empty{});
  int trace = 0;
  int values[] = {
      written(2.9), declared(4), copied(1), named(1), discarded(1), nothing<int>(), nothing<Counter>().n, listed(6),
      member(2), selected(1) * 100 + selected(2) * 10 + selected(3), typed('c') * 10 + typed(1L)};
  for (int one : values)
    trace = (trace * 31 + one) % 1000003;
  return trace;
}
'''),
)
INVALID = (
    'struct S{int v;};template<class T>T plus(T a,T b){return a+b;}S g(S a){return plus(a,a);}',
    'struct S{int v;};template<class T>T plus(T a,T b){return a+b;}int g(S a){return plus(a,1);}',
    'struct S{int v;};template<class T>T f(T a){return a.w;}int g(S a){return f(a).v;}',
    'struct S{int v;};template<class T>T f(T a){return a;}template<>S f<S>(S a);int g(S a){return f(a).v;}template<>S f<S>(S a){return a;}template<>S f<S>(S a){return a;}',
    'struct S{int v;};template<class T>void f(T t){return 1;}void g(S a){f(a);}',
    'struct S{int v;};template<class T>void f(T t){int t;}int g(S a){f(a);return 0;}',
    'struct S{int v;};template<class T>int f(T t){return undeclared;}int g(S a){return f(a);}',
    'struct S{int v;};template<class T>int f(T a){return k(1);}int k(int);int g(S a){return f(a);}',
    'enum E{a,b};template<class T>T f(T x){return x+1;}int g(){return f(a);}',
    'enum class E{a,b};template<class T>int f(T x){return x+1;}int g(){return f(E::a);}',
    'template<class T>int f(T x){return 1;}int g(){return f<int&>(3);}',
)
GAPS = (
    ('template<class T>int f(T t){struct L{T held;int twice(){return held+held;}}l{t};return l.twice();}'
     'int g(){return f(1);}', 'cpp.unsupported.class-linkage'),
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
