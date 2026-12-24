"""Casts to reference types and to pointers to arrays, which use the object as one of another type.

N4659 [expr.reinterpret.cast]/11, [expr.cast]/4.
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
    ('reference-casts', 2009428669, r'''
#include <cstring>
''' + RECORDER + r'''
struct A { int a; char c[4]; }; struct B { unsigned a; unsigned c; };
template<class To, class From> inline To punned(const From &from) { return reinterpret_cast<const To &>(from); }
struct Base1 { int x = 1; virtual ~Base1() {} }; struct Base2 { int y = 2; virtual ~Base2() {} }; struct Both : private Base1, private Base2 { int z = 3; };
int plus(int v) { return v + 1; }
int cpp_test_entry() {
  int grid[3][4]; for (int i = 0; i < 12; ++i) grid[i / 4][i % 4] = i;
  int (*rows)[4] = reinterpret_cast<int (*)[4]>(&grid[0][0]); printf("%d %d %d %d\n", rows[2][1], (*(rows + 1))[3], (int)sizeof(*rows), (int)(rows + 2 - rows));
  short (*halves)[8] = reinterpret_cast<short (*)[8]>(grid); printf("%d %d\n", halves[1][2], halves[2][0]);
  A a = {7, {1, 2, 3, 4}}; B &b = reinterpret_cast<B &>(a); b.a += 5; printf("%d %x\n", a.a, b.c); B copy = reinterpret_cast<const B &>(a); printf("%u\n", copy.a);
  printf("%lx %x %d\n", punned<unsigned long>(-2.5), punned<unsigned>(1.0f), 0);
  Both both; Base2 &second = (Base2 &)both; second.y = 9; Both &back = (Both &)second; printf("%d %d %d\n", ((Base1 &)both).x, second.y, back.z);
  const Both &fixed = both; ((Both &)fixed).z = 8; printf("%d\n", both.z);
  int (&call)(int) = reinterpret_cast<int (&)(int)>(plus); printf("%d\n", call(4));
  int v = 0x41424344; char &low = (char &)v; low = 'Z'; printf("%x\n", v); (reinterpret_cast<unsigned &>(v))++; printf("%x\n", v);
  void *raw = grid; printf("%d\n", (reinterpret_cast<int (&)[3][4]>(*static_cast<char *>(raw)))[2][3]);
  return recorded();
}
'''),
)
INVALID = (
    'void f() { reinterpret_cast<unsigned &>(4); }',
    'void f(const int &a) { reinterpret_cast<unsigned &>(a); }',
    'struct A { bool n : 1; }; void f(A &a) { reinterpret_cast<unsigned &>(a.n); }',
    'int &f() { return (int &)5; }',
    'void f(const int (*p)[2]) { reinterpret_cast<unsigned (*)[2]>(p); }',
)
GAPS = (
    ('double f(int a) { return (const double &)a; }', 'cpp.unsupported.c-style-cast'),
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
