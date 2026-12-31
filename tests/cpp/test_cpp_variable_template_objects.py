"""Pointer constants and partial specializations of variable templates.

N4659 [temp]/1, [temp.class.spec].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'template <class T, class = void> constexpr const bool k = false; template <class T> constexpr const '
    'bool k<T *, void> = true; static_assert(k<int *> && !k<int>, "");',
    'template <class T, class = void> constexpr const bool k = false; template <class T> constexpr bool '
    'k<T *, void> = true; static_assert(k<int *> && !k<int>, "");',
    'template <class T, class = void> constexpr bool k = false; template <class T> const constexpr bool '
    'k<T *, void> = true; static_assert(k<int *> && !k<int>, "");',
    'template <class T, class = void> constexpr const bool k = false; template <> constexpr const bool '
    'k<int, void> = true; static_assert(k<int>, "");',
    'template <class T, class = void> inline constexpr bool k = false; template <class T> inline constexpr '
    'const bool k<T *, void> = true; static_assert(k<int *> && !k<int>, "");',
    'template <class T> constexpr const char *k = "a"; template <class T> constexpr const char *k<T *> = '
    '"b"; static_assert(k<int *>[0] == \'b\' && k<int>[0] == \'a\', "");',
    'template <class T> constexpr const char *const k = "a"; template <class T> constexpr const char '
    '*const k<T *> = "b"; static_assert(k<int *>[0] == \'b\' && k<int>[0] == \'a\', "");',
    'template <class A, class F, class = void> constexpr const bool k = false; template <class F> '
    'constexpr const bool k<void, F, decltype(void(sizeof(F)))> = true; static_assert(k<void, int> && '
    '!k<int, int>, "");',
    'constexpr const char *p = "ab"; int f() { static_assert(p[1] == \'b\', ""); return p[0]; }',
    'int x; constexpr int *p = &x; static_assert(p == &x, ""); int f() { return *p; }',
    'int g(int); constexpr int (*p)(int) = g; static_assert(p == g, ""); int f() { return p(3); }',
    'constexpr const int *p = nullptr; static_assert(p == nullptr, ""); bool f() { return p; }',
    'template <class T> constexpr const char *p = "ab"; int f() { return p<int>[0]; }',
    'template <class T> constexpr const T *p = nullptr; static_assert(p<int> == nullptr, ""); bool f() { '
    'return p<char>; }',
    'template <class T> inline constexpr const char *p = sizeof(T) == 1 ? "a" : "b"; int f() { return '
    'p<char>[0] + p<int>[0]; }',
    'struct S { int v; }; S s; template <class T> constexpr S *p = &s; template <> constexpr S *p<char> = '
    'nullptr; int f() { return p<int>->v; } static_assert(p<char> == nullptr, "");',
    'int f(int a) { return a; } int y; template <class T> constexpr int *p = &y + 1; int *g() { return '
    'p<int>; }',
    'struct C;template<class T> inline constexpr bool v=__is_trivially_copyable(T); bool b = v<int>;',
    'template<class T> inline constexpr int v=T::x + 1; struct S { static constexpr int x = 3; }; int a = v<S>;',
    'struct C;template<class T> constexpr bool v=__is_class(C); bool b = v<int>;',
    'struct C;template<class T> constexpr bool v=__is_class(T); bool b = v<int>; template <class T> bool '
    'operator==(T a, C *b) { return true; }',
    'template<class T> constexpr int g(T t) { return 3; } template<class T> constexpr int v=g(T()); int b '
    '= v<int>; template <class T, class = int> T &operator+=(T &a, const T *b);',
)
INVALID = (
    ('extern int e[]; template <class T> static constexpr int *p = e + sizeof(T); int *g() { return p<int>; }',
     'cpp.invalid-sizeof'),
    ('struct C;template<class T> inline constexpr bool v=__is_trivially_copyable(C) && sizeof(T) > 1;',
     'cpp.incomplete-class'),
    ('struct C;template<class T> inline constexpr int v=sizeof(T) + sizeof(C);',
     'cpp.incomplete-class'),
    ('template<class T> inline constexpr int v=missing;',
     'cpp.undeclared'),
    ('template<class T> inline constexpr int v=sizeof(T) + missing;',
     'cpp.undeclared'),
    ('struct C;constexpr bool v=__is_trivially_copyable(C);',
     'cpp.incomplete-class'),
    ('struct C;template<class T> int f() { return __is_trivially_copyable(C); }',
     'cpp.incomplete-class'),
)
GAPS = (
    ('template <class T, class = void> const bool constexpr k = false; template <class T> bool const '
     'constexpr k<T *, void> = true; static_assert(k<int *> && !k<int>, "");',
     'cpp.unsupported.syntax'),
    ('template <class T> int x; template <class T> constexpr int *p = &x<T>; int f() { return *p<int>; }',
     'cpp.unsupported.variable-templates'),
    ('template <class T> int g(T); template <class T> constexpr int (*p)(T) = g<T>; int f() { return '
     'p<char>(3); }',
     'cpp.unsupported.function-pointers'),
    ('template <class T> constexpr T *p; int f() { return *p<int>; }',
     'cpp.unsupported.constexpr-templates'),
    ('int *q; template <class T> constexpr int *p = q; int *g() { return p<int>; }',
     'cpp.unsupported.static-initialization-analysis'),
    ('template<class T> int (*v)(T) = nullptr; int b = v<int> == nullptr;',
     'cpp.unsupported.function-pointers'),
    ('template<class T> constexpr int (*v)(T) = nullptr; int b = v<int> == nullptr;',
     'cpp.unsupported.function-pointers'),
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
