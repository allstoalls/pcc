"""Names of base classes found through a derived class.

N4659 [class]/2, [class.qual], [basic.lookup.classref].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'struct A {}; struct B : A {}; struct C : B {}; int g(C) { return 1; } int f() { return g(C{}); }',
    'struct A {}; struct B : A {}; int g(B, int) { return 1; } int f() { return g(B{}, 1); }',
    'struct A {}; struct B : A {}; int g(B, int) { return 1; } int g(A, int) { return 2; } int f() { '
    'return g(B{}, 1) + g(A{}, 1); }',
    'struct A {}; struct B : A {}; constexpr int g(B, int) { return 1; } constexpr int g(A, int) { return '
    'g(B{}, 2); } int f() { return g(B{}, 1) + g(A{}, 1); }',
    'template <class T> struct Base { static int go(int a) { return a; } static int go(long); }; struct S '
    ': Base<S> { static int go(char *); using S::Base::go; }; int f() { return S::go(4); }',
    'template <class T> struct Base { static int go(int a) { return a; } static int go(long); }; struct '
    'Out { struct S : Base<S> { static int go(char *); using S::Base::go; }; }; int f() { return '
    'Out::S::go(4); }',
    'struct Base { static int go(int a) { return a; } }; struct S : Base { using S::Base::go; }; int f() { '
    'return S::go(4); }',
    'struct Base { static int go(int a) { return a; } typedef int num; }; struct S : Base { S::num v; int '
    'h() { return S::go(3) + S::Base::go(4); } }; int f() { return S().h(); }',
    'struct Base { int x; }; struct S : Base { int y; }; S::Base b; int f() { b.x = 4; return b.x; }',
    'struct Base { int x; }; struct S : Base { S::Base *p; int y; };',
    'template <class T> struct Base { int x; }; struct S : Base<int> { int y; }; S::Base b; int f() { b.x '
    '= 4; return b.x; }',
    'template <class T> struct Base { int x; }; struct S : Base<int> { Base *p; S::Base *q; Base<long> *r; '
    'S::Base<char> *s; int g() { Base b; b.x = 3; return b.x; } int y; };',
    'template <class T> struct Base { int x; }; template <class T> struct S : Base<T> { typename S::Base '
    '*q; int g() { typename S::Base b; b.x = 3; return b.x; } int y; }; int f() { S<int> s; return s.g(); }',
    'template <class T> struct Base { static int go(int a) { return a; } static int go(long); }; template '
    '<class T> struct S : Base<T> { static int go(char *); using S::Base::go; }; int f() { return '
    'S<int>::go(4); }',
    'namespace n { struct Base { int x; }; } struct S : n::Base { Base *p; int g() { Base b; b.x = 1; '
    'return b.x; } };',
    'namespace n { template <class T> struct Base { int x; }; } struct S : n::Base<int> { Base *p; int g() '
    '{ Base b; b.x = 1; return b.x; } };',
    'namespace n { template <class T> struct Base { int x; }; } struct S : n::Base<int> { Base<char> *p; };',
    'namespace n { struct Base { int x; }; } struct M : n::Base {}; struct S : M { Base *p; };',
    'struct Base { int x; }; struct Mid : private Base { }; struct S : Mid { ::Base *p; };',
    'struct Base { int x; }; struct Mid : private Base { Mid::Base *p; Base *q; };',
    'struct Base { int x; }; struct Mid : protected Base { }; struct S : Mid { Mid::Base *p; Base *q; };',
    'struct Base { int x; }; struct A1 : Base {}; struct A2 : Base {}; struct S : A1, A2 { S::Base *p; '
    'Base *q; };',
    'template <class T> struct Base { static int go(int a) { return a; } }; template <class T> struct S : '
    'Base<T> { }; int f() { return S<int>::Base::go(4) + S<int>::Base::go(5); } template <class T> int g() '
    '{ typename S<T>::Base b; return b.go(1) + S<T>::Base::go(4); } int h() { return g<int>(); }',
    'template <class T> struct Base { int v; Base(int a) : v(a) {} }; template <class T> struct S : '
    'Base<T> { S() : S::Base(4) {} }; int f() { S<int> s; return s.v; }',
    'template <class T> struct Base { int x; }; struct S1 : Base<int> {}; struct S2 {}; template <class T, '
    'class = void> struct Has { static const int v = 0; }; template <class...> struct Void { typedef void '
    'type; }; template <class T> struct Has<T, typename Void<typename T::Base>::type> { static const int v '
    '= 1; }; static_assert(Has<S1>::v == 1 && Has<S2>::v == 0, "");',
)
INVALID = (
    ('struct Base { int x; }; struct S : Base { Base *p; int y; S::S *q; }; S::S s;',
     'cpp.not-a-type'),
    ('struct Base { int x; }; struct Mid : private Base { }; struct S : Mid { S::Base *p; };',
     'cpp.member-access'),
    ('struct S { S *p; S::S *q; };',
     'cpp.not-a-type'),
    ('struct S { S() {} S::S(int) {} };',
     'cpp.not-a-type'),
    ('struct Base { int x; }; struct Mid : private Base { }; struct S : Mid { Base *p; };',
     'cpp.member-access'),
    ('struct Base { int x; }; struct Mid : private Base { }; Mid::Base *p;',
     'cpp.member-access'),
    ('template <class T> struct Base { int x; }; struct S1 : private Base<int> {}; template <class T> int '
     'g() { typename T::Base b; return 1; } int h() { return g<S1>(); }',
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
