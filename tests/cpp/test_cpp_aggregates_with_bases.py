"""Aggregate initialization of classes with public bases, and brace elision.

N4659 [dcl.init.aggr].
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
    ('bases', 286092848, r'''
#include <type_traits>
int trail = 0;
void note(int n) { trail = (trail * 7 + n) % 1000003; }
struct Method {
  int id;
  const char *name;
};
struct Alg {
  const Method *first, *second;
};
struct Ec : Alg {
  const int *group;
  int extra;
};
static const Method m1 = {1, "one"}, m2 = {2, "two"};
static const int g1 = 40;
const Alg *ec() {
  static const Ec d = {{&m1, &m2}, &g1};
  return &d;
}
struct Plain {
  int a;
  short b;
};
struct Two {
  double x;
};
struct Both : Plain, Two {
  char c;
  int d[2];
};
struct None {};
struct Empty : None {
  int k;
};
struct Repeat : None, Empty {
  long z;
};
struct Life {
  int a;
  ~Life() { note(a); }
};
struct Kept : Life {
  int k;
  ~Kept() { note(100 + k); }
};
struct Made {
  int a;
  Made(int n) : a(n * 2) { note(n); }
  Made(const Made &o) : a(o.a + 1) { note(50); }
  ~Made() { note(60); }
};
struct Outer : Made {
  Made m;
  int z = a + 5;
};
struct Tight {
  Tight() = default;
  Tight(int a, char b) : a(a), b(b) {}
  ~Tight() {}
  int a;
  char b;
};
struct Packed : Tight {
  char c;
  char d;
};
struct Default : Plain {
  int z = 9;
};
constexpr Both both = {{1, 2}, {3.5}, 'x', {4, 5}};
static_assert(both.a == 1 && both.b == 2 && both.x == 3.5 && both.c == 'x' && both.d[1] == 5, "");
Both table[] = {{{1, 2}, {3}, 'a', {4}}, {5, 6, 7.5, 'b', 8, 9}, {}};
int next() {
  static int n = 0;
  return ++n;
}
Both later = {{next(), 2}, {2.0 * next()}, 'z', {next(), next()}};
None none() {
  note(3);
  return None();
}
int sum(const Both &b) { return b.a + b.b * 2 + (int)(b.x * 4) + b.c * 3 + b.d[0] * 5 + b.d[1] * 7; }
int pick(Kept k) { return k.a * 3 + k.k; }
int pick(int) { return -1; }
template <class A, class B>
struct Pair : A, B {
  int n;
};
template <class T>
int total(T v) {
  Pair<Plain, Two> p{{v, 2}, {1.5}, 3};
  return p.a + p.b + (int)(p.x * 2) + p.n;
}
int cpp_test_entry() {
  const Ec *e = static_cast<const Ec *>(ec());
  int r = e->first->id + e->second->name[1] + *e->group + e->extra;
  for (auto &b : table) r = r * 3 % 100003 + sum(b);
  r = r * 3 % 100003 + sum(later) + sum(both);
  Empty a{none(), 4}, b{{}, 5}, c{None{}, 6};
  r += a.k + b.k * 2 + c.k * 3;
  Repeat p{{}, {{}, 7}, 8}, q = {None{}, a, 9};
  r += p.k + p.z * 2 + q.k * 3 + (int)q.z + (int)sizeof(Repeat);
  {
    Kept k{{5}, 6};
    Life l{7};
    Kept m{l, 8};
    Kept n = {Life{9}, 10};
    r += pick({{1}, 2}) + pick(Kept{{3}, 4}) + m.a + n.k;
  }
  {
    Outer o{1, 2};
    Outer s{Made(3), Made(4), 5};
    Made x(6);
    Outer t = {x, x};
    r += o.z + o.a + o.m.a + s.z + t.a + t.z + t.m.a;
  }
  {
    Packed k{{1, 'a'}, 'b', 'c'};
    static Packed z{Tight(2, 'd'), 'e', 'f'};
    Packed u{};
    r += k.a + k.b + k.c + k.d + z.a + z.b * 2 + z.c * 3 + z.d + u.a + u.c + (int)sizeof(Packed);
  }
  Default d{{1}}, f{}, h{{2, 3}, 4};
  r += d.z + d.a + f.z + h.z * h.b;
  Kept *heap = new Kept{{11}, 12};
  r += heap->a;
  delete heap;
  Both arr[2] = {{{next()}, {}, 'q'}, both};
  r += sum(arr[0]) + sum(arr[1]) + total(6);
  note(99);
  return (r % 100000) * 10000 + trail % 9973;
}
'''),
    ('elements-from-class-values', 55846460, r'''
#include <string>
#include <vector>
int trail = 0;
void note(int n) { trail = (trail * 7 + n) % 1000003; }
struct B {
  int a;
  ~B() { note(a); }
};
struct D {
  B b;
  int k;
};
struct E {
  D d;
  D e[2];
  int z;
};
B make(int n) {
  note(n + 20);
  return B{n};
}
struct F : B {
  std::string s;
  std::vector<int> v;
};
struct S {
  operator B() const {
    note(77);
    return B{31};
  }
};
int take(const D &d) { return d.b.a * 3 + d.k; }
int cpp_test_entry() {
  int r = 0;
  {
    D *p = new D{make(1), 2};
    r += take(*p);
    delete p;
  }
  {
    B x{9};
    r = r * 5 + take({make(2), 3}) + take(D{x, 4});
    D d{x, 5};
    r = r * 5 + take(d);
  }
  {
    B x{8};
    D e[2] = {make(3), 1, {x, 2}};
    D q[2][1] = {{{make(4), 3}}, {{x, 2}}};
    r = r * 5 % 10007 + take(e[0]) + take(e[1]) + take(q[0][0]) + take(q[1][0]);
  }
  {
    B x{7};
    E e{{make(5), 2}, {{make(6), 3}, {x, 4}}, 5};
    E f = {make(7), 1, make(8), 2, x, 3, 4};
    r = r * 5 % 10007 + take(e.d) + take(f.d) + take(f.e[1]) + e.z + f.z;
  }
  {
    S s;
    D d = {s, 6};
    D e[] = {s, 7, make(9), 8};
    r = r * 5 % 10007 + take(d) + take(e[0]) + take(e[1]);
  }
  {
    F f{{3}, "abc", {1, 2}};
    F g{make(10), "de", {4}};
    F h = f;
    r = r * 5 % 10007 + (int)f.s.size() + g.v[0] + h.v[1] + g.a;
    std::vector<F> v;
    v.reserve(4);
    v.push_back({{4}, "x", {}});
    v.push_back(F{make(4), "yy", {1}});
    r += (int)v[1].s.size() + v[0].a;
  }
  return r * 10000 + trail % 9973;
}
'''),
    ('functional-casts-and-initializers', 862411, r'''
int trail = 0;
void note(int n) { trail = (trail * 7 + n) % 1000003; }
struct Made {
  int a;
  Made(int n) : a(n * 2) { note(n); }
  Made(const Made &o) : a(o.a + 1) { note(50); }
  ~Made() { note(60); }
};
Made make(int n) { return Made(n); }
struct K : Made {
  int k;
  K(int n) : Made(Made(n)), k(n) {}
  K(char *) : Made(make(3)), k(1) {}
};
int cpp_test_entry() {
  trail = 0;
  { K o(1); }
  { K o(nullptr); }
  return trail;
}
'''),
)
VALID = (
    'struct A { int x; }; struct B { const A *a; }; struct D : B { const int *p; int k; }; static const A '
    'a1{1}; static const int z = 2; static const D d = {{&a1}, &z}; int g() { return d.a->x; }',
    'struct A { int x; }; struct B { const A *a; }; struct D : B { const int *p; int k; }; static const A '
    'a1{1}; static const int z = 2; int g() { const D d = {{&a1}, &z}; return d.a->x; }',
    'struct A { int x; }; struct B { const A *a; }; struct D : B { const int *p; int k; }; static const A '
    'a1{1}; static const int z = 2; int g() { static const D d = {&a1, &z}; return d.a->x; }',
    'struct A { int x; }; struct B { const A *a; }; struct D : B { const int *p; int k; }; int g(int z) { '
    'static D d = {{nullptr}, nullptr, z}; return d.k; }',
    'struct B { int a; }; struct D : B { int k; }; constexpr D d = {{4}, 5}; static_assert(d.a == 4 && d.k '
    '== 5, ""); int g() { static constexpr D e = {{4}, 5}; static_assert(e.a + e.k == 9, ""); return e.a; }',
    'struct B { int a; }; struct D : B { int k; }; struct H { D d; D e[2]; }; H h = {{{1}, 2}, {{{3}, 4}, '
    '{5, 6}}}; int g() { static H i = {{{1}, 2}, {{{3}, 4}, {5, 6}}}; D j[] = {{{1}, 2}}; static D k[] = '
    '{{{1}, 2}, {}}; return h.e[1].k + i.e[0].a + j[0].k + k[1].k; }',
    'struct B { int a; B(int a) : a(a) {} }; struct D : B { int k; }; int g() { static const D d = {{4}, '
    '5}; static D e = {4, 5}; return d.a + e.k; }',
    'struct B { }; struct D : B { int k; }; int g() { static const D d = {{}, 5}; static D e = {{}}; '
    'return d.k + e.k; }',
    'struct B { int a; }; struct D : B { int k; }; int f(D); int f(int *); int g() { D d{B{3}, 4}; B b{5}; '
    'D e = {b, 6}; return f({{1}, 2}) + f({1, 2}) + d.a + e.k + D{{7}, 8}.k; }',
    'struct B { }; struct D : B { int k; }; B b(); int g() { D d = {b(), 5}; D e{B{}, 6}; static constexpr '
    'D c{B{}, 7}; static_assert(c.k == 7, ""); return d.k + e.k; }',
    'struct B { int a = 3; }; struct D : B { int k = 4; }; int g() { D d{}; D e{{1}}; D f{{}, 2}; static D '
    'h{{}, 9}; constexpr D i{{}, 5}; static_assert(i.a == 3 && i.k == 5, ""); return d.k + e.k + f.a + h.a; }',
    'struct B { B(); int a; }; struct D : B { int k; }; int g() { D d{}; D e{{}, 2}; D f = {B(), 2}; '
    'static D h{{}, 9}; return d.k + e.k + f.a + h.a; }',
    'struct B { ~B(); int a; }; struct D : B { int k; ~D(); }; int g() { D d{{1}, 3}; D e{B{4}, 2}; static '
    'D h{{}, 9}; return d.k + e.k + h.a; }',
    'struct B { private: int a; }; struct D : B { int k; }; int g() { D d{{}, 3}; return d.k; }',
    "struct B { int a; ~B(); char c; }; struct D : B { char k; }; int g() { D d{{1, 'a'}, 'b'}; static D "
    "e{{1, 'a'}, 'b'}; return d.k + e.c; }",
    "struct B { ~B(); double a; char c; }; struct D : B { char k; int m; }; D top = {{1, 'a'}, 'b', 7}; D "
    "*get() { return new D{{2, 'c'}, 'd', 8}; }",
    'template <class... F> struct O : F... { using F::operator()...; }; template <class... F> O(F...) -> '
    'O<F...>; int g(int k) { auto o = O{[k](int a) { return a + k; }, [](char *) { return 2; }}; return '
    'o(3) + o((char *)nullptr); }',
    '#include <type_traits>\n'
    'struct B { int a; }; struct D : B { }; struct V : virtual B { int k; }; struct P : protected B {}; '
    'static_assert(std::is_aggregate<D>::value && !std::is_aggregate<V>::value && '
    '!std::is_aggregate<P>::value, ""); int g() { D d{{1}}; D e{2}; D f = {d}; return d.a + e.a + f.a; }',
    'struct B { }; struct C : B { }; struct D : B, C { int k; }; int g() { static D d = {{}, {{}}, 5}; D e '
    '= {{}, {}, 6}; return d.k + e.k + sizeof(D); }',
    'struct B { int &r; }; struct D : B { int k; }; int g(int &x) { D d{{x}, 2}; D e{x, 3}; return d.r + e.k; }',
    'struct B { ~B(); int a; }; struct D { B b; int k; }; int g() { D e{B{4}, 2}; return e.k; }',
    'struct B { ~B(); int a; }; struct D { B b; int k; }; B b(); int g() { D e = {b(), 2}; D f[] = {{b(), '
    '3}}; static D s{b(), 4}; return e.k + f[0].k + s.k; }',
    'struct B { ~B(); int a; }; struct D : B { int k; }; B b(); int g() { D e = {b(), 2}; D f[] = {{b(), '
    '3}}; static D s{b(), 4}; return e.k + f[0].k + s.k; }',
    'struct B { }; struct C { B b; }; struct D { C c; int k; }; int g() { static D d = {{{}}, 5}; D e = '
    '{{}, 6}; D f{C{{}}, 7}; return d.k + e.k; }',
    'struct B { }; struct C : B { }; int g() { C c{{}}; C d = {B{}}; static C e = {{}}; static constexpr C '
    'f{{}}; return sizeof(c); }',
    'struct B { ~B(); int a; }; struct D { B b; int k; }; B b(); D *f() { return new D{b(), 2}; } void '
    'h(const D &); int g(B &x) { h({b(), 3}); h(D{x, 4}); D d{x, 5}; D e[2] = {b(), 1, {x, 2}}; D q[2][1] '
    '= {{{b(), 3}}, {{x, 2}}}; return d.k; }',
    'struct B { ~B(); int a; }; struct D { B b; int k; }; struct E { D d; D e[2]; int z; }; B b(); int g(B '
    '&x) { E e{{b(), 2}, {{b(), 3}, {x, 4}}, 5}; E f = {b(), 1, b(), 2, x, 3, 4}; return e.z + f.z; }',
    'struct B { ~B(); int a; }; struct K : B { int k; K() : B(B{9}), k(1) {} K(int); }; B b(); K::K(int) : '
    'B(b()) {} int g() { K k; return k.k; }',
    'struct B { ~B(); int a; }; B b(); struct K : B { int k; K() : B{b()}, k(1) {} }; int g() { K k; '
    'return k.k; }',
    'struct B { ~B(); int a; }; B b(); struct K : B { int k; K(B &x) : B(x), k(1) {} }; int g(B &x) { K '
    'k(x); return k.k; }',
    'struct B { int a; }; B b(); struct K : B { int k; K() : B(b()), k(1) {} }; int g() { K k; return k.k; }',
    'struct B { ~B(); int a; }; struct D { D(B); }; B b(); int g() { D d(b()); return 1; }',
    'struct B { ~B(); int a; }; struct D { B b; int k; }; struct S { operator B() const; }; int g(S &s) { '
    'D d = {s, 6}; D e{S(s), 7}; return d.k; }',
    'struct P { int a, b; }; int g() { P p[] = {1, 2, 3}; static_assert(sizeof(p) == 2 * sizeof(P), ""); '
    'static P q[] = {1, 2, {3}, 4, 5}; static_assert(sizeof(q) == 3 * sizeof(P), ""); return p[1].a + q[2].b; }',
    'int g() { int p[][2] = {1, 2, 3}; static_assert(sizeof(p) == 4 * sizeof(int), ""); int q[][2][2] = '
    '{1, 2, 3, 4, 5}; static_assert(sizeof(q) == 8 * sizeof(int), ""); return p[1][0] + q[1][0][0]; }',
    'struct P { const char *n; int b[2]; }; P t[] = {"a", 1, 2, "b", 3, 4, {"c", {5}}, "d"}; '
    'static_assert(sizeof(t) == 4 * sizeof(P), ""); int g() { return t[1].b[1]; }',
    'struct N { char n[4]; int b; }; N t[] = {"abc", 1, "de", 2}; static_assert(sizeof(t) == 2 * '
    'sizeof(N), ""); int g() { return t[1].b; }',
    'struct P { int a, b; }; P z(); int g() { P p[] = {z(), 1, 2, z()}; static_assert(sizeof(p) == 3 * '
    'sizeof(P), ""); return p[1].a; }',
    'char s[][4] = {"abc", "de"}; static_assert(sizeof(s) == 8, ""); int g() { return s[1][0]; }',
    '#include <string>\n'
    'struct P { std::string a; int b; }; int g() { P p[] = {"a", 1, std::string("b"), 2}; '
    'static_assert(sizeof(p) == 2 * sizeof(P), ""); return p[1].b; }',
    '#include <type_traits>\n'
    '#include <utility>\n'
    'struct AnyT { template <class T> constexpr operator T() { return T(); } }; template <class V, class '
    'T, class... A> struct Br : std::false_type {}; template <class T, class... A> struct '
    'Br<std::void_t<decltype(T{std::declval<A>()...})>, T, A...> : std::true_type {}; struct SB { explicit '
    'SB() {} explicit SB(int) {} SB(const SB &) = delete; SB(SB &&) noexcept {} ~SB() {} int q[3]; }; '
    'struct F { unsigned a = 0; bool b = false; SB p; bool operator==(const F &) const { return true; } }; '
    'static_assert(!Br<void, F, AnyT, AnyT, AnyT, AnyT>::value, "4"); static_assert(!Br<void, F, AnyT, '
    'AnyT, AnyT, AnyT, AnyT, AnyT, AnyT, AnyT, AnyT, AnyT>::value, "10"); int f() { return Br<void, F, '
    'AnyT, AnyT, AnyT>::value * 2 + Br<void, F, AnyT, AnyT>::value; }',
    '#include <type_traits>\n'
    '#include <utility>\n'
    'template <class V, class T, class... A> struct Br : std::false_type {}; template <class T, class... '
    'A> struct Br<std::void_t<decltype(T{std::declval<A>()...})>, T, A...> : std::true_type {}; struct F { '
    'int a = 0; int b; }; struct SB { SB(SB &&) = default; SB(int); ~SB(); }; struct G { int a; SB b; }; '
    'static_assert(!Br<void, F, int, int, int>::value, "3"); static_assert(!Br<void, G, int, int, '
    'int>::value, "g3"); static_assert(!Br<void, G, int, SB, int>::value, "g4"); int f() { return Br<void, '
    'F, int, int>::value; }',
    'struct SB { int v; SB(SB &&) = default; SB(int x) : v(x) {} ~SB() {} }; struct G { int a; SB b[2]; '
    'int c; }; int f() { G g = {1, SB(2), 3, 4}; return g.b[0].v * 100 + g.b[1].v * 10 + g.c; }',
)
INVALID = (
    ('struct B { int a; }; struct D : B { int k; }; int g() { D d{{1}, 3, 4}; return d.k; }',
     'cpp.too-many-initializers'),
    ('struct B { int a; protected: ~B() = default; }; struct D : B { int k; }; int g() { D d{{1}, 3}; '
     'return d.k; }',
     'cpp.member-access'),
    ('struct B { int &r; }; struct D : B { int k; }; int g(int &x) { D d{}; return d.k; }',
     'cpp.reference-initializer-required'),
    ('struct P { }; P p[] = {1}; int g() { return 0; }',
     'cpp.invalid-array-initializer'),
    ('struct SB { SB(SB &&) = default; SB(int); ~SB(); }; struct G { int a; SB b; }; int f() { G g{1, 2, '
     '3}; return 0; }',
     'cpp.too-many-initializers'),
    ('struct SB { SB(SB &&) = default; SB(int); ~SB(); }; struct G { int a; SB b; }; int f() { return '
     'sizeof(G{1, 2, 3}); }',
     'cpp.too-many-initializers'),
    ('struct SB { SB(SB &&) = default; SB(int); ~SB(); }; struct G { int a; SB b; }; int f() { G g = {1, '
     'SB(2), 3}; return 0; }',
     'cpp.too-many-initializers'),
    ('struct SB { SB(SB &&) = default; SB(int); ~SB(); }; struct G { int a; SB b; }; struct H { G g; int '
     'k; }; int f() { H g = {1, SB(2), 3, 4}; return 0; }',
     'cpp.too-many-initializers'),
    ('struct SB { SB(SB &&) = default; SB(int); ~SB(); }; struct G { int a; SB b[2]; }; int f() { G g = '
     '{1, SB(2), 3, 4}; return 0; }',
     'cpp.too-many-initializers'),
)
GAPS = (
    ('struct B { }; struct D : B { int k; }; int g() { D d = {5}; return d.k; }',
     'cpp.unsupported.aggregate-brace-elision'),
    ('struct B { int a; }; struct D : private B { int k; }; int g() { D d{{1}, 3}; return d.k; }',
     'cpp.unsupported.class-constructors'),
    ('struct B { }; struct M { B b; int k; }; int g() { M e{5}; return e.k; }',
     'cpp.unsupported.aggregate-brace-elision'),
    ('struct B { }; struct S { S(int); int s; ~S(); }; struct M { B b; int k; S s; }; int g() { M e{5, 6, '
     '7}; return e.k; }',
     'cpp.unsupported.aggregate-brace-elision'),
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


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code


@pytest.mark.parametrize('source,code', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, code, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code
