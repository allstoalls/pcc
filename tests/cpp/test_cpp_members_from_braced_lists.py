"""Bases and class array members that braced lists initialize.

N4659 [dcl.init]/17.6, [class.base.init], [dcl.init.aggr].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are only linked, not run: their library functions trap.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'strcpy', 'strlen'))

PROGRAMS = (
    ('copies-of-bases-and-members', 929318, r'''
static int seen = 0;
static void note(long v) { seen = (seen * 31 + (int)v) % 1000003; }
struct M {
  M() : v(5) {}
  M(int v) : v(v) {}
  M(const M &o) : v(o.v + 1) {}
  M(M &&o) : v(o.v + 10) {}
  ~M() { note(v); }
  int v;
};
struct N {
  int a;
  M m;
};
struct D3 : N {
  D3() : N({}) {}
  D3(int) : N({2, 30}) {}
};
struct F {
  N n;
  F() : n({}) {}
  F(int) : n({2, 30}) {}
};
static void run() {
  D3 a, b(1);
  note(a.a);
  note(a.m.v);
  note(b.a);
  note(b.m.v);
  F c, d(1);
  note(c.n.a);
  note(c.n.m.v);
  note(d.n.a);
  note(d.n.m.v);
  N e({}), f({2, 30});
  note(e.m.v);
  note(f.m.v);
  N g = N({2, 30});
  note(g.m.v);
  N *h = new N({3, 40});
  note(h->m.v);
  delete h;
}
int cpp_test_entry() {
  run();
  return seen;
}
'''),
    ('default-initializers-of-arrays', 256531, r'''
#include <new>
struct S {
  int a, b;
};
struct L {
  S *h;
  short k;
};
static int seen;
struct T {
  char pad = 'x';
  L ls[3] = {};
  S big[5000]{};
  S grid[2][3] = {};
  int k = 2;
  ~T() { seen++; }
  T() {}
  T(int x) : big{{x, 1}}, k(x) {}
};
struct A {
  L ls[2] = {};
  int n[4] = {};
};
struct alignas(16) Q {
  unsigned char c[3];
};
struct U {
  Q q[2]{};
  Q r[1] = {{{1, 2}}};
  const S s[2] = {};
};
static unsigned char store[sizeof(T)];
int cpp_test_entry() {
  int r = 0;
  for (unsigned i = 0; i < sizeof store; i++) store[i] = 0xab;
  T *t = new (store) T;
  for (int i = 0; i < 3; i++) r = r * 3 + (t->ls[i].h == nullptr) + t->ls[i].k;
  long s = 0;
  for (S &x : t->big) s += x.a + x.b;
  for (auto &g : t->grid)
    for (S &x : g) s += x.a * 3 + x.b;
  r = r * 5 + (int)s + t->k;
  T u(4);
  s = 0;
  for (S &x : u.big) s = s * 2 % 9973 + x.a + x.b;
  r = r * 7 % 1000003 + (int)s + u.k + u.pad;
  t->~T();
  A a, b{};
  r = r * 3 % 1000003 + (a.ls[1].h == nullptr) + (b.ls[0].h == nullptr) * 2 + a.n[3] + b.n[2];
  A c{{{nullptr, 3}}};
  S q{4, 9};
  r = r * 3 % 1000003 + q.a * c.ls[0].k + (c.ls[1].h == nullptr);
  U w;
  r = r * 3 % 1000003 + w.q[1].c[2] + w.r[0].c[1] + w.s[1].b + (int)alignof(U);
  return r + seen;
}
'''),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected
