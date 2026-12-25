"""asm statements of a function with the operands of GNU C, N4659 [dcl.asm] and GCC manual, "Extended Asm".

An empty template has no instruction, so its operands alone decide the result.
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
    ('first-look', 1581568, r'''
''' + RECORDER + r'''
template <class T> void keep(const T &value) { asm volatile("" : : "r"(&value) : "memory"); }
struct Sample {
  int value;
  void hide() { __asm__ __volatile__("" : "+r"(value)); }
};
int next(int v) {
  int result;
  asm("" : "=r"(result) : "0"(v + 1));
  return result;
}
int cpp_test_entry() {
  Sample s{next(3)};
  keep(s);
  s.hide();
  printf("%d %d\n", s.value, next(next(s.value)));
  return recorded();
}
'''),
    ('operands', 653110, r'''
struct Slot { unsigned long last; unsigned long &where() { return last; } }; template<class T> T same(T v) { T r;
  asm("" : "=r"(r) : "0"(v)); return r; } int cpp_test_entry() { Slot s{4}; unsigned long &r = s.last;
  asm volatile("" : "=r"(r) : "0"(r + 1)); __asm("" : [out] "=r"(s.where()) : "[out]"(s.last * 2));
  int t[2] = {1, 2}, k = 0; asm("" : "+r"(t[k++])); asm volatile("" : : "r"(&t[0]), "r"(t[1]) : "memory", "cc");
  const int c = 7; asm("" :: "r"(c)); __asm__ __volatile__("");
  return s.last + k * 100 + same(3) * 1000 + same('A') * 10000; }
'''),
    ('discarded', 5, r'''
template<class T> int size(T v) { if constexpr (sizeof(T) == 8) { asm goto("" : : : : out); out: return 1; } else { asm("" : "+r"(v)); return v; } } int cpp_test_entry() { int a = size(4) + 1; if constexpr (sizeof(int) == 8) { asm("unknown %0" : "=r"(a)); } auto f = [&a] { asm volatile("" : "+r"(a) : : "memory"); return a; }; return f(); }
'''),
    ('counter', 42, r'''
#if defined(__aarch64__)
inline unsigned long now() { unsigned long v; __asm__ __volatile__("mrs %0, cntvct_el0" : "=r"(v)); return v; }
#else
inline unsigned long now() { static unsigned long v; __asm__ __volatile__("" : "+m"(v)); return v++; }
#endif
int cpp_test_entry() { unsigned long first = now(), last = first; int moved = 0; for (int i = 0; i < 100000; i++) {
  unsigned long next = now(); if (next < last) return 1; moved += next != last; last = next; }
  return moved > 2 && first < last ? 42 : 2; }
'''),
)
INVALID = (
    'int f(int x){asm("" : "r"(x));return x;}',
    'int f(int x){asm("" : : "=r"(x));return x;}',
    'int f(){const int x=1;asm("" : "=r"(x));return x;}',
    'int f(int x){asm("" : "=r"(x+1));return x;}',
    'int f(int x){asm(x);return x;}',
    'int f(int x){asm("" : "=r"(x))return x;}',
)
GAPS = (
    ('int f(){asm goto("" : : : : out);return 0;out:return 1;}', 'cpp.unsupported.asm'),
    ('struct S{int n;};int f(S s){asm("" : : "m"(s));return s.n;}', 'cpp.unsupported.asm'),
    ('struct S{int n:3;};int f(S s){asm("" : : "r"(s.n));return s.n;}', 'cpp.unsupported.asm'),
    ('asm("");int f(){return 1;}', 'cpp.unsupported.syntax'),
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
