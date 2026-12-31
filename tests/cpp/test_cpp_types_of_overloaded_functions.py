"""`decltype` of functions, reference members and array new-expressions.

N4659 [dcl.type.simple]/4, [over.over], [temp.deduct]/8, [expr.new].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'struct S{static int a[],b;};int S::a[]={1,2};int S::b=3;int f(){return S::a[1]+S::b;}',
    'struct S { int (&f)(int); };',
    'struct S { int (&f)(int); int g() { return f(3); } }; int h(int); int k() { S s{h}; return s.g(); }',
    'struct S { int (&f)(int); int (&g)(int) = f; }; int h(int); int k() { S s{h}; return s.g(1); }',
    'template<class T>struct S{void f(int n){new T[n][2];}};void run(S<int>*p){p->f(2);}',
    'struct S { ~S(); }; struct A { virtual S f(); virtual S g() const; }; auto p = &A::f; S h(A &a) { '
    'return (a.*p)(); }',
    'struct S { S() {} S(const S &) = delete; int v[3]; }; void f(int n) { new S[n][2]{}; }',
    'struct S { int a; ~S(); }; int f(int n) { return (new S[n][2])[1][1].a; }',
    'struct S { S(); ~S(); }; void f(int n) { new S[n][2](); delete[] new S[2][2]; }',
    'template <class T> int f(T n) { static thread_local T a[2] = {1, 2}; return a[n]; } int g() { return '
    'f(1); }',
    'template <class T> int f(T); using T = decltype(&f<int>); int h(T p) { return p(1); }',
    'struct S { int m(int); int m(long); }; template <class T, class U = decltype(&T::m)> int k(T *) { '
    'return 1; } template <class T> char k(...) { return 2; } static_assert(sizeof(k<S>(nullptr)) == 1);',
    'struct S { int m(int); }; template <class T, class U = decltype(&T::m)> int k(T *) { return 1; } '
    'template <class T> char k(...) { return 2; } static_assert(sizeof(k<S>(nullptr)) == 4);',
    'struct S { template <class V> int m(V); }; template <class T, class U = decltype(&T::m)> int k(T *) { '
    'return 1; } template <class T> char k(...) { return 2; } static_assert(sizeof(k<S>(nullptr)) == 1);',
    'struct S { static int m(int); }; using T = decltype(S::m); T *g(S s) { return s.m; }',
)
INVALID = (
    ('struct E{int v;};static const E a[1]={1,2};',
     'cpp.too-many-initializers'),
    ('struct E{int v;};static const E a[]={1.5};',
     'cpp.narrowing-conversion'),
    ('template<class T>struct S{void f(int n){new T[2][n];}};void run(S<int>*p){p->f(2);}',
     'cpp.invalid-new-array-bound'),
    ('struct S { S(int); }; void f(int n) { new S[n][2]; }',
     'cpp.no-viable-overload'),
    ('int f(int); int f(double); using T = decltype(f);',
     'cpp.ambiguous-overload'),
    ('int f(int); int f(double); using T = decltype(&f);',
     'cpp.ambiguous-overload'),
    ('template <class T> int f(T); using T = decltype(f);',
     'cpp.ambiguous-overload'),
    ('struct S { int m(int); int m(long); }; using T = decltype(&S::m);',
     'cpp.ambiguous-overload'),
    ('struct S { static int m(int); static int m(long); }; using T = decltype(S::m);',
     'cpp.ambiguous-overload'),
    ('struct S { static int m(int); }; using T = decltype(S().m); T *g(S s) { return s.m; }',
     'cpp.invalid-reference-type'),
    ('int f(int); int f(double); auto g = f;',
     'cpp.invalid-placeholder'),
    ('int f(int); int f(double); auto g = &f;',
     'cpp.invalid-placeholder'),
    ('int f(int); int f(double); template <class T> int k(T); int h() { return k(f); }',
     'cpp.no-viable-overload'),
    ('#include <functional>\n'
     'struct S { int operator()(int); int operator()(long); }; int g() { S s; std::function f = s; return 0; }',
     'cpp.no-viable-overload'),
)
GAPS = (
    ('struct S { ~S(); }; struct A { virtual S f(...); }; auto p = &A::f;',
     'cpp.unsupported.member-pointers'),
    ('struct A { S f(); }; auto p = &A::f;',
     'cpp.unsupported.syntax'),
    ('struct S { S() {} int k; }; void f(int n) { new S[n][2]{{}, {}}; }',
     'cpp.unsupported.allocation'),
    ('int f(int); using T = decltype(f); T g; int h() { return g(1); }',
     'cpp.unsupported.function-pointers'),
    ('template <class T> int f(T); using T = decltype(f<int>); T g; int h() { return g(1); }',
     'cpp.unsupported.function-pointers'),
    ('struct S { int m(int); }; using T = decltype(S().m);',
     'cpp.unsupported.member-pointers'),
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
