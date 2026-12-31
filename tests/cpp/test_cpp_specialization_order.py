"""Partial ordering of specializations with formed arguments, and parameters without a source.

N4659 [temp.class.order], [temp.deduct.partial], [temp.deduct.type]/4.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    '#include <type_traits>\n'
    'struct N {}; template <class H, class C, class D, class I = void> struct X; template <class D> struct '
    'X<const N *, const N *, D> { static int f() { return 1; } }; template <class H, class D> struct X<H, '
    'const N *, D, std::enable_if_t<!std::is_same_v<H, N *>, void>> { static int f() { return 2; } }; int '
    'g() { return X<const N *, const N *, int>::f() + X<int, const N *, int>::f(); }',
    '#include <type_traits>\n'
    'template <class T, class I = void> struct X { }; template <class T> struct X<T, std::void_t<typename '
    'T::a>> { static int f() { return 1; } }; template <class T> struct X<T *, void> { static int f() { '
    'return 2; } }; struct S { using a = int; }; int g() { return X<S>::f() + X<S *>::f(); }',
    '#include <type_traits>\n'
    'template <class T, class I = void> struct X { }; template <class T> struct X<T, '
    'std::enable_if_t<(sizeof(T) > 4)>> { static int f() { return 1; } }; template <> struct X<int *, '
    'void> { static int f() { return 2; } }; int g() { return X<long>::f() + X<int *>::f(); }',
    '#include <type_traits>\n'
    'template <class T, class U, class I = void> struct X { }; template <class T, class U> struct X<T, U, '
    'std::enable_if_t<(sizeof(U) > 4)>> { static int f() { return 1; } }; template <class T> struct X<T, '
    'T, std::enable_if_t<(sizeof(T) > 4)>> { static int f() { return 2; } }; int g() { return X<long, '
    'long>::f() + X<int, long>::f(); }',
    '#include <type_traits>\n'
    'template <class T, class U, class I = void> struct X { }; template <class T, class U> struct X<T, U '
    '*, std::enable_if_t<(sizeof(T) > 4)>> { static int f() { return 1; } }; template <class T, class U> '
    'struct X<T, U, std::enable_if_t<(sizeof(T) > 4)>> { static int f() { return 2; } }; int g() { return '
    'X<long, long *>::f() + X<long, long>::f(); }',
    'template <class F, bool K> struct L { explicit L(F &&f) {} static int k() { return K; } }; template '
    '<class F> L(F) -> L<F, false>; int g() { L l([] { return 1; }); return l.k(); }',
    'template <int N> int f(int x) { return N; } int f(long x) { return 3; } int run() { return f(42); }',
    'template <class T, int N> struct A { T v[N]; }; template <class T, int N> int f(A<T, N> a) { return '
    'N; } template <class T, int N> int f(T a) { return 5; } int run() { A<int, 3> a; return f(a); }',
    '#include <utility>\n'
    'auto f(int a, char b) { return std::pair(a, b); } static_assert(sizeof(f(1, \'a\')) == 8, ""); int g() '
    '{ std::pair p{1, 2L}; std::pair q(p); return p.first + q.second; }',
    '#include <utility>\nauto f(int a) { return std::pair("abc", a).first[1]; }',
    '#include <optional>\n'
    'auto f(int a) { return std::optional(a); } int g() { std::optional o = 3L; std::optional p(o); return '
    '*f(1) + *o + *p; }',
    '#include <vector>\n'
    'int g() { std::vector v{1, 2, 3}; std::vector w(v); std::vector u(v.begin(), v.end()); return v[1] + '
    'w[2] + u[0]; }',
    '#include <tuple>\n'
    "int g() { std::tuple t(1, 2L, 'c'); std::tuple u{t}; return std::get<0>(t) + std::get<2>(u); }",
    '#include <memory>\n'
    'int g() { std::shared_ptr<int> s(new int(3)); std::weak_ptr w(s); std::shared_ptr t(w); return *t; }',
    '#include <functional>\n'
    'int h(int a) { return a; } int g() { std::function f = h; std::function k = [](int a, long b) { '
    'return a; }; return f(3) + k(1, 2); }',
    '#include <mutex>\nint g() { std::mutex m; std::lock_guard l(m); return 0; }',
    '#include <mutex>\nint g() { std::mutex m; std::unique_lock l(m); return l.owns_lock(); }',
    'template <int N> int f(int (*p)(int (&)[N])) { return N; } int h(int (&)[4]); int g() { return f(h); }',
    '#include <type_traits>\n'
    'template <class T, class I = void> struct X { }; template <class T> struct X<T, typename '
    'std::enable_if<(sizeof(T) > 4)>::type> { static int f() { return 1; } }; template <class T> struct '
    'X<const T, typename std::enable_if<(sizeof(const T) > 4)>::type> { static int f() { return 2; } }; '
    'int g() { return X<const long>::f(); }',
)
INVALID = (
    ('template <class F, bool K> struct L { L(F f) {} }; int g() { L l(3); return 0; }',
     'cpp.no-viable-overload'),
    ('template <class F, bool K> struct L { L(F f) {} }; template <class F> L(F, int) -> L<F, true>; int '
     'g() { L l(3); return 0; }',
     'cpp.no-viable-overload'),
    ('template <int N> int f(int x) { return x + N; } int run() { return f(42); }',
     'cpp.no-viable-overload'),
    ('template <int N> int f() { return N; } int run() { return f<>(); }',
     'cpp.no-viable-overload'),
    ('#include <array>\nint g() { std::array a{}; return a.size(); }',
     'cpp.no-viable-overload'),
)
GAPS = (
    ('#include <type_traits>\n'
     'template <class T, class I = void> struct X { }; template <class T> struct X<T, '
     'std::enable_if_t<(sizeof(T) > 4)>> { static int f() { return 1; } }; template <class T> struct X<T '
     '*, void> { static int f() { return 2; } }; int g() { return X<long>::f() + X<int *>::f(); }',
     'cpp.unsupported.class-templates'),
    ('#include <type_traits>\n'
     'template <class T, class I = void> struct X { }; template <class T> struct X<T, '
     'std::enable_if_t<(sizeof(T) > 4)>> { static int f() { return 1; } }; template <class T> struct X<T '
     '*, std::enable_if_t<(sizeof(T) > 2)>> { static int f() { return 2; } }; int g() { return '
     'X<long>::f() + X<int *>::f(); }',
     'cpp.unsupported.class-templates'),
    ('#include <type_traits>\n'
     'template <class T, class U, class I = void> struct X { }; template <class T, class U> struct X<T, U '
     '*, std::enable_if_t<(sizeof(T) > 4)>> { static int f() { return 1; } }; template <class A, class B> '
     'struct X<A, B, std::enable_if_t<(sizeof(B) > 4)>> { static int f() { return 2; } }; int g() { return '
     'X<long, long *>::f() + X<long, long>::f(); }',
     'cpp.unsupported.class-templates'),
    ('#include <type_traits>\n'
     'template <class T, class I = void> struct X { }; template <class T> struct X<T, '
     'std::void_t<decltype(T())>> { static int f() { return 1; } }; template <class T> struct X<T *, void> '
     '{ static int f() { return 2; } }; int g() { return X<int>::f() + X<int *>::f(); }',
     'cpp.unsupported.class-templates'),
    ('#include <type_traits>\n'
     'template <class T, class I = void> struct X { }; template <class T> struct X<T, std::void_t<typename '
     'T::a>> { static int f() { return 1; } }; template <class T> struct X<T, std::void_t<typename T::b>> '
     '{ static int f() { return 2; } }; struct S { using a = int; using b = int; }; int g() { return '
     'X<S>::f(); }',
     'cpp.unsupported.class-templates'),
    ('#include <type_traits>\n'
     'template <class T> struct Id { using type = T; }; template <class T, class U> struct X { }; template '
     '<class T> struct X<T, typename Id<T>::type> { static int f() { return 1; } }; template <class T> '
     'struct X<T *, T *> { static int f() { return 2; } }; int g() { return X<int, int>::f() + X<int *, '
     'int *>::f(); }',
     'cpp.unsupported.class-templates'),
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
