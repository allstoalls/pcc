"""Reference members with default initializers, references to functions and static references.

N4659 [class.mem], [class.base.init]/9, [dcl.init.ref], [class.static.data].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are only linked, not run: their library functions trap.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'strcpy', 'strlen'))

PROGRAMS = (
    ('references-to-functions', 1634269, r'''
static int twice(int a) { return a * 2; }
static int thrice(int a) { return a * 3; }
static int pick(int a) { return a + 1; }
static int pick(long a) { return a + 100; }
struct Hold {
  int (&f)(int);
  int base = 1;
  int run(int a) const { return f(a) + this->f(a + 1) + (*f)(base); }
  int (*address() const)(int) { return f; }
};
struct Made {
  int (&f)(int);
  int (&g)(long) = pick;
  explicit Made(int (*h)(int)) : f(*h) {}
  Made() : f(pick) {}
};
template <class R, class... A>
struct Call {
  R (&f)(A...);
  R operator()(A... a) const { return f(a...); }
};
template <class R, class... A>
Call(R (&)(A...)) -> Call<R, A...>;
template <class F>
struct Any {
  F &f;
  auto run(int a) { return f(a); }
};
int cpp_test_entry() {
  Hold h{twice};
  Hold copy(h), other{thrice, 5};
  Made m(thrice), d;
  Call c{twice};
  Any<int(int)> any{thrice};
  int r = h.run(3) * 100 + copy.f(4) + other.run(1) + (h.address() == twice) + (copy.address() == other.address());
  r = r * 100 + m.f(7) + m.g(1) + d.f(1);
  return r * 10 + c(2) + any.run(3) + sizeof(Hold);
}
'''),
    ('static-and-default-references', 35589, r'''
static int twice(int a) { return a * 2; }
static int cell = 5;
struct Pair {
  int a, b;
  int sum() const { return a + b; }
};
static Pair pair = {3, 4};
static int row[3] = {7, 8, 9};
struct Keep {
  static int &r;
  static const Pair &p;
  static int (&f)(int);
  static int (&a)[3];
  static int read() { return f(r) + p.sum() + a[1] + *a; }
  int member() const {
    this->r += 1;
    return this->f(1) + p.a;
  }
};
struct Fallback {
  int own = 6;
  int &self = own;
  int &outer = cell;
  int (&call)(int) = twice;
  const Pair &p = pair;
  Fallback() {}
  explicit Fallback(int &other) : outer(other) {}
};
struct Listed {
  int k;
  int &r = cell;
  int (&f)(int){twice};
};
template <class T>
struct Typed {
  T v;
  T &r = v;
  static T &shared;
  Typed(T a) : v(a) {}
};
template <class T>
T &Typed<T>::shared = cell;
int early() {
  Keep k;
  return Keep::read() * 10 + k.member();
}
int &Keep::r = cell;
const Pair &Keep::p = pair;
int (&Keep::f)(int) = twice;
int (&Keep::a)[3] = row;
int cpp_test_entry() {
  int r = early() * 3 + Keep::read();
  Fallback one, two(row[2]);
  one.self = 10;
  two.outer += 1;
  one.outer += 2;
  r = r * 7 + one.own + two.outer + cell + one.call(4) + two.p.sum() + (&two.self == &two.own);
  Listed list{1}, given{2, row[0]};
  list.r += list.k;
  given.r += given.f(given.k);
  Typed<int> typed(20);
  typed.r += 1;
  Typed<int>::shared += 3;
  return r * 5 + cell + row[0] + row[2] + typed.v;
}
'''),
    ('aggregates-that-refer-to-objects', 532990659, r'''
#include <utility>
''' + RECORDER + r'''
struct P { int v; P(int x) : v(x) {} P(P &&o) : v(o.v) { o.v = -1; } ~P() { printf("~%d ", v); } };
struct Q : P { using P::P; int w = 3; };
struct T { int a; };
struct R { int n; P &&p; };
struct Mixed { const P &p; T &&t; int &&i; int m; };
struct Array { P &&p; T (&&items)[2]; };
template <class U> struct Forwarded { U &&u; int k; };
struct Gives { P &r; operator P &&() { return static_cast<P &&>(r); } };
struct Both { T &r; operator T &&() const { return static_cast<T &&>(r); } operator int &() const { return r.a; } };
struct Holds { T &&t; const int &i; Holds(Both b) : t(b), i(b) {} };
struct List { T &&t; int &i; };
P &&give(P &p) { return static_cast<P &&>(p); }
struct Insert { template <class K> int operator()(const K &k) && { slot.v += k; return slot.v; } P &first; P &&slot; };
template <class F> int apply(F &&f, int k) { return std::forward<F>(f)(k); }
int cpp_test_entry() {
  P p(1); Q q(2); T t{5}; int i = 7; T items[2] = {{1}, {2}};
  R r{1, std::move(p)}; r.p.v = 11; R s{2, give(p)}; R base = {3, std::move(q)}; base.p.v++;
  Mixed c{std::move(q), std::move(t), std::move(i), 4}; c.t.a++; c.i++;
  Array array{std::move(q), std::move(items)}; array.items[1].a = 9;
  Forwarded<P> moved{std::move(p), 8}; Forwarded<T &> kept{t, 9}; kept.u.a++;
  R *heap = new R{6, std::move(p)}; heap->p.v++;
  R several[2] = {{7, std::move(p)}, {8, std::move(q)}};
  Gives gives{p}; R given{5, gives}; P taken(std::move(given.p));
  printf("%d %d %d %d %d %d %d %d %d %d %d\n", p.v, q.v, t.a, i, items[1].a, s.p.v, moved.u.v, heap->p.v, several[1].p.v, c.p.v, taken.v);
  delete heap;
  Both both{t}; Holds holds(both); holds.t.a++; List list{both, both}; list.i++;
  printf("%d %d %d\n", t.a, holds.i, apply(Insert{p, std::move(taken)}, 4));
  return recorded();
}
'''),
)
VALID = (
    'struct C { int (&f)(int); int run() { return f(1) + this->f(2) + (*f)(3); } }; int five(int); int g() '
    '{ C c{five}; return c.run() + c.f(3) + (*c.f)(3) + sizeof(C); }',
    'struct C { int (&f)(int); C(int (&h)(int)) : f(h) {} int (*p())(int) { return f; } int (*q())(int) { '
    'return &f; } }; int five(int); int g() { C c(five); C d(c); return d.p()(1) + d.q()(2) + (c.f == five); }',
    'struct C { int (&f)(int); C(int (*h)(int)) : f(*h) {} }; int five(int); int g(int (*k)(int)) { C '
    'c(k); return c.f(1); }',
    'int o(int); int o(long); struct C { int (&f)(int); C() : f(o) {} }; int g() { C c; return c.f(1); }',
    'int o(int); int o(long); struct C { int (&f)(int); int (&h)(long) = o; }; int g() { C c{o}; return '
    'c.f(1) + c.h(2); }',
    'struct C { int (&&f)(int); }; int five(int); int g() { C c{five}; return c.f(1); }',
    'template <class R, class... A> struct C { R (&f)(A...); R operator()(A... a) const { return f(a...); '
    '} }; int five(int, char); int g() { C<int, int, char> c{five}; const C<int, int, char> &d = c; return '
    "c(1, 'a') + d(2, 'b'); }",
    'struct C { void (&f)(); mutable int k; void run() const { f(); } }; void five(); int g() { const C '
    'c{five, 1}; c.f(); c.run(); return 0; }',
    'int five(int); struct C { int (&f)(int) = five; }; int g() { C c; C d{}; return c.f(1) + d.f(2); }',
    'struct C { int (&f)(int); }; int five(int); int g(C &c) { return (&c)->f(1) + noexcept(c.f(1)) + '
    'sizeof(c.f(1)); } decltype(C::f) h = five;',
    'struct C { static int (&f)(int); static int run() { return f(1); } }; int five(int); int (&C::f)(int) '
    '= five; int g() { return C::f(1) + C::run(); }',
    'int x; struct C { int &r = x; int k = 2; }; int g() { C c; C d{}; C e(c); c.r = 4; return d.r + e.r; }',
    'int x; struct C { int &r{x}; const int &s = r; }; int g() { C c; c.r = 4; return c.s; }',
    'struct C { int k = 3; int &r = k; int *p = &r; C() {} C(int a) : k(a) {} }; int g() { C c; c.r = 4; C '
    'd(5); return c.k + d.r + *d.p; }',
    'struct C { int k = 3; int &r = this->k; }; int g() { C c; c.r = 4; return c.k; }',
    'struct C { int k = 3; int &r = this->k; }; int g() { C c{7}; c.r = 4; return c.k; }',
    'struct S { int a; }; S s; S &get(); struct C { S &r = get(); const S &t = s; int f() { return r.a + '
    't.a; } }; int g() { C c; return c.f(); }',
    'struct S { int a; S(int k) : a(k) {} ~S() {} }; S &get(const S &); struct C { S &r = get(S(3)); }; '
    'int g() { C c; return c.r.a; }',
    'template <class T> struct C { T k; T &r = k; C(T a) : k(a) {} }; int g() { C<int> c(3); c.r = 5; '
    'return c.k; }',
    'template <class T> struct C { static T v; T &r = v; }; template <class T> T C<T>::v = 4; int g() { '
    'C<int> c; C<long> d{}; return c.r + d.r; }',
    'int x; struct C { int &r = x; }; struct D { C c; int k; }; int g() { D d; D e{}; D f{{}, 1}; return '
    'd.c.r + e.c.r + f.c.r; }',
    'int x; struct C { int &r = x; }; struct D : C { int k; }; int g() { D d; D e{}; return d.r + e.r; }',
    'int x; struct C { int &r = x; }; C c; static C d; int g() { static C e; static C f{}; return c.r + '
    'd.r + e.r + f.r; }',
    'int x; struct C { int &r = x; }; constexpr C c{}; static_assert(&c.r == &x, ""); int g() { return c.r; }',
    'int a[3]; struct C { int (&r)[3] = a; int &s = a[1]; }; int g() { C c; c.r[1] = 4; return c.s; }',
    'int x; struct C { int &r = {x}; }; int g() { C c; return c.r; }',
    'int x, y; struct C { int &r = x; C(int &z) : r(z) {} C() = default; }; int g() { C c(y); C d; return '
    '&c.r == &y && &d.r == &x; }',
    'int x; struct C { int &r = x; }; int g() { C *p = new C; C *q = new C(); C *w = new C{}; return p->r '
    '+ q->r + w->r; }',
    'int x; struct C { int &r = x; }; int g() { C a[3]; C b[2] = {}; auto l = [] { C c; return c.r; }; '
    'return a[2].r + b[1].r + l(); }',
    'int five(int); struct C { static int (&f)(int); }; int (&C::f)(int) = five; int g() { return C::f(1); }',
    'int five(int); struct C { static int (&f)(int); static int run() { return f(1); } }; int (&C::f)(int) '
    '= five; int g() { return C::run(); }',
    'int five(int); struct C { static int (&f)(int); int run() { return this->f(1); } }; int (&C::f)(int) '
    '= five; int g() { C c; return c.f(1) + c.run(); }',
    'int five(int); struct C { static constexpr int (&f)(int) = five; }; int g() { return C::f(1); }',
    'int five(int); struct C { static inline int (&f)(int) = five; }; int g() { return C::f(1) + '
    '(*C::f)(2) + (C::f == five); }',
    'int five(int); int (&f)(int) = five; int g() { return f(1) + (*f)(2) + (&f == five); }',
    'int five(int); extern int (&f)(int); int g() { return f(1) + (*f)(2); } int (&f)(int) = five;',
    'int five(int); namespace n { int (&f)(int) = five; } int g() { static int (&h)(int) = n::f; return '
    'n::f(1) + h(2); }',
    'int five(int); template <class T> struct C { static T &f; }; template <class T> T &C<T>::f = five; '
    'int g() { return C<int(int)>::f(1); }',
    'int x; struct C { static int &r; }; int &C::r = x; int g() { C::r = 3; C c; return c.r + C::r; }',
    'struct S { int a; int f() const { return a; } }; S s; struct C { static S &r; static const S &c; '
    'static int k() { return r.f() + c.a; } int m() const { r.a = 1; return this->r.a + c.f(); } }; S '
    '&C::r = s; const S &C::c = s; int g() { C c; return C::k() + c.m() + c.r.a; }',
    'int x; template <class T> struct C { static T &r; static T &get() { return r; } }; template <class T> '
    'T &C<T>::r = x; int g() { C<int>::r = 4; return C<int>::get() + C<int>::r; }',
    'int x; struct C { static thread_local int &r; static int f() { return r; } }; thread_local int &C::r '
    '= x; int g() { C::r = 3; return C::f(); }',
    'int a[3]; struct C { static int (&r)[3]; static int f() { return r[1] + sizeof(r) + *r; } }; int '
    '(&C::r)[3] = a; int g() { return C::f() + C::r[2]; }',
    'struct C { static int &r; static int f() { decltype(r) q = r; return q + sizeof(decltype(C::r)); } }; '
    'int y; int &C::r = y; int g() { return C::f(); }',
    'struct C { static int &r; }; int g() { return C::r; }',
    'int &get(); struct C { static int &r; static const int &s; }; int &C::r = get(); const int '
    '&C::s(C::r); int g() { return C::r + C::s; }',
    'int x; struct C { static inline int &s = x; }; int g() { C c; return C::s + c.s; }',
    'struct C { static int k; static int &s; }; int C::k = 2; int &C::s = k; int g() { return C::s; }',
)
INVALID = (
    ('struct C { int (&f)(int); C(int (&h)(int)) : f(h) {} }; int five(int); int g() { C c(five); C '
     'd(five); d = c; return 0; }',
     'cpp.use-of-deleted-function'),
    ('struct C { int (&f)(int); C() {} }; int g() { return 0; }',
     'cpp.reference-initializer-required'),
    ('struct C { int (&f)(int); C(int (*h)(int)) : f(h) {} }; int five(int); int g() { C c(five); return '
     'c.f(1); }',
     'cpp.invalid-reference-binding'),
    ('struct C { int (&f)(int); }; int five(long); int g() { C c{five}; return c.f(1); }',
     'cpp.invalid-reference-binding'),
    ('struct C { int (&f)(int); }; int g(int k) { C c{[](int a) { return a; }}; return c.f(1); }',
     'cpp.invalid-reference-binding'),
    ('struct C { int k = 3; int &r = nothing; }; int g() { return 0; }',
     'cpp.undeclared'),
    ('struct C { long k = 3; int &r = k; }; int g() { C c; return 0; }',
     'cpp.invalid-reference-binding'),
    ('int x; struct C { int &r = {}; }; int g() { return 0; }',
     'cpp.reference-initializer-required'),
    ('int x; union U { int k; int &r = x; }; int g() { return 0; }',
     'cpp.invalid-union-member'),
    ('struct C { static int &s; }; int &C::s; int g() { return C::s; }',
     'cpp.reference-initializer-required'),
    ('struct C { static int &s; }; int &C::s = 3; int g() { return C::s; }',
     'cpp.invalid-reference-binding'),
)
GAPS = (
    ('struct C { const int &r = 3; }; int g() { C c{}; return c.r; }',
     'cpp.unsupported.default-member-initializer-path'),
    ('struct C { const int &r = 3; C() {} }; int g() { C c; return c.r; }',
     'cpp.unsupported.default-member-initializer-path'),
    ('struct C { int &&r = 3; C() {} }; int g() { C c; return c.r; }',
     'cpp.unsupported.default-member-initializer-path'),
    ('struct C { static const int &s; }; const int &C::s = 3; int g() { return C::s; }',
     'cpp.unsupported.references'),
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
