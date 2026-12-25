"""Variables that no code initializes, N4861 [dcl.constinit], [basic.start.static], [stmt.dcl].

The specifier stands anywhere among the others. The variable has static or
thread storage duration and a constant initializer, or none. A static object of
a block that has a constant initializer has its value before the block runs.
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
    ('first-look', 1148074926, r'''
''' + RECORDER + r'''
struct Limits {
  int low, high;
  constexpr Limits(int low, int high) : low(low), high(high) {}
  ~Limits() { printf("~Limits %d %d\n", low, high); }
};
constexpr int square(int n) { return n * n; }
constinit int counter = square(6);
extern constinit const char *name;
constinit const char *name = "first";
static constinit Limits limits{1, square(3)};
struct Settings { static constinit int level; int step = 2; };
constinit int Settings::level = 5;
int next() {
  static constinit Limits seen(square(2), 8);
  static constinit int calls;
  seen.low += ++calls;
  return seen.low * seen.high;
}
int cpp_test_entry() {
  name = name + 1;
  limits.high += counter;
  printf("%d %s %d %d\n", counter, name, limits.high, Settings::level);
  next();
  printf("%d\n", next());
  return recorded();
}
'''),
    ('static-member-in-closure', 7030812, r'''
#include <atomic>
struct G { static std::atomic<const int *> state; static bool on; static int n; static void set(const int *p);
  static int all(int k) { auto f = [&](int a) { return n * a + k + (on ? 1 : 0); }; auto g = [=] { return n + k; };
  auto h = [] { return n; }; return f(2) + g() * 100 + h() * 10000; } }; std::atomic<const int *> G::state{nullptr};
  bool G::on{false}; int G::n = 3;
void G::set(const int *p) { static bool once [[maybe_unused]] = [&]() { state.store(p, std::memory_order_release);
  on = true; return true; }(); }
int cpp_test_entry() { static int v = 7; G::set(&v); return *G::state.load() * 1000000 + G::all(5); }
'''),
    ('constinit', 6121156, r'''
#include <atomic>
static constinit std::atomic<bool> warn{false}; constinit int a = 5; constinit const char *name = "xy"; struct S {
  static constinit int k; }; constinit int S::k = 6; int cpp_test_entry() { static constinit int b = 4;
  warn.store(true); a++; b++; return a + b * 10 + warn.load() * 100 + name[1] * 1000 + S::k * 1000000; }
'''),
    ('constinit-tls', 9, r'''
extern thread_local constinit int t; thread_local constinit int t = 9; int cpp_test_entry() { return t; }
'''),
    ('constinit-classes', 114379510, r'''
#include <atomic>
#include <mutex>
#include <memory>
struct P { int a, b; constexpr P(int x) : a(x), b(x * 2) {} }; constinit P p{4}; static constinit P q = P(5);
  extern constinit int later; constinit std::mutex m; constinit std::unique_ptr<int> owner; struct K {
  static constinit P k; static constinit std::atomic<int> n; }; constinit P K::k{7}; std::atomic<int> K::n{8};
  int plain = 6; constinit int &r = plain; const constinit long big = 1L << 33; int later = 11;
int cpp_test_entry() { static constinit P s{2}; constinit static int z[2] = {1, 2};
  constinit thread_local int t = 3; std::lock_guard<std::mutex> g(m); owner.reset(new int(1)); r++; z[0] += t;
  s.a++;
  return p.b + q.b * 10 + K::k.b * 100 + K::n.load() * 1000 + plain * 10000 + s.a * 100000 + z[0] * 1000000 + later * 10000000 + *owner + (big > 5); }
'''),
    ('static-block-constant', 7021268, r'''
struct P { int v; constexpr P(int v) : v(v * 2) {} constexpr P() : v(9) {} }; struct D { int v;
  constexpr D(int v) : v(v) {} ~D(); }; int gone; D::~D() { gone += v; }
int f(int k) { static P a{4}; static constinit P b; static D d{5}; static P c(k); a.v += k; b.v++; d.v++;
  return a.v + b.v * 100 + c.v * 10000 + d.v * 1000000; }
inline int g() { static P s{3}; return ++s.v; }
template <class T> int h() { static constinit T t{7}; return t.v++; }
int cpp_test_entry() { f(1); return f(2) + g() + g() * 3 + h<P>() + h<P>() * 7 + h<D>(); }
'''),
    ('static-block-strings', 4136, r'''
#include <string>
#include <vector>
#include <atomic>
struct R { std::atomic<int> n{2}; const char *s = "abc"; constexpr R() {} }; struct L { static int k(int i) {
  static R r; static std::vector<int> v; static const std::string t("text"); v.push_back(i);
  return r.n.fetch_add(i) + v.size() * 10 + t.size() * 1000 + r.s[1]; } };
int cpp_test_entry() { L::k(1); L::k(5); return L::k(3); }
'''),
    ('static-block-switch', 1415, r'''
struct P { int v; constexpr P(int v) : v(v) {} }; int f(int k) { switch (k) { case 1: static P a{4}; return ++a.v;
  default: a.v += 10; return a.v; } } int cpp_test_entry() { return f(2) * 100 + f(1); }
'''),
    ('vec-in-class', 2, r'''
#include <vector>
struct L { static int k(int i) { static std::vector<int> v; v.push_back(i); return v.size(); } };
  int cpp_test_entry() { L::k(1); return L::k(1); }
'''),
    ('floating-point-atomics', 266, r'''
#include <atomic>
constinit std::atomic<double> a{2.5}; std::atomic<float> b(1.5f); extern int order; int cpp_test_entry() {
  return int(a.load() * 100 + b.load() * 10 + (a.is_lock_free() && std::atomic<double>::is_always_lock_free)); }
'''),
)
INVALID = (
    'int f();constinit int x=f();',
    'int f();static constinit int x=f();int g(){return x;}',
    'int f();extern constinit int x;int x=f();',
    'int g(){constinit int x=3;return x;}',
    'int f();int g(){static constinit int x=f();return x;}',
    'int g(int n){static constinit int x=n;return x;}',
    'constinit int f();',
    'constinit int f(){return 1;}',
    'constinit constexpr int x=3;',
    'constexpr constinit int x=3;',
    'constinit struct S{int a;};',
    'constinit typedef int T;',
    'constinit;',
    'typedef constinit int T;',
    'struct S{constinit int x;};',
    'int f();struct S{static constinit int x;};int S::x=f();',
    'struct S{constinit int f();};',
    'struct S{constinit};',
    'struct N{N();int a;};constinit N n;',
    'struct N{N();int a;};int g(){static constinit N n;return n.a;}',
    'struct N{constexpr N(int x):a(x){}int a;};int f();constinit N n(f());',
    'int a=1;constinit int b=a;',
    'int*f();constinit int&r=*f();',
    'int f();constinit int x=1,y=f();',
    'int f();constinit thread_local int t=f();',
    'int g(int constinit x);',
    'int f();struct A{int x;int y;};constinit A a={1,f()};',
)
GAPS = (
    ('constinit struct S{int a;}s={3};', 'cpp.unsupported.syntax'),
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
