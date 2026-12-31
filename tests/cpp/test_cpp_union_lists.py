"""Braced lists for unions whose members have constructors.

N4659 [dcl.init.aggr]/16, [class.union].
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
    ('function-pointer-members', 151, r'''
#include <atomic>
struct Reset {
  int n;
};
template <class T>
static void nothing(const T &) {}
template <class T>
struct Hook {
  void store(T *cb) { cb_.store(cb); }
  T *load() const { return cb_.load(); }
  union {
    T *plain_;
    std::atomic<T *> cb_;
  };
};
template <class T>
struct Single {
  T *get() const { return cb_.load(); }
  std::atomic<T *> cb_;
};
using Callback = void(const Reset &);
static Hook<Callback> hook = {{&nothing<Reset>}};
static Single<Callback> single = {{&nothing<Reset>}};
static Single<Callback> flat = {nullptr};
static int seen = 0;
static void see(const Reset &r) { seen += r.n; }
int cpp_test_entry() {
  int before = hook.load() != nullptr;
  hook.load()(Reset{1});
  hook.store(&see);
  (*hook.load())(Reset{5});
  single.get()(Reset{2});
  return before + seen * 10 + (flat.get() == nullptr) * 100;
}
'''),
    ('constructed-first-member', 6113396, r'''
struct N {
  int n;
  N(int v) : n(v * 2) {}
  N() : n(9) {}
  N(const N &o) : n(o.n + 1) {}
};
struct H {
  union {
    N n;
    int i;
  };
  int t;
};
struct D {
  union {
    int i;
    N n = 5;
  };
  int t;
};
struct F {
  union {
    int *p;
    N n;
  };
  int t;
};
union V {
  N n;
  int i;
};
static int sum(H h) { return h.n.n * 10 + h.t; }
static F f = {{nullptr}, 4};
int cpp_test_entry() {
  H a{{3}, 1};
  H b{};
  D c{};
  D d{{7}, 2};
  V v{4};
  int r = a.n.n * 10 + a.t;
  r = r * 100 + b.n.n + b.t;
  r = r * 100 + c.n.n + d.i + d.t;
  return r * 10 + v.n.n + (f.p == nullptr) + f.t * 1000 + sum({{1}, 2}) * 7 + sum(H{{2}, 3});
}
'''),
    ('nested-unions', 128503128, r'''
struct N {
  int n;
  N(int v) : n(v * 2) {}
  N() : n(9) {}
  N(const N &o) : n(o.n + 1) {}
};
union V {
  int i;
  N n;
};
struct W {
  V v;
  int t;
};
struct D {
  union {
    int i;
    N n = 5;
  };
  int t;
};
int cpp_test_entry() {
  V v{.n = 4};
  W w{.v = {.n = 6}, .t = 3};
  W x{.t = 5};
  V y{.i = 8};
  D d{.t = 2};
  return v.n.n + w.v.n.n * 10 + w.t * 1000 + x.v.i * 10000 + x.t * 100000 + y.i * 1000000 + (d.n.n + d.t) * 10000000;
}
'''),
    ('arrays-of-unions', 91239725, r'''
#include <atomic>
static int made, gone;
struct N {
  int n;
  N(int v) : n(v) { ++made; }
  ~N() { ++gone; }
  N(const N &o) : n(o.n) { ++made; }
};
union P {
  int i;
  long l;
};
struct Q {
  P p;
  std::atomic<int> a;
};
struct T {
  union {
    int k;
    std::atomic<int> a;
  };
  int m;
  int s[2];
};
union Arr {
  int a[3];
  std::atomic<int> x;
};
template <class X>
struct Box {
  union {
    X plain;
    std::atomic<X> live;
  };
  X get() { return live.load(); }
};
static Box<int> zero = {}, one{{41}};
static T list[2] = {{{3}, 4, {5, 6}}, {{7}, 8}};
int cpp_test_entry() {
  Q q{{4}, {5}};
  T t{{6}, 7, {8, 9}};
  Arr a{{1, 2, 3}};
  Box<long> b = {{12L}};
  T *h = new T{{9}, 1};
  int r =
      q.p.i + q.a.load() * 10 + t.k * 100 + t.s[1] * 1000 + a.a[2] * 10000 + int(b.get()) * 100000 + h->k * 10000000;
  delete h;
  return r + one.get() + zero.get() + list[0].s[1] + list[1].m * 3;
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
