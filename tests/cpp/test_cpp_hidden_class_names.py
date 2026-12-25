"""A class or an enumeration with the name of an object or a function, N4659 [basic.scope.hiding]/2,
[basic.lookup.elab], [class.name]/2.

The other name hides the type of the same scope. `struct S`, `enum E` and `S::` still find it.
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
    ('first-look', 588650915, r'''
''' + RECORDER + r'''
struct status { int code; const char *text; };
int status(int code, struct status *out) {
  out->code = code;
  out->text = code ? "failed" : "fine";
  return code;
}
enum color { red, green = 4 };
enum color color(int n) { return n % 2 ? red : green; }
struct Shape {
  struct size { int w, h; } extent{2, 3};
  int size() const { return extent.w * extent.h; }
};
int cpp_test_entry() {
  struct status now;
  printf("%d ", status(3, &now));
  printf("%d %s %d\n", now.code, now.text, int(sizeof(struct status)));
  enum color c = color(2);
  printf("%d %d\n", int(c), int(color(3)));
  struct Shape Shape;
  struct Shape::size s = Shape.extent;
  printf("%d %d\n", Shape.size(), s.h);
  return recorded();
}
'''),
    ('tag-and-function', 977, r'''
struct stat { int size; int mode; }; int stat(const char *p, struct stat *s) { s->size = p[0]; s->mode = 7;
  return 0; } int cpp_test_entry() { struct stat s; int r = stat("a", &s); return r + s.size * 10 + s.mode; }
'''),
    ('function-first', 45, r'''
int act(int v) { return v + 1; } struct act { int k; act() : k(5) {} }; int cpp_test_entry() { struct act a;
  return act(3) * 10 + a.k; }
'''),
    ('object-and-tag', 429, r'''
struct S { int v; }; int S = 4; enum E { e1 = 3 }; int E = 6; int cpp_test_entry() { struct S s{2}; enum E e = e1;
  return S * 100 + s.v * 10 + E + e; }
'''),
    ('extern-c', -58, r'''
extern "C" { struct sigthing { void (*h)(int); int flags; };
  int sigthing(int, const struct sigthing *, struct sigthing *) noexcept; }
  extern "C" int sigthing(int n, const struct sigthing *a, struct sigthing *b) noexcept { if (b) b->flags = n;
  return a ? a->flags : -1; } namespace n { int go() { struct sigthing a{}, b; a.flags = 4;
  int r = ::sigthing(2, &a, &b); return r * 10 + b.flags + sigthing(0, nullptr, nullptr) * 100; } }
  int cpp_test_entry() { return n::go(); }
'''),
    ('member-and-block', 932, r'''
struct R { struct tag { int v; }; int tag; int sum(struct tag t) { return tag + t.v; } }; int cpp_test_entry() {
  R r; r.tag = 5; struct R::tag t{4}; struct loc { int q; }; int loc = 3; struct loc l{2};
  return r.sum(t) * 100 + loc * 10 + l.q; }
'''),
    ('using-declaration', 73, r'''
struct tm2 { int y; }; int tm2(int v) { return v; } namespace lib { using ::tm2; int f() { struct tm2 t{4};
  return tm2(3) + t.y; } } int cpp_test_entry() { struct lib::tm2 t{1}; return lib::f() * 10 + lib::tm2(2) + t.y; }
'''),
    ('member-function-and-enumerator', 442, r'''
struct R { struct size { int n; }; int size() const { return 4; } enum kind { kind, other }; enum kind k = other;
  int go() { struct size s{3}; return size() * 10 + s.n + k; } }; enum E { E, F }; int cpp_test_entry() { R r;
  enum E e = F; enum R::kind q = R::kind; return r.go() * 10 + e + (E == 0) + q; }
'''),
    ('qualifier', 154, r'''
struct outer { static int v; struct in { int k; }; }; int outer::v = 5; int outer(int x) { return x; }
  int cpp_test_entry() { struct outer::in i{4}; return outer::v * 10 + i.k + outer(100); }
'''),
    ('directive', 43, r'''
namespace a { struct s { int v; }; int s(int k) { return k; } } using namespace a; int cpp_test_entry() {
  struct s t{3}; return s(4) * 10 + t.v; }
'''),
    ('hidden-members', 8121, r'''
struct S { int v; static int made; S(int); ~S(); S(const S &); S &operator=(const S &); int get() const; struct In;
  enum E { e = 4 }; }; int S; int S::made; S::S(int k) : v(k) { ++made; } S::S(const struct S &o) : v(o.v + 1) {
  ++made; } S::~S() { --made; } struct S &S::operator=(const struct S &o) { v = o.v * 2; return *this; }
  int S::get() const { return v; } struct S::In { int q = 7; }; int cpp_test_entry() { struct S a(3), b(a); a = b;
  struct S::In i; int k = a.v + 100; return a.get() * 1000 + k + S::made + i.q + S::e + S; }
'''),
    ('sizeof-tag', 244136, r'''
struct S { int a, b; }; enum E { x }; int cpp_test_entry() { S s{1, 2}; void *p = &s; struct S *q = (struct S *)p;
  const struct S &r = *static_cast<const struct S *>(p); struct S arr[2] = {{1, 2}, {3, 4}};
  return sizeof(struct S) + q->b * 10 + r.a * 100 + sizeof(enum E) * 1000 + sizeof(struct S[3]) * 10000 + alignof(struct S) + arr[1].b; }
'''),
    ('new-tag', 48, r'''
struct S { int a; S(int a = 3) : a(a) {} }; int cpp_test_entry() { S *p = new struct S(4); S *q = new struct S;
  int r = p->a * 10 + q->a; delete p; delete q; return r + S(5).a; }
'''),
    ('template-argument-tag', 52, r'''
template<class T> struct B { T t; }; struct S { int a; }; template<class T> int size() { return sizeof(T); }
  int cpp_test_entry() { B<struct S> b{{4}}; return b.t.a * 10 + size<struct S>() + size<const struct S *>(); }
'''),
    ('cast-forms', 1172, r'''
struct S { int a; }; enum E { x, y }; int S = 1; int f(const struct S *p) { return p->a; } int cpp_test_entry() {
  struct S s{6}; char *c = reinterpret_cast<char *>(&s); int r = f((const struct S *)c) + ((struct S *)c)->a * 10;
  enum E e = (enum E)1; enum E g = static_cast<enum E>(S); return r + e * 100 + g * 1000 + (S)*2 + int(sizeof(S)); }
'''),
    ('catch-and-parameter', 1724, r'''
struct X { int v; }; int X(int a) { return a; } int g(int (*h)(struct X), struct X x) { return h(x); }
  int cpp_test_entry() { int r = 0; try { struct X t{4}; throw t; } catch (const struct X &x) { r = x.v; }
  for (struct X q{2}; q.v; q.v--) r += 10; return r + g([](struct X x) { return x.v * 100; }, {7}) + X(1000); }
'''),
    ('block-redeclaration', 73, r'''
#include <new>
struct S { int a; S(int a = 3) : a(a) {} }; int cpp_test_entry() { alignas(struct S) char m[sizeof(struct S)];
  struct S *q = new (m) struct S; int r = q->a; if (r) { struct S; struct S *p = nullptr; struct S { char c[7]; };
  r += sizeof(*p) * 10; } return r; }
'''),
)
INVALID = (
    'struct S{};int S;S s;',
    'int S;struct S{};S s;',
    'typedef int T;int T;',
    'int T;typedef int T;',
    'struct S{};typedef int S;',
    'struct S{};using S=int;',
    'struct S{};namespace S{}',
    'namespace S{}struct S{};',
    'template<class T>struct S{};int S;',
    'int S;template<class T>struct S{};',
    'struct S{};struct S{};',
    'int S;struct S{};struct S{};',
    'struct S{};int S;struct S{};',
    'int S;union S;struct S;',
    'struct S{};enum S{a};',
    'enum S{a};int S;S s;',
    'enum S{a};int S;enum S{b};',
    'struct A{struct B{};int B;};A::B b;',
    'void f(){struct S{int v;};int S=1;S s{S};}',
    'struct S{int v;};void f(int S){S s{1};}',
    'namespace n{struct S{};int S;}n::S s;',
    'struct S{};int S();int S();int S;',
    'struct S{};int S;int S();',
    'class S{};int S;friend class S;',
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
