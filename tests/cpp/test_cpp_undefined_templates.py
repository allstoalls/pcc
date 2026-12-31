"""Function templates without a definition in the unit, which another unit can instantiate, and neighbours.

N4659 [temp]/6, [temp.explicit], [over.over], [expr.pseudo], [dcl.fct.default]/4, [expr.new].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'template <class T> int f(T); int g() { return f(1); }',
    'struct M { template <class T> static int f(T); template <class T> int h(T); }; int g(M &m) { return '
    'M::f(1) + m.h(2); }',
    'template <class T> int f(T); int g() { int (*p)(int) = &f<int>; int (*q)(char) = f; return p(1) + '
    "q('a'); }",
    'struct S { S(); int a; }; struct T { int a; }; const S *g() { return new const S[2]; } auto h() { '
    'return new const S[2][2]; } auto k() { return new const int[2][2](); }',
    'void go(int *p) { using I = int; p->I::~I(); p->~I(); (*p).I::~I(); }',
    'namespace n { using J = int; enum E { e }; } void go(n::J *p, n::E *q) { p->n::J::~J(); q->n::E::~E(); }',
    'struct N { friend int k(const N &, int m = 2) { return m; } }; int g() { N n; return k(n); }',
    'struct T { int a; }; const T (*g())[2] { return new const T[3][2]{}; }',
    'struct M { template <class T> bool n(T); bool n(); }; int g() { bool (M::*p)(int) = &M::n; return p '
    '!= nullptr; }',
    'struct M { template <class T> bool n(T) { return true; } bool n(); }; int g() { bool (M::*p)(int) = '
    '&M::n; return p != nullptr; }',
)
INVALID = (
    ('int *g() { return new const int[2]; }',
     'cpp.const-initializer'),
    ('const int *g() { return new const int[2]; }',
     'cpp.const-initializer'),
    ('const int *g() { return new const int; }',
     'cpp.const-initializer'),
    ('struct T { int a; }; auto g() { return new const T[2][2]; }',
     'cpp.const-initializer'),
    ('struct T { int a; }; auto g() { return new const T[2]; }',
     'cpp.const-initializer'),
    ('struct N { friend int k(const N &, int m = 2) { return m; } }; int k(const N &, int);',
     'cpp.invalid-friend'),
    ('int k(struct N &, int); struct N { friend int k(N &, int m = 2) { return m; } };',
     'cpp.invalid-friend'),
    ('struct T { int a; }; const T (*g())[2] { return new const T[2][2]; }',
     'cpp.const-initializer'),
    ('struct T { int a; }; using R = const T[2]; const T (*g())[2] { return new R[3]; }',
     'cpp.const-initializer'),
    ('const int (*g())[2] { return new const int[2][2]; }',
     'cpp.const-initializer'),
)
GAPS = (
    ('template <int N> struct A { static const int v = N; }; A<3{}> a;',
     'cpp.unsupported.syntax'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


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
