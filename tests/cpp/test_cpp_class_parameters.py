"""Parameters of class types that a constructor copies or a destructor destroys.

N4659 [expr.call]/4, [class.temporary], [dcl.fct.default], Itanium C++ ABI 3.1.1.
The caller constructs the object, passes its address and destroys it at the end
of the full-expression. A default argument of a class or reference type is
evaluated by each call that uses it. GAPS are explicit.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY as LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('captured-and-discarded-values', 1720, '''
int live;
struct T { int v; T(int a) : v(a) { live++; } T(const T &o) : v(o.v) { live++; } ~T() { live--; } };
T made() { return T(5); }
int after() { return (made(), 42); }
T last() { return (T(1), T(2)); }
int captured() { T t(7); auto l = [t] { return t.v; }; auto m = l; return l() + m() + live; }
int cpp_test_entry() { int a = captured(); int b = after(); int c = last().v; return a * 100 + (b + c - 24) + live * 10000; }
'''),
    ('caller-owns-the-object', 394688422, RECORDER + r'''
int live, copies, moves;
struct T { int v; T(int x) : v(x) { live++; } T(const T &o) : v(o.v) { live++; copies++; } T(T &&o) : v(o.v) { o.v = -1; live++; moves++; } ~T() { live--; v = -7; } };
int f(T t) { t.v++; return t.v; }
int g(int a, T t, T u) { return a * 100 + t.v * 10 + u.v; }
int h(const T t) { return t.v; }
T id(T t) { return t; }
struct M { int k; int m(T t) const { return k + t.v; } static int s(T t) { return t.v; } T keep; M(T t, int k) : k(k), keep(t) {} };
template <class U> int tm(U u) { return u.v * 2; }
struct D : T { D() : T(8) {} };
int nested(T a) { return f(a) + a.v; }
int loop(T t) { int s = 0; for (int i = 0; i < 3; i++) s += f(t); return s; }
int cond(bool b, T t) { return b ? f(t) : g(1, t, 2); }
int lam(T t) { auto l = [&t](T u) { return t.v * 10 + u.v; }; auto r = [&t] { return t.v; }; return l(5) + r(); }
void ref(T t) { T &r = t; r.v = 5; T *p = &t; printf("%d %d\n", p->v, t.v); }
static void program() {
  T t(3);
  printf("%d %d | %d %d %d\n", f(t), t.v, live, copies, moves);
  printf("%d %d %d %d\n", f(T(4)), live, copies, moves);
  printf("%d %d %d %d\n", f(5), live, copies, moves);
  printf("%d %d %d %d\n", f(static_cast<T &&>(t)), t.v, copies, moves); t.v = 3;
  printf("%d %d %d\n", g(1, t, 2), h(t), live);
  printf("%d", id(t).v); printf(" %d %d %d\n", live, copies, moves);
  { M m(t, 2); printf("%d %d %d %d\n", m.m(t), M::s(9), m.keep.v, live); }
  printf("%d %d %d\n", tm(t), live, copies);
  D d; printf("%d %d\n", f(d), live);
  printf("%d %d %d %d\n", nested(t), loop(t), cond(true, t), cond(false, t));
  printf("%d %d\n", lam(t), live); ref(t);
  int x = f(t) + f(T(1)); T y = id(T(6)); printf("%d %d %d %d %d\n", x, y.v, live, copies, moves);
  if (f(t) == 4 && f(t) == 5) printf("no\n"); while (f(t) == 0) {}
  f(t); printf("%d\n", live);
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('members-operators-and-library-classes', 1099059149, r'''
#include <string>
#include <memory>
#include <utility>
#include <vector>
''' + RECORDER + r'''
int live;
struct T { int v; T(int x) : v(x) { live++; } T(const T &o) : v(o.v) { live++; } ~T() { live--; }
  int plus(T o) const { return v + o.v; } static int twice(T o) { return o.v * 2; } T made(T o) const { return T(v + o.v); }
  friend int minus(T a, T b) { return a.v - b.v; } T operator+(T o) const { return T(v + o.v); } bool operator<(T o) const { return v < o.v; } T &operator=(T o) { v = o.v; return *this; } };
struct E { int eq(E) const { return 1; } static int st(E, int a) { return a; } };
struct V { virtual int f(T t) { return t.v; } virtual ~V() {} }; struct W : V { int f(T t) override { return t.v * 3; } };
struct X { std::string s; std::unique_ptr<int> p; X(std::string s, std::unique_ptr<int> p) : s(std::move(s)), p(std::move(p)) {} void set(std::string t) { s = std::move(t); } };
int len(std::string s) { s += "!"; return (int)s.size(); }
int own(std::unique_ptr<int> p) { return *p; }
std::string join(std::string a, std::string b) { a.append(b); return a; }
template <class U> struct Box { U v; int n; Box(U u, int k) : v(u), n(k) {} void set(U u) { v = u; n++; } U get() const { return v; } template <class A> int with(A a) { return a.v; } };
template <class U, class... A> int all(U u, A... a) { return u.v + (0 + ... + a.v); }
template <class F> int call(F f) { return f(T(4)); }
int def(T t = T(11), T u = 12) { return t.v + u.v; }
struct Big { char c[40]; int k; Big(int a) : k(a) {} Big(const Big &o) : k(o.k + 1) {} };
int big(Big b, int z) { return b.k * z; }
int thrown(T t, int a) { if (a) throw t.v; return 0; }
int vec(std::vector<int> v) { v.push_back(1); return (int)v.size(); }
static void program() {
  { T a(3), b(4); printf("%d %d %d %d %d %d\n", a.plus(b), T::twice(a), a.made(b).v, minus(a, b), (a + b).v, a < b); a = b; printf("%d %d\n", a.v, live); }
  E e; printf("%d %d\n", e.eq(E()), E::st(e, 5));
  { W w; V &v = w; T a(3); printf("%d %d %d\n", v.f(a), v.V::f(T(6)), live); }
  { X x("ab", std::unique_ptr<int>(new int(5))); x.set("cdef"); printf("%s %d\n", x.s.c_str(), *x.p); }
  std::string s = "xyz"; printf("%d %d %d %s\n", len(s), len("four"), (int)s.size(), join(s, "w").c_str());
  std::unique_ptr<int> p(new int(9)); printf("%d %d\n", own(std::move(p)), p == nullptr);
  { Box<T> x(T(1), 0); x.set(T(7)); T t(8); x.set(t); printf("%d %d %d\n", x.get().v, x.n, x.with(t)); }
  printf("%d %d %d\n", all(T(1), T(2), T(3)), call([](T t) { return t.v * 5; }), live);
  printf("%d %d\n", def(), def(1)); printf("%d\n", big(1, 3)); Big q(4); printf("%d\n", big(q, 2));
  try { T k(21); thrown(k, 1); } catch (int a) { printf("%d %d\n", a, live); }
  std::vector<int> v(3); printf("%d %d\n", vec(v), (int)v.size());
  printf("%d\n", live);
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('constructor-lists-and-own-class', 1087402136, RECORDER + r'''
int live;
struct M { int a; M(int a) : a(a) { live++; } M(const M &o) : a(o.a + 10) { live++; } ~M() { live--; } };
struct S { int k; S(M m, int z) : k(m.a + z) {} };
struct P { M a, b; P(M x, M y) : a(x), b(y) {} };
S make(M m) { return {m, 2}; }
template <int N> struct Text { const char *at; Text(const char *p) : at(p) {} Text(const Text &o) : at(o.at + N) {} ~Text() {}
  int less(Text<N> other, bool equal) { return at[0] < other.at[0] || equal; } int less(Text<N> other) { return less(other, false); } };
struct Deleted { ~Deleted() = delete; int x; }; void takes(Deleted);
extern "C" M linked(M m) { return m; }
static void program() {
  M m(1); S s{m, 4}; S t = {m, 5}; S u = make(m); S *p = new S{m, 6}; printf("%d %d %d %d %d\n", s.k, t.k, u.k, p->k, live); delete p;
  P q{m, M(4)}; printf("%d %d %d\n", q.a.a, q.b.a, live);
  Text<1> x("abc"), y("bca"); printf("%d %d %d\n", x.less(y), y.less(x), y.less(x, true)); printf("%d %d\n", linked(m).a, live);
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('default-arguments', 1429181358, RECORDER + r'''
int live, made; struct T { int v; T(int a) : v(a) { live++; made++; } T(const T &o) : v(o.v) { live++; } ~T() { live--; } };
struct E {}; struct Point { int x, y; }; int value = 42; Point origin{3, 4}; T kept(7); T &object() { return kept; }
int by_reference(const T &s = T(3)) { return s.v; } int by_object(const T &s = object()) { return s.v; } int by_variable(int &r = value) { return r++; }
int by_scalar(const int &n = 5) { return n; } int by_value(T t = T(11), T u = 12) { return t.v + u.v; } int empty(int a, E = E{}) { return a; } int aggregate(Point p = Point{1, 2}, const Point &q = origin) { return p.x + p.y + q.x + q.y; }
template <class U> struct B { U v; B(U x) : v(x) {} ~B() {} }; template <class U> int generic(U a, const B<U> &b = B<U>(5)) { return a + b.v; }
struct S { int n; S(const int &n = value) : n(n) {} int m(const T &t = T(9)) const { return t.v + n; } static int s(T t = 8) { return t.v; } };
static void program() {
  printf("%d %d %d %d\n", by_reference(), by_reference(4), live, made); printf("%d %d\n", by_object(), by_object(2)); printf("%d", by_variable()); printf(" %d %d\n", by_variable(), value);
  printf("%d %d %d %d\n", by_scalar(), by_value(), by_value(1), live); printf("%d %d %d\n", empty(3), aggregate(), aggregate({5, 6})); printf("%d\n", generic(1));
  S a, b(2); printf("%d %d %d %d %d %d\n", a.n, b.n, a.m(), b.m(1), S::s(), live);
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('empty-classes-with-constructors', 525832595, RECORDER + r'''
struct Tag { Tag(int v) { printf("t%d ", v); } explicit Tag(const char *s) { printf("%s ", s); } };
struct Null { enum class In { it }; explicit constexpr Null(In) {} }; inline constexpr Null null{Null::In::it};
struct Any { template <class T> Any(const T &) { printf("any "); } Any() {} };
struct Base { Base() {} Base(int, int) {} }; struct Derived : Base { Derived() : Base(1, 2) { printf("d "); } };
int f(Tag, int a) { return a; } int g(Null) { return 1; } int g(int *) { return 2; } Tag h(int v) { return v; } Tag k() { return Tag("k"); } int m(Any) { return 5; } int n(Base) { return 6; }
template <class T> struct Opt { T v; bool on; Opt(Null) : v(), on(false) {} Opt(T t) : v(t), on(true) {} Opt &operator=(Null) { on = false; return *this; } };
template <class T> bool operator==(const Opt<T> &o, Null) { return !o.on; }
int next() { printf("n "); return 1; }
int o(Opt<int> x = null, int y = 2) { return x.on ? x.v : -y; }
static void program() {
  printf("%d\n", f(1, 2)); printf("%d\n", f(Tag(3), 4)); Tag t(5); printf("%d\n", f(t, 6)); printf("%d\n", f(h(7), 8)); printf("%d\n", f(k(), next()));
  printf("%d %d\n", g(null), g(nullptr)); printf("%d\n", m(3)); printf("%d %d\n", n(Base()), n(Derived())); Tag u = h(4); Tag w{6}; f(Tag{7}, 1); f({8}, 1); u = w; printf("\n");
  Opt<int> a(null), b = 3; b = null; printf("%d %d %d\n", a == null, b == null, Opt<int>(4) == null); printf("%d %d %d\n", o(), o(5), o(null, 3));
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('converted-constructor-arguments', 2018446513, r'''
''' + RECORDER + r'''
struct Unit { int u; };
struct Value { int v; Value(Unit a) : v(a.u) {} Value(int a) : v(-a) {} };
struct Traced { int v; template <class T> Traced(T &&a) : v(sizeof(a)) {} Traced(const Traced &o) : v(o.v) {} ~Traced() {} };
struct Convertible { int u; operator Value() const { return Value(Unit{u + 1}); } };
struct Object {
  int w;
  Object(Value a, int b) : w(a.v * 10 + b) {}
};
struct Member { Object w; Member() : w(Unit{7}, 1) {} };
struct Based : Object { Based() : Object(Unit{6}, 1) {} };
struct Held { int w; Held(Traced a, int b) : w(a.v * 10 + b) {} };
struct Constant { int v; constexpr Constant(Unit a) : v(a.u) {} };
struct Folded { int w; constexpr Folded(Constant a, int b) : w(a.v * 10 + b) {} };
constexpr Folded folded(Unit{3}, 4);
static_assert(folded.w == 34);
static int value(Object w) { return w.w; }
static int reference(const Object &w) { return w.w; }
int cpp_test_entry() {
  Object local(Unit{3}, 4), braced{Unit{2}, 5}, scalar(6, 1);
  printf("%d %d %d\n", local.w, braced.w, scalar.w);
  printf("%d %d\n", value(Object(Unit{3}, 4)), reference(Object(Unit{8}, 4)));
  Convertible c{3};
  Object named(c, 4), temporary{Convertible{5}, 6};
  printf("%d %d\n", named.w, temporary.w);
  Object *p = new Object(Unit{2}, 1);
  Object array[2] = {Object(Unit{1}, 1), {Unit{1}, 2}};
  printf("%d %d %d\n", p->w, array[0].w, array[1].w);
  delete p;
  printf("%d %d %d\n", Member().w.w, Based().w, Held(Unit{1}, 4).w);
  return recorded();
}
'''),
    ('converted-results', 1678, r'''
#include <string>
#include <vector>
template <class T> struct View { const T *p; unsigned long n; View() : p(nullptr), n(0) {}
  View(const std::vector<T> &v) : p(v.data()), n(v.size()) {} T sum() const { T t{};
  for (unsigned long i = 0; i < n; i++) t += p[i]; return t; } }; struct Len { unsigned long n;
  Len(const std::string &s) : n(s.size()) {} };
std::vector<int> upto(int k) { std::vector<int> v; for (int i = 1; i <= k; i++) v.push_back(i); return v; }
  std::string word() { return "abcdef"; } int free2(View<int> a, View<int> b) { return a.sum() * 100 + b.sum(); }
  struct S { int m(View<int> a, Len l) const { return a.sum() * 10 + l.n; } static int s(View<int> a) {
  return a.sum(); } S(View<int> a, Len l) : k(a.sum() + l.n) {} int k; int operator()(View<int> a) const {
  return a.sum() + k; } int operator+(View<int> a) const { return k - a.sum(); } virtual int w(View<int> a) {
  return a.sum() * 2; } virtual ~S() {} };
int cpp_test_entry() { S s(upto(4), word()); int r = free2(upto(3), upto(4));
  r += s.m(upto(5), word()) * 3 + S::s(upto(6)) + s(upto(2)) * 7 + (s + upto(3)) * 11 + s.w(upto(3)) * 13;
  auto f = [](View<int> v, Len l) { return v.sum() * l.n; };
  return r + f(upto(7), word()) + s.m(upto(1), std::string("xy")); }
'''),
    ('converted-results-in-member-calls', 198, r'''
#include <vector>
template <class T> struct Ref { const T *p; unsigned long n;
  Ref(const std::vector<T> &v) : p(v.data()), n(v.size()) {} Ref(const T *q, unsigned long m) : p(q), n(m) {} };
using R = Ref<int>; inline std::vector<int> twice(R r) { std::vector<int> v;
  for (unsigned long i = 0; i < r.n; i++) v.push_back(r.p[i] * 2); return v; }
struct T { std::vector<int> s{1, 2, 3}; int sum = 0; R sizes() const { return R(s); } void set(R a, R b) {
  for (unsigned long i = 0; i < a.n; i++) sum += a.p[i] + b.p[i] * 10; } void run(int k) { switch (k) { case 1: {
  set(sizes(), twice(sizes())); break; } default: set(twice(sizes()), sizes()); } } };
int cpp_test_entry() { T t; t.run(1); t.run(2); return t.sum; }
'''),
)
# Rejected by both compilers.
INVALID = (
    ('struct R{R(){}R(const R&)=delete;};void f(R r){}void g(){R a;f(a);}', 'cpp.use-of-deleted-function'),
    ('struct S{int v;S(int x):v(x){}S(const S&)=delete;S(S&&o):v(o.v){}~S(){}};int f(S s){return s.v;}int g(){S a(4);return f(a);}', 'cpp.use-of-deleted-function'),
    ('struct T{int v;T(int a):v(a){}T(const T&o):v(o.v){}~T(){}};int f(T);int g(){return f(nullptr);}', 'cpp.no-viable-overload'),
    ('struct S{int v;explicit S(int a):v(a){}~S(){}};int f(S);int g(){return f(1);}', 'cpp.no-viable-overload'),
    ('struct S{S(int){}~S(){}private:S(const S&){}};int f(S);int g(S&s){return f(s);}', 'cpp.member-access'),
    ('struct T{int v;T(int a):v(a){}T(const T&o):v(o.v){}~T(){}};int f(T&t=T(1));', 'cpp.invalid-reference-binding'),
    ('struct S{private:~S(){}};int f(S s){return 0;}int g(S&s){return f(s);}', 'cpp.member-access'),
)
# Valid programs that are not implemented.
GAPS = (
    ('struct P{int x,y;};int f(P p={1,2});', 'cpp.unsupported.default-argument-context'),
    ('struct T{int v;T(int a):v(a){}T(const T&o):v(o.v){}~T(){}};int f(int,...);int g(T&t){return f(1,t);}', 'cpp.unsupported.class-value-abi'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++17') == expected


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code


@pytest.mark.parametrize('source', [row[0] for row in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++17')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
