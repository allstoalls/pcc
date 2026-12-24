"""Accesses to volatile objects of scalar type, N4659 [dcl.type.cv], [conv.lval].

The C lane marks every load and store of a volatile lvalue in the IR, so no pass
removes or merges one. The last test reads that off the emitted instructions.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('scalar-accesses', 2075930169, r'''
#include <cstdint>
#include <type_traits>
''' + RECORDER + r'''
volatile int ready; const volatile int fixed = 3; volatile unsigned char bytes[4] = {1, 2, 3, 4};
struct Device { volatile uint32_t status; int plain; volatile int *link; };
template<class T> T added(T a, T b) { volatile T sum = a + b; return sum; }
int poll(volatile int *flag) { int n = 0; while (!*flag) { ++n; if (n == 3) *flag = 1; } return n; }
int through(volatile int &r) { r = r + 1; r += 2; ++r; r--; return r; }
int device(Device &d) { d.status = 7; d.status |= 8; *d.link = 5; return d.status + *d.link; }
void overload(volatile int *) { printf("volatile "); } void overload(int *) { printf("plain "); }
int cpp_test_entry() {
    volatile int local = 1; volatile double x = 0.5; volatile bool on = true; int *volatile p = nullptr; int target = 9; p = &target;
    printf("%g %d %ld\n", added(1.5, 2.25), added(1, 2), added(3L, 4L));
    printf("%d %d\n", poll(&ready), ready);
    printf("%d %d\n", through(local), local);
    volatile int linked = 0; Device d = {1, 2, &linked}; printf("%d %d\n", device(d), linked);
    for (volatile int i = 0; i < 3; ++i) bytes[i + 1] += bytes[i]; printf("%d %d %d\n", bytes[1], bytes[2], bytes[3]);
    printf("%d %g %d %d %d\n", fixed, x * 2, on, *p, *const_cast<int *>(&linked));
    volatile void *raw = &local; printf("%d\n", *static_cast<volatile int *>(raw)); *const_cast<int *>(static_cast<volatile int *>(raw)) = 5;
    overload(&linked); overload(&target); printf("%d\n", std::is_volatile<decltype(local)>::value);
    local; (void)*p; int copy = local; auto deduced = local; deduced = 6; printf("%d %d %zu\n", copy, deduced, sizeof(x));
    volatile float f = 1; f = f + 1; float big = 16777216.0f; volatile float t = big + 1; printf("%g %g\n", f, t - big);
  return recorded();
}
'''),
)
INVALID = (
    'volatile int v; int *p = &v;',
    'volatile int v; int &r = v;',
    'const volatile int v = 1; void f() { v = 2; }',
    'volatile int v; void f() { static_cast<int *>(&v); }',
)
GAPS = (
    ('struct S { int n; }; volatile S s;', 'cpp.unsupported.volatile'),
    ('struct S { int n; }; int f(volatile S *s) { return s->n; }', 'cpp.unsupported.volatile'),
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, expected, source, tmp_path, monkeypatch):
    assert run_owned_cpp(units(source), tmp_path, monkeypatch) == expected


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, expected, source, tmp_path):
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code


def test_every_volatile_access_reaches_the_instructions():
    from pcc.frontends.c.evaluator.c_evaluator import _compile_preprocessed_translation_unit_artifact as compile_unit
    source = 'int f(volatile int *p) { *p; *p = 1; *p = 1; return *p + *p; }'
    artifact = compile_unit('unit.cpp', source, target_triple='arm64-apple-darwin')
    text = str(artifact['ir_text'])
    assert (text.count('load volatile'), text.count('store volatile')) == (3, 2)
