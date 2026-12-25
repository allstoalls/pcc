"""Constructor templates that a class defines.

N4659 [temp.mem], [temp.deduct.call], [class.copy.ctor]/5, [class.conv.ctor].
Initialization deduces the arguments. A specialization converts values as any
constructor does, and is never a copy constructor
(`constructor_templates.py`). It can still fit an object of the class better
than the implicit copy, as `T(U &&)` does for one that is not const.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY as LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = [
    ('deduced-from-each-initializer', 295371, '''
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct A {
  int v;
  template <class T> A(T x) : v((int)sizeof(T)) { note(v); }
  A(int x) : v(x) { note(20); }
  A(const A &other) : v(other.v + 100) { note(21); }
  template <class T, class U> explicit A(const T &a, U *b, int k = 3) : v((int)a + (int)*b + k) { note(v); }
  ~A() { note(22); }
};
static int f(const A &a) { return a.v; }
int cpp_test_entry() {
  short s = 1;
  long l = 5;
  {
    A a(s), b(7), c('c'), d(a), e(2.5, &l), g(2.5f, &s, 9);
    const A h(d);
    A i = l;
    note(h.v);
    note(f(s));
    note(f(4));
  }
  return trace;
}
'''),
    ('functions-and-closures-as-arguments', 927002, '''
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct F {
  int n;
  template <class G> F(const G &g) : n(g(4)) {}
  int m() const { return n; }
};
static int twice(int x) { return x * 2; }
template <class T> static int add(int x) { return x + (int)sizeof(T); }
static int run(const F &f) { return f.m(); }
struct H { int (*p)(int); template <class G> H(G q) : p(q) {} ~H() {} };
static int call(const H &h) { return h.p(3); }
int cpp_test_entry() {
  int k = 5;
  F a(twice);
  F b = [k](int x) { return x * k; };
  F c([](int x) { return x + 9; });
  note(a.m()); note(b.m()); note(c.m()); note(run(twice)); note(run(add<char>));
  note(run([&](int x) { k++; return x + k; }));
  H h = add<char>;
  note(call(add<char>)); note(call(&add<int>)); note(call(h));
  return trace;
}
'''),
    ('forwarding-reference-does-not-hide-the-copy', 955362, '''
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct A {
  int v;
  template <class T> A(T &&x) : v((int)sizeof(x)) { note(1); }
  A(const A &other) : v(other.v) { note(2); }
};
int cpp_test_entry() {
  A a(1);
  const A b(a);
  A c(b);
  note(a.v); note(c.v);
  return trace;
}
'''),
    ('iterator-pairs-and-overloads', 188454, '''
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct V {
  int t;
  template <class I> V(I b, I e) : t(0) { for (; b != e; ++b) t += *b; }
  V(int n, int x) : t(n * x) {}
};
struct W { V v; W(const int *p) : v(p, p + 3) {} W(int q) : v(q, 2) {} };
int cpp_test_entry() {
  int a[] = {1, 2, 3};
  W w(a), x(5);
  V y{a, a + 2};
  V *z = new V(a + 1, a + 3);
  note(w.v.t); note(x.v.t); note(y.t); note(z->t);
  delete z;
  return trace;
}
'''),
    ('conversions-between-specializations', 515360, '''
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
template <class T> struct B {
  T v;
  template <class U> B(const B<U> &other) : v((T)other.v) { note((int)sizeof(U)); }
  B(T x) : v(x) {}
  B(const B &other) : v(other.v) { note(30); }
  template <class U> B(U *p, int n) : v((T)p[n]) { note(31); }
};
static int f(const B<long> &b) { return (int)b.v; }
int cpp_test_entry() {
  B<int> a(3);
  B<int> b(a);
  B<long> c(a);
  B<double> d(c);
  short s[] = {4, 5};
  B<int> e(s, 1);
  const B<long> &r = a;
  note(b.v); note((int)c.v); note((int)d.v); note(e.v); note((int)r.v); note(f(d));
  return trace;
}
'''),
    ('bases-and-members', 7009, '''
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct Base { int n; Base() : n(0) {} template <class T> Base(T *, int k) : n(k) {} };
template <class T> struct W : Base {
  T *q;
  W(T *p) : Base(p, 7), q(p) {}
  template <class U> W(U u, T *p) : Base(&u, (int)u), q(p) {}
};
struct M { W<int> w; M(int *p) : w(p) {} M(long l, int *p) : w(l, p) {} };
int cpp_test_entry() {
  int x = 3;
  M a(&x), b(9L, &x);
  note(a.w.n); note(b.w.n); note(*b.w.q);
  return trace;
}
'''),
    ('local-and-unnamed-namespace-types', 2019, '''
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
namespace { struct L { int k; }; }
struct A { int v; template <class T> A(T x) : v(x.k) {} };
struct Z { int k; };
int cpp_test_entry() {
  struct M { int k; };
  L l = {2};
  Z z = {3};
  M m = {4};
  A a(l), b(z), c(m);
  note(a.v); note(b.v); note(c.v);
  return trace;
}
'''),
    ('a-better-fit-than-the-implicit-copy', 259246, '''
struct Kept {
  int a;
  Kept(int x) : a(x) {}
  template <class V> Kept(V &&) : a(20) {}
};
template <class T> struct Any {
  int a;
  Any(T &&) : a(1) {}
  template <class V> Any(V &&) : a(2) {}
};
struct Ended {
  int a;
  Ended(int x) : a(x) {}
  template <class V> Ended(V &&) : a(30) {}
  ~Ended() {}
};
struct Holder { Kept k; Holder(Kept &r) : k(r) {} Holder(const Kept &r, int) : k(r) {} };
int cpp_test_entry() {
  int trace = 0;
  auto note = [&](int value) { trace = (trace * 31 + value) % 1000003; };
  Kept k(3);
  const Kept c(4);
  Kept direct(k), copied = k, listed{k}, fixed(c), moved(static_cast<Kept &&>(k)), made = Kept(5), assigned(6);
  assigned = k;
  Kept &r = k;
  note(direct.a); note(copied.a); note(listed.a); note(fixed.a); note(moved.a); note(made.a); note(assigned.a);
  note(Kept(r).a); note(Holder(k).k.a); note(Holder(k, 0).k.a);
  Any<int> x(5), lvalue(x), rvalue(static_cast<Any<int> &&>(x));
  note(x.a); note(lvalue.a); note(rvalue.a);
  Ended e(7);
  const Ended f(8);
  Ended from_lvalue(e), from_const(f), from_rvalue(static_cast<Ended &&>(e));
  note(from_lvalue.a); note(from_const.a); note(from_rvalue.a);
  return trace;
}
'''),
    ('greedy-parameter', 42, r'''
struct A{int v;A(int x):v(x){}template<class T>A(T&&):v(20){}}; int f(A a){return a.v;}
  int cpp_test_entry(){A a(3);return f(a)+22;}
'''),
    ('greedy-result', 42, r'''
struct A{int v;A(int x):v(x){}template<class T>A(T&&):v(20){}}; A f(A&a){return a;}
  int cpp_test_entry(){A a(3);return f(a).v+22;}
'''),
    ('greedy-capture', 42, r'''
struct A{int v;A(int x):v(x){}template<class T>A(T&&):v(20){}};
  int cpp_test_entry(){A a(3);auto f=[a]{return a.v;};return f()+22;}
'''),
]
INVALID = [
    ('struct A{template<class T>A(T)=delete;A(int){}};int main(){A a(1);A b(2.0);return 0;}', 'cpp.use-of-deleted-function'),
    ('struct A{template<class T>explicit A(T){}};int main(){A b=1;return 0;}', 'cpp.no-viable-overload'),
    ('struct A{template<class T>A(T){}template<class U>A(U){}};int main(){return 0;}', 'cpp.redeclaration'),
    ('struct A{template<class T>A(int){}};int main(){A a(1);return 0;}', 'cpp.no-viable-overload'),
    ('struct A{template<class T>A(T x){x.none();}};int main(){A a(1);return 0;}', 'cpp.invalid-member-access'),
]
# Valid C++17 that stays diagnosed.
GAPS = [
    ('struct A{int v;template<class T>A(T x);};template<class T>A::A(T x):v(x){}int main(){A a(3);return a.v-3;}', 'cpp.unsupported.member-templates'),
]


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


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


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
