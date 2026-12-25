"""delete of an object through a base with a virtual destructor, N4659 [expr.delete]/3, [class.dtor]/9-13.

The program replaces the global deallocation functions and prints the size that each one gets.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The original program provides these strong replacement definitions.
# Never add duplicate trapping definitions for user-owned allocation functions.
REPLACEMENTS = ('_Znwm', '_ZdlPv', '_ZdlPvm')
LIBRARY = TRAPPING_LIBRARY
for replacement in REPLACEMENTS:
    LIBRARY = LIBRARY.replace(f'.globl {replacement}\n{replacement}:\n  ud2\n', '')
PROGRAMS = (
    ('virtual-destruction', 315479984, r'''
#include <cstdlib>
#include <new>
''' + RECORDER + r'''
void *operator new(size_t n) { printf("new %d ", (int)n); return malloc(n); }
void operator delete(void *p) noexcept { printf("free "); free(p); }
void operator delete(void *p, size_t n) noexcept { printf("free %d ", (int)n); free(p); }
struct Base { int a = 1; virtual ~Base() { printf("~Base "); } virtual int f() const { return 1; } };
struct Derived : Base { long b[4]; ~Derived() override { printf("~Derived "); } int f() const override { return 2; } };
struct Implicit : Derived { char c[100]; }; struct Defaulted : Base { Implicit i; ~Defaulted() = default; };
struct Abstract { virtual int g() = 0; virtual ~Abstract() = 0; }; Abstract::~Abstract() { printf("~Abstract "); }
struct Concrete final : Abstract { int n; Concrete(int k) : n(k) {} int g() override { return n; } };
struct NoVirtual { virtual int h() { return 5; } int k = 3; ~NoVirtual() { printf("~NoVirtual "); } };
struct Throwing { virtual ~Throwing() noexcept(false) { printf("~Throwing "); throw 3; } }; struct After : Throwing { ~After() noexcept(false) { printf("~After "); } };
template <class T> struct Node { T value; virtual ~Node() { printf("~Node "); } virtual T get() { return value; } }; template <class T> struct Leaf : Node<T> { T more; ~Leaf() { printf("~Leaf "); } T get() override { return more; } };
Base *make(int n) { if (n == 0) return new Base; if (n == 1) return new Derived; if (n == 2) return new Implicit(); return new Defaulted; }
int cpp_test_entry() {
    for (int i = 0; i < 4; ++i) { Base *p = make(i); printf("%d ", p->f()); delete p; printf("\n"); }
    Abstract *a = new Concrete(7); printf("%d ", a->g()); delete a; const Abstract *q = new Concrete(8); delete q; printf("\n");
    NoVirtual *v = new NoVirtual; printf("%d ", v->h()); delete v; printf("\n"); Base *none = nullptr; delete none;
    try { Throwing *t = new After; delete t; } catch (int n) { printf("caught %d\n", n); }
    Node<int> *n = new Leaf<int>; delete n; printf("%d\n", (int)noexcept(delete v) + (int)noexcept(delete (Throwing *)nullptr));
    Base *d = new Derived; d->~Base(); operator delete(d); printf("\n"); Derived local; printf("\n");
  return recorded();
}
'''),
)
INVALID = (
    'struct A { ~A() = 0; };',
    'struct A { virtual ~A() = 0 {} };',
    'struct A { virtual ~A() = 0; }; A a;',
    'struct A { protected: virtual ~A(); }; void f(A *p) { delete p; }',
)
GAPS = (
    ('struct A { virtual ~A(); void operator delete(void *); }; void f(A *p) { delete p; }', 'cpp.unsupported.class-allocation-functions'),
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


LINUX = PROGRAMS


# An empty target-specific subset is not a test case; PROGRAMS still owns
# the native Darwin and reference obligations.
if LINUX:
    @pytest.mark.parametrize('name,expected,source', LINUX, ids=[row[0] for row in LINUX])
    def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
        linux = units(source, 'x86_64-unknown-linux-gnu')
        artifact = compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))
        assert artifact == compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))
        # Only omit fixture traps when the actual original object owns the
        # matching strong definitions (not weak runtime defaults).
        from pcc.backend.elf_x86_64 import STB_GLOBAL, parse_relocatable
        definitions = {symbol.name for symbol in parse_relocatable(artifact.objects[0]).symbols
                       if symbol.binding == STB_GLOBAL and symbol.section_index != 0}
        assert set(REPLACEMENTS) <= definitions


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
