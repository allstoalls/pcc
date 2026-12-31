"""Friend functions whose declarator has parentheses.

N4659 [class.friend], [dcl.meaning]/1, [meta.unary.prop].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'struct M { int a; }; template <class D, class T, class I = void> struct X { static constexpr int v = '
    '0; }; template <class D> struct X<D, void (D::Call::*)(const M &)> { static constexpr int v = 1; }; '
    'struct F { struct Call { void a(const M &); void b(M &); }; }; int f() { static_assert(X<F, '
    'decltype(&F::Call::a)>::v == 1, ""); static_assert(X<F, decltype(&F::Call::b)>::v == 0, ""); return 0; }',
    'struct M { int a; }; template <class D, class T, class I = void> struct X { static constexpr int v = '
    '0; }; template <class D> struct X<D, void (D::Call::*)(const M *)> { static constexpr int v = 1; }; '
    'struct F { struct Call { void a(const M *); void b(M *); }; }; int f() { static_assert(X<F, '
    'decltype(&F::Call::a)>::v == 1, ""); static_assert(X<F, decltype(&F::Call::b)>::v == 0, ""); return 0; }',
    'struct M { int a; }; template <class D, class T> struct X { static constexpr int v = 0; }; template '
    '<class D> struct X<D, void (D::Call::*)(const M &, D *)> { static constexpr int v = 1; }; struct F { '
    'struct Call { void a(const M &, F *); void b(M &); }; }; int f() { static_assert(X<F, '
    'decltype(&F::Call::a)>::v == 1, ""); static_assert(X<F, decltype(&F::Call::b)>::v == 0, ""); return 0; }',
    'struct M { int a; }; template <class D, class T> struct X { static constexpr int v = 0; }; template '
    '<class D> struct X<D, M (D::Call::*)(const M &, D *) const> { static constexpr int v = 1; }; struct F '
    '{ struct Call { M a(const M &, F *) const; void b(M &); }; }; int f() { static_assert(X<F, '
    'decltype(&F::Call::a)>::v == 1, ""); static_assert(X<F, decltype(&F::Call::b)>::v == 0, ""); return 0; }',
    'class M; template <class D, class T> struct X { static constexpr int v = 0; }; template <class D> '
    'struct X<D, void (D::Call::*)(const M &)> { static constexpr int v = 1; }; struct F { struct Call { '
    'void a(const M &); void b(M &); }; }; int f() { static_assert(X<F, decltype(&F::Call::a)>::v == 1, '
    '""); return 0; }',
    'template <class T> struct U { T t; }; struct A; using M = U<A>; template <class D, class T> struct X '
    '{ static constexpr int v = 0; }; template <class D> struct X<D, void (D::Call::*)(const M &)> { '
    'static constexpr int v = 1; }; struct F { struct Call { void a(const M &); void b(M &); }; }; int f() '
    '{ static_assert(X<F, decltype(&F::Call::a)>::v == 1, ""); return 0; }',
    'struct M { int a; }; template <class D, class T> struct X { static constexpr int v = 0; }; template '
    '<class D> struct X<D, void (*)(const M &)> { static constexpr int v = 1; }; void a(const M &); int '
    'f() { static_assert(X<int, decltype(&a)>::v == 1, ""); return 0; }',
    'struct M { int a; }; template <class T> struct X { static constexpr int v = 0; }; template <class D> '
    'struct X<void (const M &, D)> { static constexpr int v = 1; }; void a(const M &, int); int f() { '
    'static_assert(X<decltype(a)>::v == 1, ""); return 0; }',
    'struct S { virtual ~S(); }; struct T { ~T(); }; struct U : S {}; union V { int a; }; '
    'static_assert(__has_virtual_destructor(S), ""); static_assert(!__has_virtual_destructor(T), ""); '
    'static_assert(__has_virtual_destructor(U), ""); static_assert(!__has_virtual_destructor(V), ""); '
    'static_assert(!__has_virtual_destructor(int), ""); int f() { return 0; }',
    '#include <type_traits>\n'
    'struct S { virtual ~S(); }; struct U : S {}; struct W { virtual void f(); }; '
    'static_assert(std::has_virtual_destructor<U>::value && std::has_virtual_destructor_v<const S> && '
    '!std::has_virtual_destructor_v<W> && !std::has_virtual_destructor_v<S &> && '
    '!std::has_virtual_destructor_v<S *>, ""); int f() { return 0; }',
    'struct S {}; int g(S *s, int); struct T { friend int(::g)(S *s, int); int k; }; int f() { return 0; }',
    'namespace n { struct S {}; } n::S g(n::S *s, int); struct T { friend n::S(::g)(n::S *s, int); '
    'private: int k; }; n::S g(n::S *s, int) { T t; t.k = 3; return {}; } int f() { return 0; }',
    'namespace n { struct S {}; int h(S); } struct T { friend int(n::h)(n::S); private: int k; }; int '
    'n::h(S) { T t; t.k = 4; return t.k; } int f() { return 0; }',
    'struct S {}; int g(S); struct T { friend int(g)(S); private: int k; }; int g(S) { T t; t.k = 4; '
    'return t.k; } int f() { return 0; }',
    'struct E { E() = default; E(int); }; template <class T> struct P { P(T t); P(int, int) {} }; int f() '
    '{ E e(3); E g = E(4); return sizeof(e) + sizeof(g); }',
    'struct S {}; struct T { friend S(g)(int); friend bool(operator==)(const T &, const T &) { return '
    'true; } int k; }; S g(int) { return {}; } int f() { return T{} == T{}; }',
    'struct Y { int m(); }; struct T { friend int(Y::m)(); private: int k; }; int Y::m() { T t; t.k = 4; '
    'return t.k; } int f() { return Y().m(); }',
    'struct S {}; struct T { friend int((g))(S); private: int k; }; int g(S) { T t; t.k = 4; return t.k; } '
    'int f() { return g(S()); }',
    'struct S {}; int g(S); struct T { friend int((::g))(S); private: int k; }; int g(S) { T t; t.k = 4; '
    'return t.k; } int f() { return g(S()); }',
    'struct S {}; int *g(S); struct T { friend int *(::g)(S); private: int k; }; int *g(S) { T t; t.k = 4; '
    'return 0; } int f() { return g(S()) == 0; }',
)
INVALID = (
    ('struct I; int f() { return __has_virtual_destructor(I); }',
     'cpp.incomplete-class'),
    ('struct S {}; struct T { friend int(::nope)(S); int k; }; int f() { return 0; }',
     'cpp.undeclared'),
    ('struct S {}; int g(S); struct T { friend int(::g)(S, int); int k; }; int f() { return 0; }',
     'cpp.namespace-member-not-found'),
)
GAPS = (
    ('struct I; int f() { return __has_virtual_destructor(I[2]); }',
     'cpp.unsupported.arrays-or-lambdas'),
    ('namespace n { template <class U> int h(U); } struct T { template <class U> friend int(n::h)(U); '
     'private: int k; }; template <class U> int n::h(U) { T t; t.k = 4; return t.k; } int f() { return '
     'n::h(2); }',
     'cpp.unsupported.namespace-templates'),
    ('struct S {}; int g(S, int); struct T { friend int((::g)(S, int)); private: int k; }; int g(S, int) { '
     'T t; t.k = 4; return t.k; } int f() { return g(S(), 1); }',
     'cpp.unsupported.qualified-names'),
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
