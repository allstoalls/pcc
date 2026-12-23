"""Casts to enumerations, alignof and inline functions with external linkage.

N4659 [expr.static.cast]/10, [expr.alignof], [dcl.inline]. An inline function
that nothing reaches is not emitted. GAPS are valid C++17 that stays
diagnosed; INVALID must be rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('enum-casts-and-alignof', 52997, r'''
#include <stdint.h>
enum U { A = 1, B = 6 }; enum S { N = -3, P = 2 }; enum class K : unsigned char { X = 200, Y }; enum F : short { Q = -5 }; enum B2 : bool { T = true };
enum class L : long { Z = 1L << 40 };
static int f(int v) { U u = (U)v; switch (u) { case A: return 10; case B: return 60; default: return (int)u; } }
template <int V> struct C { typedef int I; static constexpr K k = static_cast<K>(V); static constexpr U u = (U)(V & 7); };
struct AL { char c; double d; }; struct AM { char a[3]; short s; };
template <class T> constexpr int al() { if constexpr (alignof(T) > 4) return (int)alignof(T); else return 100 + (int)alignof(T); }
int cpp_test_entry() {
  long s = f(1) + f(6) + f(3) + f(7); int v = 300; double d = 5.9;
  s = s * 3 + (int)static_cast<K>(v) + (int)(K)v; s = s * 3 + (int)(K)d + (int)(S)(-2) + (int)(F)(v * 300); s += (T == (B2)v) * 5; s += (long)(L)(1LL << 41) >> 38;
  s += (int)C<250>::k + (int)C<250>::u; s += (int)(U)K::Y + (int)(K)B + (int)(F)N; U u = A; u = (U)(u | B); s += u * 2; s += (int)static_cast<U>(true);
  int arr[(int)static_cast<K>(77) - 70]; s += sizeof(arr); K m = K(5); s += (int)m;
  s = s * 2 + alignof(char) + alignof(short) * 3 + alignof(int[4]) * 5 + alignof(double) * 7 + alignof(void *) * 11 + alignof(AL) + alignof(AM) * 13 + alignof(int &) + alignof(uint64_t) + alignof(K) + alignof(const int[]);
  s += al<char>() + al<double>() * 3 + al<AM>() * 7;
  return (int)s;
}
'''),
    ('mutable-string-searches', 9704, r'''
#include <string.h>
#include <cstring>
int cpp_test_entry() {
  char a[] = "hello world, hello"; const char *c = a; int s = 0;
  *(char *)memchr(a, 'w', 18) = 'W'; s += a[6]; *std::strchr(a, 'h') = 'H'; s = s * 3 + a[0]; *strrchr(a, 'h') = 'J'; s = s * 3 + a[13]; s = s * 3 + (strstr(a, "lo") - a) + (int)(std::strpbrk(a, "xyzd") - a);
  s = s * 3 + (int)(strchr(c, 'W') - c) + (memchr(a, 'z', 18) == nullptr) + (strchr(a, 'q') == nullptr);
  return s;
}
'''),
)
# The static Linux link of these tests has no C library, so it leaves out the last program.
LINKED_PROGRAMS = PROGRAMS[:-1]
ADMITTED = (
    'int f();inline int f(){return 1;}int g(){return f();}',
    'inline int f();int g(){return f();}inline int f(){return 1;}',
    'inline int f();int f(){return 1;}int g(){return f();}',
    'namespace N{inline int f();}int g(){return 1;}',
    'static int f();inline int f(){return 1;}int g(){return f();}',
    'enum E{A};int f(int *p){return (E)(long)p;}',
    'enum E:int;int f(){return (E)3;}',
    'enum class E;int f(){return (int)(E)3;}',
    'enum E{A=1};constexpr E e=(E)1;int a[e];',
    'enum E{A};enum F{B};F f(E e){return (F)e;}',
    'enum E{A};enum F{B};F f(E e){return F(e);}',
    'int f(){return alignof(int[]);}',
    'int f(){return alignof(int)+alignof(double);}',
)
INVALID = (
    ('inline int main(){return 0;}', 'cpp.invalid-main-linkage'),
    ('int f(){return 1;}inline int f();', 'cpp.invalid-inline-specifier'),
    ('enum E{A};int f(int *p){return static_cast<E>(p);}', 'cpp.invalid-conversion'),
    ('enum E{A};int f(int *p){return (E)p;}', 'cpp.invalid-conversion'),
    ('enum class E{A};int f(){return static_cast<E>(1);}', 'cpp.invalid-conversion'),
    ('enum E{A=1};constexpr E e=(E)2;int a[e];', 'cpp.unsupported.dynamic-initialization'),
    ('enum E{A=(E)0};', 'cpp.incomplete-enum'),
    ('enum E{A};struct S{};int f(S s){return (E)s;}', 'cpp.invalid-conversion'),
    ('enum E{A};void g();int f(){return (E)g();}', 'cpp.void-value'),
    ('enum E{A};enum F{B};F f(E e){return e;}', 'cpp.invalid-conversion'),
    ('enum E{A};E f(int e){return E{e};}', 'cpp.unsupported.syntax'),
    ('int f(){return alignof(int());}', 'cpp.invalid-alignof'),
    ('int f(){return alignof(void);}', 'cpp.invalid-alignof'),
    ('struct S;int f(){return alignof(S);}', 'cpp.incomplete-class'),
    ('int f(int a){return alignof(a);}', 'cpp.unsupported.alignof'),
    ('enum E{A};E e;void f(){e=(E)1;e|=A;}', 'cpp.invalid-conversion'),
)
GAPS = (
    ('inline int f(){static int n;return ++n;}int g(){return f();}', 'cpp.unsupported.static-initialization-analysis'),
    ('extern "C" inline int f(){return 1;}int g(){return f();}', 'cpp.unsupported.inline-declarations'),
    ('enum E:int{A};E f(int e){return E{e};}', 'cpp.unsupported.syntax'),
    ('template<class T>int f(){return alignof(T);}int g(){return f<int>();}', 'cpp.unsupported.alignof'),
    ('struct S{int a;};template<class T>int f(T t){return alignof(T);}int g(){return f(S{1});}', 'cpp.unsupported.alignof'),
    ('alignas(8) int x;', 'cpp.unsupported.syntax'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


@pytest.mark.parametrize('name,expected,source', LINKED_PROGRAMS, ids=[row[0] for row in LINKED_PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(linux) == compile_host_cpp(linux)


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected


@pytest.mark.parametrize('source', ADMITTED)
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, output
