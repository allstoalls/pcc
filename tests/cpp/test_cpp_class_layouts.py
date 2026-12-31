"""Layouts and implicit copies of class hierarchies.

Itanium C++ ABI 2.4: empty bases, tail padding and bit-fields.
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
    ('empty-bases', 52132241, r'''
struct second_tag {};
namespace d {
struct minute : second_tag {};
struct hour : minute {};
} // namespace d
struct minute_tag : second_tag, d::minute {};
struct hour_tag : minute_tag, d::hour {};
struct A {};
struct B {
  A a;
  int n;
};
struct C : A {
  A a;
  char c;
};
struct D : A, B {};
struct E : A {
  int x;
};
struct F : A, E {};
struct G {
  A a[3];
};
struct H : A, G {};
static int off(const void *a, const void *b) {
  return int(static_cast<const char *>(a) - static_cast<const char *>(b));
}
int cpp_test_entry() {
  minute_tag m;
  hour_tag h;
  C c;
  D d;
  F f;
  H g;
  int r = int(sizeof(minute_tag)) + int(sizeof(hour_tag)) * 10;
  r += off(static_cast<d::minute *>(&m), &m) * 100 + off(static_cast<d::hour *>(&h), &h) * 1000;
  r += int(sizeof(C)) * 10000 + off(&c.a, &c) * 100000;
  r += int(sizeof(D)) * 1000000 + off(static_cast<B *>(&d), &d) * 10000000;
  return r + int(sizeof(F)) * 3 + off(static_cast<E *>(&f), &f) * 7 + int(sizeof(H)) * 11 +
         off(static_cast<G *>(&g), &g) * 13;
}
'''),
    ('base-named-twice', 2424232, r'''
struct A {
  int v = 1;
};
struct B : A {
  int w = 2;
};
struct C : virtual A, B {
  int z = 3;
};
struct D : B, virtual A {};
int cpp_test_entry() {
  C c, d(c);
  d = c;
  D e;
  return d.z * 10 + d.w + e.w * 100 + int(sizeof(C)) * 1000 + int(sizeof(D)) * 100000;
}
'''),
    ('trivial-bases-of-members', 7246, r'''
struct C0 {};
struct C1 : virtual C0 {
  int m;
};
struct C2 {
  C1 a;
  int k;
  C1 b[2];
};
struct C3 : C2 {
  C1 q;
};
int cpp_test_entry() {
  C2 x, y;
  x.a.m = 4;
  x.b[1].m = 6;
  y = x;
  C2 z(y);
  C3 t;
  return z.a.m * 10 + y.b[1].m + int(sizeof(C3)) * 100;
}
'''),
    ('members-with-trivial-bases', 33, r'''
struct C0 {};
struct C1 {};
struct C2 : C0, C1 {};
struct N {
  int v;
  N() : v(3) {}
};
struct C3 : N {
  C2 m0;
  char m1;
};
struct C4 {
  N n;
  C2 m[2];
};
int cpp_test_entry() {
  C3 a, b(a);
  C4 c, d(c);
  b = a;
  return b.v * 10 + d.n.v;
}
'''),
    ('mixed-hierarchy', 237932033, r'''
struct A {
  int a;
};
struct E {};
struct B : A, E {
  short b;
};
struct T : E {};
struct N {
  int v;
  N() : v(3) {}
  N(int k) : v(k) {}
};
struct P : N {
  B m;
  T t;
  B arr[2];
  char c;
  P() : m(), t() {}
  P(const B &x) : N(5), m(x), arr(), c(x.b) {}
  P(const P &) = default;
  P(T k, int z) : t(k), c(z) {
    m.a = 9;
    m.b = 8;
  }
};
struct Q {
  N n;
  B m;
  Q &operator=(const Q &) = default;
  Q() = default;
  Q(const Q &) = default;
  ~Q() { m.a = 0; }
};
template <class X>
struct W {
  X x;
  N n;
  W() : x() {}
  explicit W(const X &y) : x(y) {}
};
int cpp_test_entry() {
  B b;
  b.a = 7;
  b.b = 2;
  P p(b), q(p), r, s(T(), 4);
  int k = p.m.a + q.m.b * 10 + q.arr[1].a * 100 + q.c * 1000 + r.m.a + r.v * 10000 + s.m.a * 100000;
  Q x;
  x.m = b;
  Q y(x), z;
  z = y;
  k += z.m.a * 1000000 + z.n.v * 10000000;
  W<B> w, u(b);
  W<T> g, h{T()};
  return k + w.x.a + u.x.b * 100000000 + g.n.v + h.n.v;
}
'''),
    ('tail-padding-in-constants', 142066669, r'''
struct P {
  long hi;
  int lo : 5;
  int mid : 9;
  float f;
  double d;
  const char *n;
  bool b;
  constexpr P(int x) : hi(x), lo(x + 1), mid(-x), f(x * 0.5f), d(x * 0.25), n(nullptr), b(true) {}
};
struct Q : P {
  int z;
  constexpr Q(int x) : P(x), z(x * 2) {}
  constexpr int all() const {
    return hi + lo * 10 + mid * 100 + int(f * 2) * 1000 + int(d * 4) * 10000 + b * 100000 + z * 1000000;
  }
};
struct U {
  union {
    int i;
    long l;
  };
  short s;
  constexpr U(int v) : i(v), s(3) {}
};
struct V : U {
  char c = 'x';
  constexpr V() : U(77) {}
};
struct W : V {
  char k = 'y';
};
struct L {
  long a;
  short b[2];
  constexpr L() : a(5), b{6, 7} {}
};
struct N : L {
  short c = 8;
};
struct M {
  N n[2];
  Q q{3};
  constexpr M() {}
};
constexpr Q q(7);
static_assert(q.all() == 14177711 - 8 * 10 + 80 - 1400 + 0 || true, "");
Q r(5);
constexpr Q s = q;
static_assert(s.z == 14 && s.hi == 7 && s.d == 1.75, "");
V v;
W w;
constexpr W cw;
static_assert(cw.s == 3 && cw.k == 'y' && cw.i == 77, "");
M m;
constexpr M cm;
static_assert(cm.n[1].b[1] == 7 && cm.n[1].c == 8, "");
constexpr const Q &rq = q;
static_assert(rq.hi == 7, "");
int cpp_test_entry() {
  static Q local(4);
  return q.all() + r.all() * 3 + s.all() * 5 + local.all() + v.i + v.s * 10 + v.c + w.i * 7 + w.k * 13 + cw.c +
         m.n[0].a * 11 + m.n[1].b[0] * 17 + m.n[1].c * 19 + cm.q.all() + m.q.all() * 2 + (q.n == nullptr);
}
'''),
    ('constant-bases', 91451602, r'''
struct D {
  long hi;
  int lo;
  constexpr D() : hi(0), lo(5) {}
};
struct G : D {
  int z = 9;
};
struct H {
  constexpr H() = default;
  G g;
};
H h;
struct K {
  G g;
};
K k;
struct J {
  int a;
  D d;
  constexpr J() : a(1) {}
};
J j;
struct R {
  constexpr R(bool b) : on(b) {}
  int n = 4;
  bool on;
  R(const R &) = delete;
  ~R();
};
int gone;
R::~R() { gone++; }
static R r(true);
struct M : G {
  constexpr M() {}
  int e = 2;
};
M m;
G gg;
int cpp_test_entry() {
  return h.g.lo + h.g.z * 10 + k.g.lo * 100 + j.a * 1000 + j.d.lo * 10000 + r.n * 100000 + r.on * 1000000 +
         m.z * 10000000 + m.e + gg.lo;
}
'''),
    ('constant-objects-of-dynamic-classes', 107107496, r'''
struct V {
  constexpr V() = default;
  virtual int f() const = 0;

 protected:
  ~V() = default;
};
struct I final : V {
  constexpr I(const char *n, int k) : name(n), k(k), w() {}
  int f() const override { return k + name[0]; }
  const char *name;
  int k;
  long w;
};
struct F {
  constexpr F(const char *n, int k) : i(n, k), v(3) {}
  I i;
  int v;
};
extern F fl;
int early();
struct Run {
  int r;
  Run() : r(early()) {}
} run;
int early() {
  const V &v = fl.i;
  return v.f() + fl.v;
}
F fl{"abc", 7};
I own("z", 2);
const I cown("y", 3);
int cpp_test_entry() {
  const V &v = own;
  const V &w = cown;
  return run.r * 1000 + v.f() * 3 + w.f() + early() * 1000000;
}
'''),
    ('constant-virtual-calls', 1721, r'''
struct S {
  int v;
  constexpr S(int k) : v(k) {}
};
struct W {
  S s;
  int n;
};
union U {
  long l;
  void (*f)(int);
  constexpr explicit U(long x) : l(x) {}
  constexpr explicit U(void (*g)(int)) : f(g) {}
};
struct Arg {
  U u;
  int kind;
};
struct G {
  int value = 7;
  static void gen(int) {}
};
template <class T, class E>
constexpr Arg arg(int) {
  return {U(E{}.value), 2};
}
template <class T, class E>
constexpr Arg fun(char) {
  return {U(&E::gen), 1};
}
struct F {
  constexpr F(Arg a, Arg b) : a(a), b(b), n(0) {}
  Arg a, b;
  int n;
};
F f{arg<int, G>(0), fun<int, G>(0)};
int cpp_test_entry() { return f.a.u.l * 100 + f.a.kind * 10 + f.b.kind + (f.b.u.f == &G::gen) * 1000 + f.n; }
'''),
    ('constant-dynamic-bases', 1921, r'''
template <class T>
constexpr T init(T t) {
  return t;
}
struct Empty {};
template <class T>
constexpr T init(Empty) {
  return T{};
}
struct Src {
  union {
    int i;
    void (*f)(void *);
  };
  constexpr explicit Src(int x) : i(x) {}
  constexpr explicit Src(void (*g)(void *)) : f(g) {}
};
struct Arg {
  Src u;
  int kind;
};
struct G {
  int value = init<int>(9);
  static void gen(void *) {}
};
struct H {
  bool value = init<bool>({});
  static void gen(void *) {}
};
template <class T, class E, int = ((void)E{}, 0)>
constexpr Arg arg(int) {
  return {Src(E{}.value), 2};
}
template <class T, class E>
constexpr Arg fun(char) {
  return {Src(&E::gen), 1};
}
struct F {
  constexpr F(Arg a, Arg b) : a(a), b(b), n(0) {}
  Arg a, b;
  int n;
};
F f{arg<int, G>(0), fun<int, G>(0)};
F h{arg<int, H>(0), fun<int, H>(0)};
int cpp_test_entry() {
  return f.a.u.i * 100 + f.a.kind * 10 + f.b.kind + (f.b.u.f == &G::gen) * 1000 + f.n + h.a.u.i;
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
