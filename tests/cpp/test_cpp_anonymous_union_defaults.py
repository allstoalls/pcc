"""Default member initializers in the anonymous unions of a class, N4659 [class.mem]/9, [class.base.init]/9.

A constructor or an aggregate uses the initializer if nothing else initializes
the union. The expected values come from the reference compiler.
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
    ('defaults', 180315330, r'''
#include <cstddef>
#include <cstdint>
''' + RECORDER + r'''
struct Sizes {
  std::size_t count{1};
  union {
    std::int64_t *outside;
    std::int64_t inside[5]{};
  };
  Sizes() { inside[0] = 7; }
  explicit Sizes(std::size_t n) : count(n) {}
  Sizes(std::size_t n, std::int64_t *p) : count(n), outside(p) {}
};
struct Plain {
  int n = 2;
  union { int a = 3; char b; };
  union { char c; short d = 4; };
  int e = n + a;
};
struct Listed { int n; union { int a = 3; char b; }; int c = 2; };
struct Pair { int x, y; };
struct Buffer {
  union { long *p; Pair pair{3, 4}; };
  int sum() const { return pair.x + pair.y; }
};
int calls;
int next() { return ++calls; }
struct Lazy {
  union { int a = next(); long b; };
  Lazy() {}
  explicit Lazy(long x) : b(x) {}
};
struct Derived : Plain { int f = d * 2; };
Plain global;
int cpp_test_entry() {
  std::int64_t x = 9;
  Sizes s, t(4), u(3, &x);
  printf("%d %d %d\n", int(s.count), int(s.inside[0]), int(s.inside[4]));
  printf("%d %d %d\n", int(t.count), int(t.inside[0]), int(t.inside[4]));
  printf("%d %d\n", int(u.count), int(*u.outside));
  Plain p, q{};
  printf("%d %d %d %d %d %d\n", p.n, p.a, p.d, p.e, q.a, q.d);
  p.b = 'x';
  Plain copy = p;
  q = p;
  printf("%c %c %d\n", copy.b, q.b, global.a * 10 + global.d);
  Listed one{1}, two{1, {5}}, none{};
  printf("%d %d %d %d %d %d\n", one.a, one.c, two.a, two.c, none.a, none.n);
  Buffer buffer;
  printf("%d %d\n", buffer.sum(), int(sizeof buffer));
  Lazy made, given(8), again;
  printf("%d %d %d %d\n", made.a, int(given.b), again.a, calls);
  Derived d;
  Plain *heap = new Plain;
  printf("%d %d\n", d.f + d.a, heap->a + heap->d);
  delete heap;
  return recorded();
}
'''),
    ('class-templates', 2115718742, r'''
''' + RECORDER + r'''
template <class T> struct First { union { T a = 5; long b; }; };
template <class T> struct Second {
  int k = 2;
  union { T a; long b = 7; };
  Second() {}
  Second(T x) : a(x) {}
};
int cpp_test_entry() {
  First<int> f;
  Second<int> s, t(4);
  printf("%d %ld %d %d\n", f.a, s.b, t.a, s.k + t.k);
  return recorded();
}
'''),
)
INVALID = (
    'struct S { union { int a = 1; int b = 2; }; };',
    'struct S { union { int a = "x"; int b; }; };',
    'struct S { union { int a = 1; int b; }; S() : a(1), b(2) {} };',
    'struct S { union { int a[2]{1, 2, 3}; int b; }; };',
    'struct S { union { char c{300}; int b; }; };',
)
GAPS = (
    ('struct S { union { int a; union { int b = 2; char c; }; }; };', 'cpp.unsupported.classes'),
    ('struct P { int x; P() : x(6) {} }; struct S { union { int a; P p{}; }; };', 'cpp.unsupported.unions'),
    ('union U { int a = 5; long b; };', 'cpp.unsupported.classes'),
    ('struct S { union { int a = 5; long b; } u; };', 'cpp.unsupported.classes'),
    ('int f() { union { int a = 5; long b; }; return a; }', 'cpp.unsupported.classes'),
    ('struct S { int n; union { int a = 3; long b; }; }; int f() { S s{1, {5}}; return s.a; }', 'cpp.unsupported.unions'),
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
