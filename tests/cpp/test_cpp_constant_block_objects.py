"""Constant objects without an initializer and static constants of a block.

N4659 [dcl.constexpr]/9, [dcl.init]/7, [stmt.dcl]/4, [basic.stc.static].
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
    ('static-objects-of-a-block', 45170, r'''
struct S {
  constexpr S() : a(1), p(this) {}
  int a;
  const S *p;
  int b = 5;
};
struct B {
  constexpr B() = default;
  int z = 4;
};
struct T : B {
  using F = unsigned char;
  int *q;
  F m = 0;
  F n = B().z + 1;
  constexpr T() : q(nullptr) {}
};
template <class P>
struct H {
  struct I : P {
    int k = 9;
    constexpr I() {}
  };
  static const P *get() {
    alignas(16) static constexpr I one;
    return &one;
  }
  static int k() {
    static constexpr I two;
    return two.k;
  }
};
constexpr S global;
inline constexpr T other;
static constexpr T third;
struct M {
  static constexpr S inside(int k) { return S(); }
};
int cpp_test_entry() {
  static constexpr S s;
  constexpr T t;
  static constexpr T u;
  int r = s.a + s.b * 10 + (s.p == &s) * 100 + t.n * 1000 + u.z * 10000;
  r += (global.p == &global) + (other.n == 5) + third.z + H<B>::get()->z + H<B>::k();
  return r + int(reinterpret_cast<unsigned long>(H<B>::get()) % 16);
}
'''),
    ('tables-of-a-block', 31561, r'''
struct S {
  constexpr S() : a(1), p(this) {}
  int a;
  const S *p;
};
struct A {
  int k;
  const A *n;
};
inline const S *shared() {
  static constexpr S s;
  return s.p == &s ? &s : nullptr;
}
template <class T>
const T *own() {
  static constexpr T s;
  return s.p == &s ? &s : nullptr;
}
inline int listed() {
  static constexpr A a = {1, &a};
  static constexpr A b[2] = {{5, &b[1]}, {6, b}};
  return a.n->k + b[0].n->k * 10 + b[1].n->k * 100;
}
int cpp_test_entry() {
  static constexpr S s, t[2];
  int r = (s.p == &s) + (t[1].p == t + 1) * 2 + (t[0].p == t) * 4;
  r += (shared() == shared() && shared()) * 8 + (own<S>() && own<S>()->a) * 16;
  return r * 1000 + listed();
}
'''),
    ('several-declarators', 39452, r'''
const int *one() {
  static constexpr int a = 1, b = 2;
  (void)a;
  return &b;
}
const int *two() {
  constexpr static const int a = 1, b[2] = {3, 4}, c = 5;
  (void)a;
  (void)b;
  return &c;
}
const int *three() {
  const static constexpr int a = 1, b[2] = {3, 4};
  (void)a;
  return b + 1;
}
int fill(int n) {
  volatile int k[16];
  for (int i = 0; i < 16; i++) k[i] = n;
  return k[3];
}
int cpp_test_entry() {
  const int *p = one(), *q = two(), *r = three();
  int n = fill(9);
  return *p + *q * 10 + *r * 100 + n * 1000 + (one() == p) * 10000 + (two() == q) * 20000;
}
'''),
    ('references-in-tables', 337, r'''
inline int one() {
  static const void *const p[2] = {&p[1], p};
  return (p[0] == p + 1) + (p[1] == p) * 2;
}
inline int two() {
  static const void *p = &p;
  static constexpr const void *q = &q;
  return (p == &p) + (q == &q) * 2;
}
template <class T>
int three() {
  static void *p[3] = {p, p + 2, &p[1]};
  return (p[0] == p) + (p[1] == p + 2) * 2 + (p[2] == p + 1) * 4;
}
int cpp_test_entry() { return one() * 100 + two() * 10 + three<int>(); }
'''),
)
VALID = (
    'struct E { E() = default; E(E &&) = default; }; E g() { E e; return e; } E h() { E e; return '
    'static_cast<E &&>(e); }',
    'struct E { E() = default; E(E &&) = default; }; void g() { E e; E f = static_cast<E &&>(e); E '
    'h(static_cast<E &&>(f)); E i{static_cast<E &&>(f)}; }',
    'struct S { constexpr S() : a(1) {} int a; }; int f() { static constexpr S s; return s.a; }',
    'struct S { constexpr S() : a(1) {} int a; }; int f() { constexpr S s; return s.a; }',
    'struct S { constexpr S() : a(1) {} int a; }; constexpr S s; int f() { return s.a; }',
    'struct S { constexpr S() : a(1) {} int a; }; inline constexpr S s; int f() { return s.a; }',
    'struct S { constexpr S() : a(1) {} int a; }; struct T { static constexpr S s; }; ',
    'struct S { constexpr S() : a(1) {} int a; }; template <class T> struct U { static constexpr T s{}; '
    'static constexpr T v; }; int f() { return U<S>::s.a; }',
    'struct S { int a = 3; }; constexpr S s; static_assert(s.a == 3, ""); int f() { return s.a; }',
    'struct S {}; constexpr S s; int f() { constexpr S t; static constexpr S u; (void)t; (void)u; return '
    'sizeof(s); }',
    'struct S { int a = 3; }; constexpr S s[2]; static_assert(s[1].a == 3, ""); int f() { return s[1].a; }',
    'template <class T> int g() { static constexpr T t; constexpr T u; return t.a + u.a; } struct S { '
    'constexpr S() : a(1) {} int a; }; int f() { return g<S>(); }',
    'struct S { constexpr S() : a(1) {} int a; }; constexpr S s, t; int f() { static constexpr S u, v; '
    'return s.a + t.a + u.a + v.a; }',
    'struct S { constexpr S(int k = 4) : a(k) {} int a; }; constexpr S s; static_assert(s.a == 4, ""); int '
    'f() { return s.a; }',
    'struct S { constexpr explicit S() : a(4) {} int a; }; constexpr S s; static_assert(s.a == 4, ""); int '
    'f() { return s.a; }',
    'struct S { constexpr S() : a(1), p(this) {} int a; const S *p; }; constexpr S s; int f() { return s.a; }',
    'struct S { constexpr S() : a(1), p(this) {} int a; const S *p; }; constexpr S s{}; int f() { return s.a; }',
    'struct S { constexpr S() : a(1), p(this) {} int a; const S *p; }; int f() { static constexpr S s; '
    'return s.a; }',
    'struct S { constexpr S() : a(1), p(this) {} int a; const S *p; }; int f() { static constexpr S s{}; '
    'return s.a; }',
    'struct B { int z = 4; }; struct T : B { int n = 0; constexpr T() {} }; constexpr T s; int f() { '
    'return s.n; }',
    'struct B { constexpr B() = default; int z = 4; }; struct T : B { int n = 0; constexpr T() {} }; '
    'constexpr T s; int f() { return s.n; }',
    'struct T { int *q; int n = 0; constexpr T() : q(nullptr) {} }; constexpr T s; int f() { return s.n; }',
    'struct B { int z = 4; }; struct T { int n = B().z + 1; constexpr T() {} }; constexpr T s; int f() { '
    'return s.n; }',
    'struct S { constexpr S() : a(1), p(this) {} int a; const S *p; }; int f() { static constexpr S s[2]; '
    'return s[1].p->a; }',
    'int f() { static constexpr const void *p = &p; return p == &p; }',
    'struct A { int k; const A *n; }; int f() { static constexpr A a = {1, &a}, b = {2, &a}; return a.n->k '
    '+ b.n->k; }',
    'struct A { int k; const A *n; }; inline int f() { static constexpr A a = {1, &a}; return a.n->k; }',
    'int f() { static int a; static int *p = &a; return p == &a; }',
    'int f() { static constexpr int a = 3; static constexpr const int *p = &a; return *p; }',
    'int f() { static int a[3]; static constexpr int *p = &a[1]; return *p; }',
    'int f() { static void *p = &p; return p == &p; }',
    'struct A { int k; void *n; }; int f() { static A a = {1, &a}; return a.n == &a; }',
    'struct A { int k; void *n; }; int f() { static A a[2] = {{1, &a}, {2, a + 1}}; return a[0].n == &a; }',
    'struct S { constexpr S() : a(1), p(this) {} int a; const S *p; }; int f() { static constexpr S s, t; '
    'return t.a; }',
    'struct S { constexpr S() : a(1), p(this) {} int a; const S *p; }; int f() { static constexpr S s, '
    't[2]; return t[0].a; }',
    'struct S { constexpr S() : a(1), p(this) {} int a; const S *p; }; int f() { static constexpr S t[2], '
    's; return t[0].a; }',
    'struct S { constexpr S() : a(1), p(this) {} int a; const S *p; }; int cpp_test_entry() { static '
    'constexpr S s, t[2]; return t[0].a; }',
    'struct S { constexpr S() : a(1), p(this) {} int a; const S *p; }; constexpr S s, t[2]; int f() { '
    'return t[0].a; }',
    'struct S { constexpr S() : a(1), p(this) {} int a; const S *p; }; int f() { static constexpr S t[2]; '
    'int r = (t[1].p == t + 1) * 2 + (t[0].p == t) * 4; return r; }',
    'int f() { constexpr static const int a = 3, b = 4; static_assert(b == 4, ""); return b; }',
)
INVALID = (
    ('struct S { S() {} int a; }; constexpr S s; int f() { return 0; }',
     'cpp.invalid-constexpr-object'),
    ('struct S { int a; }; constexpr S s; int f() { return 0; }',
     'cpp.invalid-constexpr-object'),
    ('struct S { int a = 3; int b; }; constexpr S s; int f() { return s.a; }',
     'cpp.const-initializer'),
    ('int f() { constexpr int k; return 0; }',
     'cpp.invalid-constexpr-object'),
    ('struct S { private: constexpr S() : a(4) {} public: int a; }; constexpr S s; int f() { return s.a; }',
     'cpp.member-access'),
    ('struct S { constexpr S() : a(1), p(this) {} int a; const S *p; }; int f() { constexpr S s; return s.a; }',
     'cpp.invalid-constexpr-object'),
    ('struct S { constexpr S() : a(1), p(this) {} int a; const S *p; }; int f() { constexpr S s[2]; return '
     's[1].p->a; }',
     'cpp.invalid-constexpr-object'),
    ('struct A { int k; const A *n; }; int f() { static constexpr A a[] = {{1, &a[1]}, {2, a}}; return '
     'a[0].n->k; }',
     'cpp.invalid-sizeof'),
    ('int f() { static constexpr int a = 3, b; return b; }',
     'cpp.invalid-constexpr-object'),
)
GAPS = (
    ('struct S { constexpr S() : a(1) {} int a; }; template <class T> constexpr T v; int f() { return v<S>.a; }',
     'cpp.unsupported.constexpr-templates'),
    ('struct S { constexpr S() {} int a; }; constexpr S s; int f() { return 0; }',
     'cpp.unsupported.classes'),
    ('int f(int k) { const static constexpr int a = 3, b = k; return b; }',
     'cpp.unsupported.dynamic-initialization'),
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
