"""`volatile auto`.

N4659 [dcl.spec.auto], [dcl.type.cv].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'template <class A, class B> struct Z { static const bool v = false; }; template <class A> struct Z<A, '
    'A> { static const bool v = true; }; int g() { volatile int v = 1; auto &a = v; volatile auto &b = v; '
    'const auto &c = v; auto d = v; a = 2; b = 3; d = 4; static_assert(Z<decltype(b), volatile int &>::v, '
    '""); static_assert(Z<decltype(c), const volatile int &>::v, ""); static_assert(Z<decltype(d), '
    'int>::v, ""); return c; }',
    'template <class A, class B> struct Z { static const bool v = false; }; template <class A> struct Z<A, '
    'A> { static const bool v = true; }; int g() { int k = 2; volatile auto *p = &k; auto *volatile q = '
    '&k; static_assert(Z<decltype(p), volatile int *>::v, ""); static_assert(Z<decltype(q), int '
    '*volatile>::v, ""); return *p + *q; }',
    'template <class A, class B> struct Z { static const bool v = false; }; template <class A> struct Z<A, '
    'A> { static const bool v = true; }; int g() { const int k = 2; volatile auto &p = k; '
    'static_assert(Z<decltype(p), const volatile int &>::v, ""); return p; }',
    'int g() { for (volatile auto i = 0; i < 3; i = i + 1) { } return 0; }',
    'volatile auto n = 3; static volatile auto m = 4L; int g() { return n + m; }',
    'int g() { int a[2] = {1, 2}; for (volatile auto i : a) { i = 4; } for (volatile auto &i : a) { i = 4; '
    '} return a[0]; }',
    'int g() { auto f = [](volatile auto x) { return x + 1; }; return f(2); }',
    'template <class T> int f(T t) { volatile auto x = t; auto volatile &y = x; return x + y; } int g() { '
    "return f(2) + f('a'); }",
    'int k; auto &r = k; static const auto &s = k; auto *p = &k; auto &&t = k; int g() { r = 3; return s + '
    '*p + t; }',
    'int k; auto &f() { return k; } const auto &h() { return k; } volatile auto *q() { return &k; } int '
    'g() { return f() + h() + *q(); }',
    'volatile int k; volatile auto &f() { return k; } auto &h() { return k; } int g() { f() = 3; return h(); }',
)
INVALID = (
    ('int g() { const int k = 2; volatile auto &p = k; p = 3; return p; }',
     'cpp.const-assignment'),
    ('int g() { volatile auto x = 1, y = 2.0; return x; }',
     'cpp.invalid-placeholder'),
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
