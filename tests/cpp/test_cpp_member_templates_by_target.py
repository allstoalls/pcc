"""Member templates that a target type selects, and members of private member class templates.

N4659 [over.over], [temp.mem], [class.access]/6.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'struct B { int a; bool b; }; struct D : B { D() : B({}) {} }; D d;',
    'struct B { int a; bool b; }; struct D : B { D() : B({3, true}) {} }; D d;',
    'struct B { int a; bool b; }; struct D : B { D() : B() {} }; D d;',
    'struct B { int a; bool b; }; struct D : B { D() : B{} {} }; D d;',
    'struct B { int a; bool b; }; struct D : B { D() : B{1, true} {} }; D d;',
    'struct B { int a = 4; bool b; }; struct D : B { D() : B({}) {} }; D d;',
    'struct E { E(); int e; }; struct B { int a; E b; }; struct D : B { D() : B({}) {} }; D d;',
    'struct B { int a; bool b; }; struct D { D() : b({}) {} B b; }; D d;',
    'struct B { int a; bool b; }; B b({}); B c({1, true});',
    'struct B { B(int, int = 1); int a; }; struct D : B { D() : B({3}) {} }; D d;',
    'struct R { template <class D> bool n(const D &, int *) const; bool n(const int &, int *) const; }; '
    'using F = bool (R::*)(const int &, int *) const; F f = &R::n;',
    'struct R { template <class D> bool n(const D &, int *) const; bool n(const int &, int *) const; }; '
    'bool g(const R *r, bool (R::*f)(const int &, int *) const) { return (r->*f)(3, nullptr); } bool '
    'h(const R &r) { return g(&r, &R::n); }',
    'struct R { template <class D> bool n(const D &, int *) const { return 1; } }; using F = bool '
    '(R::*)(const int &, int *) const; F f = &R::n;',
    'struct R { template <class D> D n(D) { return 1; } template <class D> D n(D *) { return 1; } }; using '
    'F = int (R::*)(int *); F f = &R::n;',
    'struct R { template <class D> void n(D) {} template <class D> void n(D *) {} }; using F = void '
    '(R::*)(int *); F f = &R::n;',
    'struct R { template <class D> void n(D) {} template <class D> void n(D) const {} }; using F = void '
    '(R::*)(int *) const; F f = &R::n;',
    'struct R { template <class D> static void n(D) {} }; void (*f)(int) = &R::n; void (*g)(int) = R::n;',
    'class C { class P; }; class C::P { template <class T> struct Q { Q(P *); void f(); T t; P *p; }; }; '
    'template <class T> C::P::Q<T>::Q(P *p) : p(p) {} template <class T> void C::P::Q<T>::f() {}',
    'class C { class P { template <class T> struct Q { Q(P *); T t; P *p; }; Q<int> *q; }; }; template '
    '<class T> C::P::Q<T>::Q(P *p) : p(p) {}',
    'class C { class P { template <class T> struct Q { Q(P *); static int n; T t; P *p; }; Q<int> *q; }; '
    '}; template <class T> int C::P::Q<T>::n = 3;',
    'class C { class P { template <class T> void f(T); }; }; template <class T> void C::P::f(T) {}',
    'class C { class P { struct Q { template <class T> Q(T); }; }; }; template <class T> C::P::Q::Q(T) {}',
    'class C { class P {}; template <class T> P f(T); }; template <class T> C::P C::f(T) { return {}; }',
    'struct __attribute__((aligned(64))) G { int a; }; static_assert(alignof(G) == 64);',
    'namespace { struct __attribute__((aligned(64))) G { int a; }; G g; } static_assert(alignof(G) == 64);',
    'constexpr int k = 64; namespace { struct __attribute__((aligned(k))) G { int a; }; G g; } '
    'static_assert(alignof(G) == 64);',
    'template <class T> struct W { __attribute__((aligned(64))) int a; }; W<int> w; '
    'static_assert(alignof(W<int>) == 64);',
    'union __attribute__((aligned(64))) G { int a; }; class __attribute__((aligned(32))) H { G *g; }; '
    'static_assert(alignof(G) == 64 && alignof(H) == 32);',
)
INVALID = (
    ('struct B { int a; bool b; }; struct D : B { D() : B({1, 2, 3}) {} }; D d;',
     'cpp.no-viable-overload'),
    ('struct R { template <class D> void n(D) {} }; using F = int (R::*)(int *); F f = &R::n;',
     'cpp.no-matching-function'),
    ('struct R { template <class D> static void n(D) {} }; void (R::*f)(int) = &R::n;',
     'cpp.no-matching-function'),
    ('class C { class P {}; }; template <class T> C::P f(T) { return {}; }',
     'cpp.member-access'),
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
