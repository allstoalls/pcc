"""Class templates that each specialization forms from the tokens of the definition.

N4659 [temp.inst], [temp.dep]/3, [temp.param]/6: members of a base that does not
depend on the parameters, member enumerations and classes, initializers of data
members, specializations as values, and a definition that renames the parameters
of an earlier declaration. [basic.link]: functions of other classes whose
signature names a class of an unnamed namespace.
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
    ('members-of-every-kind', 1249367958, r'''
''' + RECORDER + r'''
// Nondependent bases: their members hide the names outside. A name in a dependent base is found through `this` only.
int x = 3; struct B { int x; B(int v) { x = v; } }; template <class T> struct V { T x; V() : x(40) {} };
template <int N> struct D : B { D() : B(N) {} int f() { return x; } int g() { return this->x + ::x; } }; template <class T> struct E : V<T> { int f() { return x; } T g() { return this->x; } };
template <int N> struct P { enum Kind { K = N, L }; enum class Mode { off, on = N }; enum { M = N + 1 }; int held; Kind k; Mode m; Kind next(Kind v) { return v == K ? L : K; } };
template <class T> struct Give { V<T *> get() { V<T *> v; v.x = &at; return v; } T at; }; template <> struct V<int *> { int *x; };
enum class Color { red, green }; Color paint() { return Color::green; } template <class T> struct Both { bool same(Color a, Color b) { return a == b; } int f() { return paint() == Color::green ? 42 : 0; } };
typedef int A2[2]; template <class T> struct Arr { A2 kept; A2 *f() { return &kept; } using R = int &; int g(R v) { return v += 1; } }; namespace { struct Hidden { int n; }; } template <class T> struct Hide { Hidden h; Hidden *f() { return &h; } };
template <int N> struct Outer { struct S { int n; int f() { return n + N; } }; struct T : B { T() : B(N * 2) {} }; struct U { int w = N; int z = 1; }; S s; }; template <int N> struct Fix { static constexpr int v = N + 1; static constexpr float w = N; };
template <class T> struct Def { T value = 42; int other = sizeof(T); Def() = default; }; struct Base { Base() {} virtual ~Base() { printf("~Base\n"); } virtual int id() { return 0; } }; template <int N> struct Poly : Base { Poly() {} int id() override { return N; } };
template <class T> struct Later; Later<int> *keep; template <class U> struct Later { U value; U twice() { return value * 2; } }; template <class T, class U> struct Swap; template <class U, class T> struct Swap { U first; T second; };
template <class T> struct Pod { T a; int b; }; template <class T> Pod<T> make(T v) { Pod<T> p = {v, 2}; return p; } static int sum(Pod<int> p) { return p.a + p.b; } template <class T> struct Nest { Pod<T> p; T t[2]; };
int cpp_test_entry() {
  D<5> d; printf("%d %d\n", d.f(), d.g()); E<int> e; printf("%d %d\n", e.f(), e.g()); P<7> p; p.k = p.next(P<7>::K); p.m = P<7>::Mode::on; p.held = P<7>::M; printf("%d %d %d\n", p.k, (int)p.m, p.held);
  Give<int> g; g.at = 9; printf("%d\n", *g.get().x); Both<int> b; printf("%d%d %d\n", b.same(Color::red, Color::red), b.same(Color::red, Color::green), b.f()); Arr<char> a = {{1, 2}}; (*a.f())[1] = 8; printf("%d %d\n", a.kept[1], a.g(a.kept[0])); Hide<int> h; h.h.n = 4; printf("%d\n", h.f()->n);
  Outer<3> o; o.s.n = 2; Outer<4>::T t; Outer<6>::U u; printf("%d %d %d %d\n", o.s.f(), t.x, u.w, u.z); printf("%d %g\n", Fix<3>::v, Fix<3>::w); Def<long> f; printf("%ld %d\n", f.value, f.other); { Poly<6> q; Base &r = q; printf("%d\n", r.id()); }
  Later<int> l{21}; keep = &l; printf("%d\n", keep->twice()); Swap<int, char> s = {500, 'c'}; printf("%d %c\n", s.first, s.second); printf("%d %d %d\n", sum(make(4)), sum(Pod<int>{5, 6}), sum({7})); Nest<int> n = {{1, 2}, {3, 4}}, n2 = n; Pod<int> q = n2.p; printf("%d %d %d\n", q.b, n2.t[1], Pod<char>{'a', 1}.a);
  return recorded();
}
'''),
    ('signatures-with-unit-local-types', 2125467443, r'''
#include <vector>
''' + RECORDER + r'''
namespace { struct H { int n; }; enum class M { a, b }; struct Q { int n; Q(int v) : n(v) {} Q(const Q &o) : n(o.n + 1) {} ~Q() {} }; }
struct K { H h; H *f() { return &h; } static int s(H *p) { return p->n; } H v() const { return h; } virtual int w(H *p) { return p->n + 1; } K(H *p) : h(*p) {} K() : h() {} };
int g(H *h) { return h->n; } H made(int n) { H h; h.n = n; return h; } Q grown(Q q) { return Q(q.n + 10); } template <class T> int t(T *p) { return p->n; } template <class T> struct Z { T v; T *f() { return &v; } int g(const T &o) { return o.n + v.n; } };
struct L : K { int w(H *p) override { return p->n + 5; } };
int cpp_test_entry() { H h = made(3); K k(&h); k.f()->n = 8; L l; K &r = l; printf("%d %d %d %d %d %d\n", g(&h), k.h.n, K::s(k.f()), k.v().n, k.w(&h), r.w(&h)); printf("%d %d\n", grown(Q(1)).n, t(&h)); Z<H> z = {{4}}; printf("%d %d\n", z.f()->n, z.g(h));
  return recorded();
}
'''),
    ('unnamed-classes', 1734196668, r'''
''' + RECORDER + r'''
template <class T> int size(T &) { return sizeof(T); }
template <class T> struct Entry {
  struct { T low; int high; } range;
  union { T value; char first; };
  union { union { T inner; }; int number; } nested;
  struct { struct { T deep; } a; } outer[2];
  enum { bytes = sizeof(T), more };
  auto &all() { return range; }
  int sizes() { return size(range) * 100 + size(nested) * 10 + size(outer[0].a); }
};
int cpp_test_entry() {
  Entry<int> a;
  Entry<long> b;
  a.range.low = 3;
  a.all().high = 4;
  a.value = 0x01020304;
  a.nested.inner = 5;
  a.outer[1].a.deep = 6;
  printf("%d %d %d %d %d\n", a.range.low, a.range.high, a.first, a.nested.number, a.outer[1].a.deep);
  printf("%d %d %d %d %d\n", size(a.all()), size(b.all()), a.sizes(), b.sizes(), Entry<char>::more);
  return recorded();
}
'''),
    ('elaborated-arguments', 38722602, r'''
''' + RECORDER + r'''
struct Known { int v; };
class Other { public: long v; };
enum Color { red = 7 };
template <class T> struct Box { T *p = nullptr; T v; static constexpr int size = sizeof(T); };
template <class T> struct Tag { int v; };
template <class T> int size() { return T::size; }
using First = Tag<struct first_tag>;
using Second = Tag<class second_tag>;
static int which(First) { return 1; }
static int which(Second) { return 2; }
struct first_tag { int late; };
int cpp_test_entry() {
  Box<struct Known> a{nullptr, {4}};
  Box<class Other> b{nullptr, Other()};
  Box<enum Color> c{nullptr, red};
  b.v.v = 5;
  printf("%d %ld %d\n", a.v.v, b.v.v, c.v);
  printf("%d %d %d\n", which(First{1}), which(Second{1}), size<Box<const struct Known *>>());
  printf("%d\n", Box<first_tag>{nullptr, {9}}.v.late);
  return recorded();
}
'''),
    ('names-through-the-enclosing-class', 2008401, r'''
template <class T> int size(T &) { return sizeof(T); }
template <class T> struct A { struct B { struct C { T t; }; C c; C *p; enum class E : unsigned char { x }; E e; }; B b; };
template <class T> struct Entry { struct { struct { T deep; } a; struct { T one, two; } b; } outer; struct { struct { T x[3]; } a; } next; };
struct P { struct { struct { int deep; } a; struct { int x[2]; } b; } outer; struct { struct { int y[3]; } a; } next; };
template <class T, class U> int two(T *, U *, typename A<int>::B *, typename A<int>::B::C *) { return sizeof(T) * 10 + sizeof(U); }
static int nested() { A<int> i; A<long> l; return size(i.b.c) * 100 + size(l.b.c) * 10 + size(l.b.e) + size(i.b.p); }
static int unnamed() {
  Entry<int> a; Entry<long> b; P p; int in_class = size(p.outer.a) * 100 + size(p.outer.b) * 10 + size(p.next.a);
  return in_class + size(a.outer.a) * 10000 + size(b.outer.a) * 1000 + size(a.outer.b) * 100 + size(b.outer.b) * 10 + size(a.next.a) + size(b.next.a);
}
static int substituted() { A<int>::B b; A<int>::B::C c; A<char>::B::C d; return two(&c, &d, &b, &c) * 100 + two(&b, &c, &b, &c); }
int cpp_test_entry() { return (nested() * 31 + unnamed()) * 31 + substituted(); }
'''),
)
INVALID = (
    'template<class T> struct V { T x; }; template<class T> struct E : V<T> { int f() { return x; } }; int main() { E<int> e; return e.f(); }',
    'template<int N> struct P { enum class Mode { on }; }; int main() { return (int)P<1>::Mode::off; }',
    'template<int N> struct S { static constexpr int v = 1 / N; }; int main() { return S<0>::v; }',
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
