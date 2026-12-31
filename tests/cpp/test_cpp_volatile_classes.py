"""Pointers and references to volatile classes.

N4659 [expr.ref]/4, [dcl.type.cv].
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
    ('member-access', 179676718, r'''
template <class, class>
struct Same {
  static const bool value = false;
};
template <class T>
struct Same<T, T> {
  static const bool value = true;
};
struct Point {
  int x;
  long y;
  int arr[3];
  Point *next;
  mutable int seen;
  int bits : 5;
};
struct Base {
  int b;
  Base(int v) : b(v) {}
};
struct VBase {
  int v;
  virtual ~VBase() {}
  VBase(int a) : v(a) {}
};
struct Derived : Base, VBase {
  int d;
  Derived(int v) : Base(v), VBase(v + 1), d(v + 2) {}
};
struct Virt : virtual Base {
  int w;
  Virt(int v) : Base(v), w(v * 2) {}
};
struct Mutex {
  int state;
  Mutex() : state(1) {}
  explicit Mutex(const volatile Mutex *) : state(42) {}
};
int read(const volatile Point *p) { return p->x + (int)p->y + p->arr[1] + p->seen + p->bits; }
void write(volatile Point &p, int v) {
  p.x = v;
  p.y += 3;
  p.arr[2] = v;
  ++p.x;
  p.bits = 6;
  p.next->x = 11;
}
int spin(volatile Point *p) {
  int n = 0;
  while (p->x > 0) {
    p->x = p->x - 1;
    ++n;
  }
  return n;
}
int up(volatile Derived *d) {
  volatile Base *b = d;
  volatile VBase &v = *d;
  const volatile VBase *cv = d;
  return b->b * 100 + v.v * 10 + d->d + d->b + cv->v;
}
int virt(volatile Virt *d) {
  volatile Base *b = d;
  return b->b * 10 + d->w + d->b;
}
int member(volatile Point *p, int Point::*m) {
  p->*m = 9;
  return p->*m;
}
template <class T>
struct Is {
  static const int value = 0;
};
template <class T>
struct Is<volatile T> {
  static const int value = 1;
};
template <class T>
struct Is<const volatile T> {
  static const int value = 2;
};
template <class T>
int kind(T *) {
  return Is<T>::value;
}
int choose(Point *) { return 1; }
int choose(const Point *) { return 2; }
int choose(volatile Point *) { return 3; }
int choose(const volatile Point *) { return 4; }
int choose(...) { return 5; }
int any(const volatile void *p) { return p != nullptr; }
static_assert(Same<decltype((static_cast<volatile Point *>(nullptr)->x)), volatile int &>::value, "");
static_assert(Same<decltype((static_cast<const volatile Point *>(nullptr)->x)), const volatile int &>::value, "");
static_assert(Same<decltype((static_cast<const volatile Point *>(nullptr)->seen)), volatile int &>::value, "");
static_assert(Same<decltype((static_cast<volatile Point *>(nullptr)->arr)), volatile int (&)[3]>::value, "");
static_assert(Same<decltype(static_cast<volatile Point *>(nullptr)->x), int>::value, "");
int cpp_test_entry() {
  Point other = {0, 0, {0, 0, 0}, nullptr, 0, 0};
  Point p = {1, 2, {3, 4, 5}, &other, 6, 7};
  long total = read(&p);
  write(p, 20);
  total = total * 7 + p.x + p.y + p.arr[2] + p.bits + other.x;
  total = total * 7 + spin(&p) + p.x;
  Derived d(5);
  total = total * 7 + up(&d);
  Virt v(3);
  total = total * 7 + virt(&v);
  total = total * 7 + member(&p, &Point::x);
  Mutex a;
  Mutex b(&a);
  const volatile Mutex *c = &b;
  total = total * 7 + a.state + b.state + c->state;
  volatile Point *vp = &p;
  const volatile Point *cvp = vp;
  const Point *cp = &p;
  total = total * 7 + kind(&p) + kind(vp) * 10 + kind(cvp) * 100 + choose(&p) * 1000 + choose(cp) * 2000 +
          choose(vp) * 3000 + choose(cvp) * 4000;
  total = total * 7 + any(vp) + any(cvp) + (vp == cvp) + (cp == cvp) + sizeof(*vp) + (const_cast<Point *>(vp) == &p);
  return (int)(total % 2147483647);
}
'''),
)
VALID = (
    'struct A { A &operator=(int v) { x = v; return *this; } int x; }; struct B : A { using A::operator=; '
    'int y; }; void f() { B b; b = 5; B c; c = b; }',
    'struct A { A &operator=(int v) { x = v; return *this; } int x; }; struct B : A { using A::operator=; '
    'int y; }; void f() { B b; A a; b = a; }',
    'struct A { int x; }; struct B : A { using A::operator=; int y; }; void f() { B b; A a; b = a; }',
    'struct A { int x; }; struct B : A { using A::operator=; int y; }; void f() { B b; b = A(); }',
    'struct A { template <class T> A &operator=(T v) { x = v; return *this; } int x; }; struct B : A { '
    'using A::operator=; int y; }; void f() { B b; b = 5; B c; c = b; }',
    'template <class T> struct A { A &operator=(T v) { x = v; return *this; } T x; }; template <class T> '
    'struct B : A<T> { using Base = A<T>; using Base::operator=; int y; }; void f() { B<int> b; b = 5; '
    'B<int> c; c = b; }',
    'template <class T> struct A { template <class U> A &operator=(U v) { x = v; return *this; } T x; }; '
    'template <class T> struct B : A<T> { using Base = A<T>; using Base::Base; using Base::operator=; int '
    'y; }; void f() { B<int> b; b = 5; B<int> c; c = b; }',
    'struct A { A &operator=(int v) { x = v; return *this; } int x; }; struct B : A { using A::operator=; '
    'B &operator=(int v) { x = v + 1; return *this; } int y; }; void f() { B b; b = 5; }',
    'struct A { protected: A &operator=(int v) { x = v; return *this; } int x; }; struct B : A { using '
    'A::operator=; int y; }; void f() { B b; b = 5; }',
    'struct A { A &operator=(const A &o) { x = o.x + 1; return *this; } int x; }; struct B : A { using '
    'A::operator=; int y; }; void f() { B b, c; A a; b = a; b = c; }',
    'struct M { M(const volatile M *p) {} M() {} int x; }; void f() { M m; M n(&m); }',
    'struct M { int x; }; int f(const volatile M *p) { return p->x; } int g() { M m = {3}; return f(&m); }',
    'struct M { int x; }; int f(volatile M *p) { p->x = 4; return p->x; } int g() { M m = {3}; return f(&m); }',
    'struct M { int x; }; void f(volatile M *p) { M *q = const_cast<M *>(p); volatile void *v = p; const '
    'volatile void *w = p; }',
    'struct M { int x; }; int f(volatile M &p) { return p.x; } int g() { M m = {3}; return f(m); }',
    'struct M { int x; int a[3]; M *n; }; int f(volatile M &p) { return p.a[1] + p.n->x; }',
    'struct B { int x; }; struct D : B { int y; }; volatile B *f(volatile D *p) { return p; } int '
    'g(volatile D *p) { return p->x; }',
)
INVALID = (
    ('struct A { A &operator=(int v) { x = v; return *this; } int x; }; struct B : A { private: using '
     'A::operator=; }; void f() { B b; b = 5; }',
     'cpp.member-access'),
    ('struct A { A &operator=(A &&) = delete; A() {} int x; }; struct B : A { using A::operator=; int y; '
     '}; void f() { B b, c; b = c; }',
     'cpp.use-of-deleted-function'),
    ('struct M { int x; }; int f(volatile M *p) { return p->x; } int g() { const M m = {3}; return f(&m); }',
     'cpp.no-viable-overload'),
    ('struct M { int x; }; int f(const volatile M *p) { p->x = 4; return p->x; }',
     'cpp.const-assignment'),
    ('struct M { int x; int get() { return x; } }; int f(volatile M *p) { return p->get(); }',
     'cpp.no-viable-overload'),
    ('struct M { int x; }; M f(volatile M *p) { M m = *p; return m; }',
     'cpp.no-viable-overload'),
    ('struct M { int x; }; void f(volatile M *p, M &m) { *p = m; }',
     'cpp.no-viable-overload'),
    ('struct M { int x; }; void f(volatile M *p) { M *q = p; }',
     'cpp.invalid-conversion'),
    ('struct M { int x; }; void f(volatile M *p) { void *q = p; }',
     'cpp.invalid-conversion'),
)
GAPS = (
    ('struct A { A &operator=(int v) { x = v; return *this; } int x; }; struct B : A { int y; }; void f() '
     '{ B b; b = 5; }',
     'cpp.unsupported.class-assignment'),
    ('struct M { int x; int get() volatile { return x; } }; int f(volatile M *p) { return p->get(); }',
     'cpp.unsupported.member-qualifiers'),
    ('struct M { int x; int get() const volatile { return x; } }; int f(volatile M *p) { return p->get(); '
     '} int g(M &m) { return m.get(); }',
     'cpp.unsupported.member-qualifiers'),
    ('struct M { int x; int get() volatile { return x; } }; int f(const M *p) { return p->get(); }',
     'cpp.unsupported.member-qualifiers'),
    ('struct M { int x; int get() volatile { return 1; } int get() { return 2; } int get() const { return '
     '3; } }; int f(volatile M *p, M *q, const M *r) { return p->get() + q->get() + r->get(); }',
     'cpp.unsupported.member-qualifiers'),
    ('struct M { int x; }; volatile M m; int f() { return m.x; } void g() { m.x = 3; }',
     'cpp.unsupported.volatile'),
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
