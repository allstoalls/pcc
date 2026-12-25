"""`__fp16`, the binary16 storage type of the Arm C Language Extensions.

Every operation promotes it to float. It is a distinct type, mangled `Dh`, and
takes a floating register as an argument and a result. Other targets have no
such parameters and results, so pcc rejects the type there and only an arm64
Darwin host runs the reference programs. INVALID must be rejected by both
compilers. It uses neither, so every host rejects each program for its own error.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import unit_ir

PROGRAMS = (
    ('types-and-overloads', 42, '''
template <class A, class B> struct Same { static constexpr bool value = false; };
template <class A> struct Same<A, A> { static constexpr bool value = true; };
__fp16 h = 1.5f;
static_assert(sizeof(__fp16) == 2 && alignof(__fp16) == 2 && !Same<__fp16, float>::value, "");
static_assert(Same<decltype(h + h), float>::value && Same<decltype(-h), float>::value, "");
static_assert(Same<decltype(h + 1.0), double>::value && Same<decltype(h * 2), float>::value, "");
static_assert(Same<decltype(h += 1), __fp16 &>::value, "");
int promoted(float) { return 1; } int promoted(double) { return 2; }
int exact(__fp16) { return 3; } int exact(double) { return 4; }
int cpp_test_entry() { return promoted(h) * 10 + exact(h) * 10 + (h == 1.5f) * 2; }
'''),
    ('values', 127, '''
#include <string.h>
static unsigned bits(__fp16 h) { unsigned short u; memcpy(&u, &h, 2); return u; }
__fp16 table[3] = {1.0f, -0.5f, 65504.0f};
constexpr __fp16 tenth = 0.1f;
const __fp16 quarter = 2.25;
int cpp_test_entry() {
    __fp16 a = 0.1f, b = 3, large = 1e6f, small = 6e-8f, listed{2048}, zero[4] = {1};
    a += b; ++b; b--;
    int result = bits(a) == 0x4233 && bits(b) == 0x4200;
    result += (bits(large) == 0x7c00 && bits(small) == 1) * 2;
    result += (bits(tenth) == 0x2e66 && bits(quarter) == 0x4080) * 4;
    result += (bits(table[1]) == 0xb800 && bits(table[2]) == 0x7bff) * 8;
    result += (bits(listed) == 0x6800 && bits((__fp16)70000) == 0x7c00) * 16;
    result += (__builtin_isinf(large) && !__builtin_isnan(a) && !!a) * 32;
    return result + (bits(zero[0]) == 0x3c00 && bits(zero[3]) == 0) * 64;
}
'''),
    ('calls-classes-and-templates', 42, '''
__fp16 mixed(__fp16 a, float b, __fp16 c, double d, int i, __fp16 *p) { *p = a; return a * b + c * d + i; }
template <class T> T square(T a) { return a * a; }
template <class T> struct Box { T v; Box(T a) : v(a) {} T get() const { return v; } };
struct S { __fp16 h; unsigned short b; };
union U { __fp16 h; unsigned short b; };
int cpp_test_entry() {
    __fp16 q, r = mixed(1.5f, 2, 3, 4, 5, &q);
    Box<__fp16> box(2.5f); S s{box.get(), 7}; U u; u.b = 0x4400;
    const __fp16 &z = r;
    return int(z) + int(square(q) * 4) + int(s.h * 2) + (sizeof(S) == 4) * 4 + int(u.h) - int(s.b) + 7;
}
'''),
    ('arm-neon-scalar-types', 49, r'''
#include <arm_neon.h>
#include <cmath>
template <class A, class B> struct Same { static constexpr bool value = false; };
template <class A> struct Same<A, A> { static constexpr bool value = true; };
static_assert(Same<float16_t, __fp16>::value && Same<float32_t, float>::value && Same<float64_t, double>::value, "");
struct Half { unsigned short bits; };
template <> class std::numeric_limits<Half> { public: static constexpr int digits = 11; };
int cpp_test_entry() { float16_t h = 1.5f; return h * 20 + std::numeric_limits<Half>::digits + std::numeric_limits<uint8_t>::digits; }
'''),
)
INVALID = (
    ('int f(){__fp16 h{2049};return h;}', 'cpp.narrowing-conversion'),
    ('int f(){__fp16 h{65536};return h;}', 'cpp.narrowing-conversion'),
    ('int f(float a){__fp16 h{a};return h;}', 'cpp.narrowing-conversion'),
    ('int f(){__fp16 h=2;return h%2;}', 'cpp.invalid-operands'),
    ('int f(){__fp16 h=2;int a{h};return a;}', 'cpp.narrowing-conversion'),
)


def units(source):
    return (('unit.cpp', preprocess_cpp(source, target_triple='arm64-apple-darwin', source_name='unit.cpp')),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, expected, source, tmp_path, monkeypatch):
    assert run_owned_cpp(units(source), tmp_path, monkeypatch) == expected


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, expected, source, tmp_path):
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source', [source for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_invalid_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected, message


def test_other_targets_have_no_half_storage_type():
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='x86_64-unknown-linux-gnu').parse('__fp16 h;', 'unit.cpp')
    assert error.value.code == 'cpp.unsupported.extended-float'


def test_mangled_name():
    text = unit_ir('__fp16 add(__fp16 a, __fp16 *b) { return a + *b; }', 'arm64-apple-darwin')
    assert '_Z3addDhPDh' in text


@pytest.mark.parametrize('source,reason', (
    ('struct S{__fp16 a,b;};__fp16 f(S s){return s.a+s.b;}', 'homogeneous aggregate'),
    ('struct S{__fp16 a,b;};S f(){return S{1,2};}', 'homogeneous aggregate'),
    ('struct S{__fp16 a;};void f(S);void g(){f(S{1});}', 'homogeneous aggregate'),
    ('__fp16 f(double,double,double,double,double,double,double,double,__fp16 a){return a;}', 'stack argument'),
))
def test_calling_forms_without_a_lowering_stay_inside_one_object(source, reason):
    """Another compiler passes these in registers or bytes that pcc does not use."""
    from pcc.backend import BackendUnavailable
    from pcc.backend.self_backend_half import legalize_half_floats
    with pytest.raises(BackendUnavailable, match=reason):
        legalize_half_floats(unit_ir(source, 'arm64-apple-darwin'))
    if 'void g' not in source:
        head, _, tail = source.rpartition('S f' if 'S f' in source else '__fp16 f')
        name = 'S f' if 'S f' in source else '__fp16 f'
        legalize_half_floats(unit_ir(head + 'static ' + name + tail, 'arm64-apple-darwin'))
