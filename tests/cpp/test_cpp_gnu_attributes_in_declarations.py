"""GNU attributes between the parts of a declaration.

GCC manual, "Attribute Syntax".
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'int f() { signed char __attribute__((aligned(16))) data[16] = {1, 2}; return data[1] + '
    '(int)(reinterpret_cast<unsigned long>(data) % 16); }',
    'int f() { int __attribute__((aligned(32))) x = 3; return x + (int)(reinterpret_cast<unsigned '
    'long>(&x) % 32); }',
    'int f() { int __attribute__((unused)) x = 3, y = 4; return x + y; }',
    'struct S { int __attribute__((aligned(16))) a, c; char b; }; static_assert(sizeof(S) == 32, ""); int '
    'f() { S s = {1, 2, 3}; return s.a + s.b; }',
    'static int __attribute__((noinline)) g(int x) { return x + 1; } int f() { return g(2); }',
    'int __attribute__((aligned(16))) *p; int f() { return p == nullptr; }',
    'int f() { for (int __attribute__((unused)) i = 0; i < 3; i++) return i + 4; return 0; }',
    'int f(int __attribute__((unused)) x) { return 1; }',
    'int f() { int const __attribute__((aligned(8))) x[2] = {1, 2}; return x[0]; }',
    'template <class T> int g(T t) { T __attribute__((aligned(16))) x[2] = {t, t}; return x[1]; } int f() '
    '{ return g(4); }',
    'template <class T> struct Q { T __attribute__((aligned(16))) v; T w; }; int f() { Q<int> q = {1, 2}; '
    'static_assert(sizeof(q) == 32 || sizeof(q) == 16, ""); return q.v + q.w; }',
    'static int g[3] __attribute__((__aligned__)); int f() { return g[0] + (int)(reinterpret_cast<unsigned '
    'long>(g) % 16); }',
    'struct S { char c; int a __attribute__((aligned(16))); char b; }; static_assert(sizeof(S) == 32 && '
    'alignof(S) == 16, ""); int f() { S s = {1, 2, 3}; return s.a; }',
    'struct S { char c; int a __attribute__((aligned(2))); char b; }; static_assert(sizeof(S) == 12 && '
    'alignof(S) == 4, ""); int f() { S s = {1, 2, 3}; return s.a; }',
    'struct S { char c; int *p[2] __attribute__((aligned(64), unused)); }; static_assert(sizeof(S) == 128, '
    '""); int f() { S s = {1, {}}; return s.p[0] == nullptr; }',
    'int f() { int x __attribute__((unused)) = 3, y __attribute__((unused)); y = 2; return x + y; }',
    'int f(int x __attribute__((unused)), int *y __attribute__((unused)), __attribute__((unused)) int z) { '
    'return 1; }',
    'template <class T, int N> struct B { T data[N] __attribute__((aligned(32))); static int k() { '
    'alignas(8) char c = 1; T t __attribute__((aligned(64))) = 3; return t + c + sizeof(B); } }; int f() { '
    'return B<int, 3>::k(); }',
    'template <int N> int g() { char __attribute__((aligned(N))) c = 1; return '
    '(int)(reinterpret_cast<unsigned long>(&c) % N) + c; } int f() { return g<64>(); }',
    'int f() { int (__attribute__((noinline)) *p)(int) = nullptr; return p == nullptr; }',
    'int g(int v) { switch (v) { case 1: v++; __attribute__((fallthrough)); case 2: v++; } return v; } int '
    'f() { return g(1); }',
    'struct S { static constexpr int __attribute__((unused)) k = 3; int __attribute__((unused)) m = 2; int '
    'const * __attribute__((unused)) p = nullptr; }; int f() { return S::k + S().m; }',
    'int *__attribute__((unused)) g; int *f() { return g; } const char *__attribute__((returns_nonnull)) '
    'h() { return "a"; }',
    'extern "C" int __attribute__((aligned(16))) g; int __attribute__((aligned(16))) g = 3; int f() { '
    'return g; }',
)
INVALID = (
    ('struct S { int __attribute__((aligned(16))) a; char b; }; static_assert(sizeof(S) == 32 && '
     'alignof(S) == 16, ""); int f() { S s = {1, 2}; return s.a + s.b; }',
     'cpp.static-assertion-failed'),
)
GAPS = (
    ('int f() { const int __attribute__((aligned(64))) a = 1, b = 2; static_assert(alignof(a) == 64 && '
     'alignof(b) == 64, ""); return a + b; }',
     'cpp.unsupported.alignof'),
    ('int __attribute__((aligned(16))) g[4]; static_assert(alignof(g) == 16, ""); int f() { return g[1]; }',
     'cpp.unsupported.alignof'),
    ('typedef int __attribute__((aligned(16))) A; static_assert(alignof(A) == 16, ""); int f() { A a = 3; '
     'return a; }',
     'cpp.unsupported.syntax'),
    ('typedef unsigned char __attribute__((aligned(4))) A[8]; int f() { A a = {3}; return a[0]; }',
     'cpp.unsupported.syntax'),
    ('int f() { __attribute__((aligned(16))) int x = 3; static_assert(alignof(x) == 16, ""); return x; }',
     'cpp.unsupported.alignof'),
    ('struct alignas(8) P { int a; }; int f() { P __attribute__((aligned(32))) p = {3}; '
     'static_assert(alignof(p) == 32, ""); return p.a; }',
     'cpp.unsupported.alignof'),
    ('int f() { signed char data[16] __attribute__((aligned(16))) = {1, 2}; static_assert(alignof(data) == '
     '16, ""); return data[1]; }',
     'cpp.unsupported.alignof'),
    ('int g __attribute__((aligned(32))) = 4; static_assert(alignof(g) == 32, ""); int f() { return g; }',
     'cpp.unsupported.alignof'),
    ('void f() __attribute__((aligned(16))); void f() {}',
     'cpp.unsupported.attributes'),
    ('int f() { int v[2] __attribute__((aligned(4))) = {1, 2}, w = 3; return v[0] + w; }',
     'cpp.unsupported.attributes'),
    ('int f() { using P = int __attribute__((aligned(2))) *; char b[8] = {}; P p = reinterpret_cast<P>(b + '
     '2); return *p; }',
     'cpp.unsupported.attributes'),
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
