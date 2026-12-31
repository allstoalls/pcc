"""Partial ordering of templates that a using-declaration names, and of templates with an ellipsis.

N4659 [temp.func.order], [temp.deduct.partial]/3, [over.match.funcs]/4.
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
    ('templates-of-a-base', 8060123, r'''
#include <utility>
template <class T>
struct B {
  template <class U>
  int A(U &&) {
    return 1;
  }
  template <class U>
  int C(U) const {
    return 10;
  }
  template <class U>
  static int D(U *) {
    return 100;
  }
  template <class U>
  int E(const U &) {
    return 7;
  }
  T t;
};
template <class T>
struct S : B<T> {
  template <class U>
  int g(S<U> &&o) {
    return this->A(std::move(o));
  }
  template <class U>
  int h(const S<U> &o) {
    return this->A(o);
  }
  int k(int &v) { return this->A(v); }
  using B<T>::A;
  using B<T>::C;
  using B<T>::D;
  using B<T>::E;
  template <class U>
  int A(const S<U> &) {
    return 2;
  }
  template <class U>
  int A(S<U> &&) {
    return 3;
  }
  template <class U>
  int C(U *) const {
    return 20;
  }
  template <class U>
  static int D(U) {
    return 200;
  }
  template <class U>
  int E(const U &) {
    return 8;
  }
};
int cpp_test_entry() {
  S<int> a;
  S<long> b;
  int i = 1;
  return a.g(std::move(b)) + 10 * a.h(b) + 100 * a.k(i) + 1000 * (a.C(1) + a.C(&i)) +
         10000 * (S<int>::D(&i) / 100 + S<int>::D(1) / 100) + a.E(4) * 1000000;
}
'''),
)
VALID = (
    'template <class T> struct S { S(const S &); S(S &&); template <class U> S &operator=(const S<U> &); '
    'template <class U> S &operator=(S<U> &&); S &operator=(const S &); S &operator=(S &&); template '
    '<class U, int = 0> S &operator=(U &&); }; void f(S<int> &a, S<int> b, S<long> c) { a = b; a = '
    'static_cast<S<int> &&>(b); a = c; a = static_cast<S<long> &&>(c); a = 5; }',
    'template <class T> struct S { template <class U> S &operator=(const S<U> &); template <class U> S '
    '&operator=(S<U> &&); template <class U> S &operator=(U &&); }; void f(S<int> &a, S<long> c) { a = c; '
    'a = static_cast<S<long> &&>(c); a = 5; }',
    'template <class T> struct S { template <class U> S &operator=(const S<U> &); template <class U> S '
    '&operator=(U &&); }; void f(S<int> &a, S<long> c) { a = c; }',
    'template <class T> struct S { template <class U> S &operator=(const S<U> &); template <class U> S '
    '&operator=(U &&); }; void f(S<int> &a, const S<long> &c) { a = c; }',
    'template <class T> struct S { template <class U> S &operator=(S<U> &&); template <class U> S '
    '&operator=(U &&); }; void f(S<int> &a, S<long> c) { a = static_cast<S<long> &&>(c); }',
    'template <class T> struct R { T *p; }; template <class T> struct S { template <class U = T> S '
    '&operator=(U &&); template <class U> S &operator=(const S<U> &); }; void f(S<R<const int>> &a, '
    'R<const int> r) { a = r; a = static_cast<R<const int> &&>(r); a = R<const int>{}; }',
    'template <class T> struct B { template <class U> int A(const B<U> &) { return 1; } template <class U> '
    'int A(B<U> &&) { return 2; } template <class U> int A(U &&) { return 3; } }; template <class T> '
    'struct S : B<T> { template <class U> void g(S<U> &&o) { this->A(static_cast<S<U> &&>(o)); } }; void '
    'f(S<int> &a, S<long> c) { a.g(static_cast<S<long> &&>(c)); }',
    'template <class T> struct B { template <class U> int A(const B<U> &) { return 1; } template <class U> '
    'int A(B<U> &&) { return 2; } }; template <class T> struct S : B<T> { template <class U> void g(S<U> '
    '&&o) { this->A(static_cast<S<U> &&>(o)); } }; void f(S<int> &a, S<long> c) { a.g(static_cast<S<long> '
    '&&>(c)); }',
    'template <class T> struct B {}; template <class T> struct S : B<T> {}; template <class U> int A(const '
    'B<U> &) { return 1; } template <class U> int A(B<U> &&) { return 2; } int f(S<long> c) { return '
    'A(static_cast<S<long> &&>(c)) + A(c); }',
    'template <class T> struct B {}; template <class U> int A(const B<U> &) { return 1; } template <class '
    'U> int A(B<U> &&) { return 2; } int f(B<long> c) { return A(static_cast<B<long> &&>(c)) + A(c); }',
    'template <class T> struct B { template <class U> int A(U &&) { return 1; } }; template <class T> '
    'struct S : B<T> { using B<T>::A; template <class U> int A(U &&) { return 3; } }; int f(S<int> &s) { '
    'return s.A(1); }',
    'struct B { template <class U> int A(U) { return 1; } }; struct C { template <class U> int A(U *) { '
    'return 2; } }; struct S : B, C { using B::A; using C::A; }; int f(S &s, int *p) { return s.A(p); }',
    'template <class T> int f(T *); template <class T> char f(T, ...); static_assert(sizeof(f((int *)0)) '
    '== 4 && sizeof(f(1)) == 1);',
    'template <class T> int f(T); template <class T> char f(T *, ...); static_assert(sizeof(f((int *)0)) '
    '== 1 && sizeof(f(1)) == 4);',
    'template <class T> int f(T *); template <class T> char f(...); static_assert(sizeof(f<int>((int *)0)) '
    '== 4);',
    'template <class T> int f(T *, ...); template <class T> char f(T, ...); static_assert(sizeof(f((int '
    '*)0, 3)) == 4 && sizeof(f(1, 2)) == 1);',
    'template <class T> int f(T *, int); template <class T> char f(T, ...); static_assert(sizeof(f((int '
    '*)0, 3)) == 4);',
    'template <class T> int f(T, int); template <class T> char f(T *, ...); static_assert(sizeof(f((int '
    '*)0, 3)) == 4);',
    'template <class T, class U> int f(T, U); template <class T> char f(T, ...); static_assert(sizeof(f(1, '
    '3)) == 4);',
    'template <class... T> int f(T...); template <class T> char f(T, ...); static_assert(sizeof(f(1)) == 1);',
)
INVALID = (
    ('struct B { template <class U> int A(U) { return 1; } }; struct C { template <class U> int A(U) { '
     'return 2; } }; struct S : B, C { using B::A; using C::A; }; int f(S &s) { return s.A(1); }',
     'cpp.ambiguous-overload'),
    ('struct C { template <class T> int f(T); template <class T> char f(T, ...); }; '
     'static_assert(sizeof(C().f(3)) == 4);',
     'cpp.ambiguous-overload'),
    ('template <class T> int f(T); template <class T> char f(T, ...); static_assert(sizeof(f(3)) == 4);',
     'cpp.ambiguous-overload'),
    ('template <class T> int f(...); template <class T> char f(...); int g() { return f<int>(1); }',
     'cpp.ambiguous-overload'),
    ('template <class T> int f(...); template <class T, class U = int> char f(...); int g() { return '
     'f<int>(1); }',
     'cpp.ambiguous-overload'),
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
