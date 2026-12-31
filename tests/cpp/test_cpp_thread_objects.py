"""thread_local objects that code initializes or destroys, N4659 [basic.stc.thread], [basic.start.dynamic],
[basic.start.term], [stmt.dcl]/4.

Each thread initializes its objects of a namespace before their first use, and those of a block when it reaches
them. The destructors run when the thread ends.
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
    ('members-named-after-their-definitions', 29860, r'''
int calls;
int next() { return ++calls * 20; }
struct P { int x; P(int x) : x(x) { ++calls; } ~P() { } };
struct S {
  static thread_local int a, b;
  static thread_local P p;
  static thread_local const int c;
  static int own() { return a + p.x; }
  struct In { static thread_local int z; };
};
thread_local int S::a = next();
thread_local P S::p(next());
thread_local const int S::c = next();
thread_local int S::b = 5;
thread_local int S::In::z = next();
template <class T> struct Q { static thread_local T v; static T get() { return v; } };
template <class T> thread_local T Q<T>::v = next();
static thread_local int hidden = next();
thread_local P whole{next()};
int cpp_test_entry() {
  S s;
  int first = S::a + s.p.x + S::p.x + S::b;
  int more = S::own() + S::c + S::In::z + s.c;
  int rest = Q<int>::v + Q<char>::get() + hidden + whole.x;
  return (first + more * 3 + rest * 5) * 10 + calls;
}
'''),
    ('first-look', 45112376, r'''
#include <string>
#include <thread>
''' + RECORDER + r'''
struct Trace {
  std::string name;
  explicit Trace(const char *name) : name(name) { printf("begin %s\n", name); }
  ~Trace() { printf("end %s\n", name.c_str()); }
};
int next() { static int number = 0; return ++number; }
static thread_local const int id = next();
static thread_local Trace trace("outer");
void work(const char *text) {
  thread_local Trace inner(text);
  inner.name += "!";
  printf("%d %s %s\n", id, trace.name.c_str(), inner.name.c_str());
}
int cpp_test_entry() {
  work("main");
  std::thread other([] {
    work("other");
    work("unused");
  });
  other.join();
  work("again");
  trace.name = "last";
  return recorded();
}
'''),
    ('class-namespace', 1272, r'''
#include <thread>
#include <vector>
int made, gone; struct T { int v; T() : v(5) { __atomic_fetch_add(&made, 1, __ATOMIC_SEQ_CST); } ~T() {
  __atomic_fetch_add(&gone, v, __ATOMIC_SEQ_CST); } }; thread_local T first;
  static thread_local std::vector<int> all; int use() { all.push_back(first.v++); return all.size(); }
  int cpp_test_entry() { int r = 0; std::thread t([&] { use(); r = use(); }); t.join(); int g = gone; use();
  return r + g * 10 + made * 100 + all.size() * 1000; }
'''),
    ('block', 253647, r'''
#include <thread>
int made, gone; struct T { int v; T(int v) : v(v) { __atomic_fetch_add(&made, 1, __ATOMIC_SEQ_CST); } ~T() {
  __atomic_fetch_add(&gone, v, __ATOMIC_SEQ_CST); } }; int start() { return 3; } int use() {
  thread_local T t(start()); static thread_local int n = start() * 2; return t.v++ * 10 + n++; }
  int cpp_test_entry() { int r = 0; std::thread t([&] { use(); r = use(); }); t.join(); int g = gone; int q = use();
  return r + q * 100 + g * 10000 + made * 100000; }
'''),
    ('shared-block', 9353723, r'''
#include <thread>
#include <string>
template<class T> T &slot(T v) { thread_local T t = v; return t; } inline std::string &name() {
  thread_local std::string s("abc"); return s; } struct K { static int &count() {
  static thread_local int n = name().size(); return n; } }; int cpp_test_entry() { slot(4) += 1;
  slot(std::string("x")) += "yz"; name() += "d"; K::count()++; int r = 0;
  std::thread t([&] { r = slot(7) * 100 + slot(std::string("pq")).size() * 10 + name().size() + K::count() * 1000; }); t.join(); return r + slot(0) * 10000 + slot(std::string()).size() * 100000 + (K::count() + name().size()) * 1000000; }
'''),
    ('throws', 63, r'''
#include <thread>
int tries; struct T { int v; T() { if (++tries < 3) throw tries; v = tries * 10; } }; int use() { thread_local T t;
  return t.v; } int cpp_test_entry() { int r = 0; for (int i = 0; i < 4; i++) try { r += use(); } catch (int k) {
  r += k; } return r; }
'''),
    ('order', 600140, r'''
#include <thread>
#include <string>
std::string trace; struct T { char c; T(char c) : c(c) { trace += c; } ~T() { trace += char(c - 32); } };
  static thread_local T a('a'); namespace n { thread_local T b('b'); namespace {
  thread_local int k = trace.size() * 10; } } static thread_local T *p = &a; int cpp_test_entry() {
  std::thread([] { n::b.c; p->c; }).join(); int r = 0;
  for (char c : trace) r = r * 7 + (c - 'A') % 32 + (c < 'a') * 3; return r + n::k + trace.size() * 100000; }
'''),
    ('uses-each-other', 36541, r'''
#include <memory>
struct Info { int d; std::shared_ptr<Info> up; }; static thread_local std::shared_ptr<Info> info = nullptr;
  thread_local int depth = 1; struct State { std::unique_ptr<int> v; int n = depth + 2; static State &get(); };
  thread_local State state; State &State::get() { return state; } int cpp_test_entry() {
  info = std::make_shared<Info>(Info{4, nullptr}); info = std::make_shared<Info>(Info{5, info});
  auto swapped = std::move(info); State::get().v.reset(new int(6));
  return swapped->d * 100 + swapped->up->d * 10 + (info == nullptr) + *state.v * 1000 + state.n * 10000; }
'''),
    ('addresses', 1181, r'''
struct T { int v = 4; ~T() {} }; thread_local T t; T *at = &t; T &ref = t; int f(const T &x) { return x.v; }
  decltype(t) other; int cpp_test_entry() { at->v = 7;
  return f(t) * 10 + ref.v + sizeof(t) + (&t == at) * 100 + (&other != &t) * 1000; }
'''),
    ('extern-order', 89, r'''
struct T { int v; T(); ~T(); }; extern thread_local T t; int early() { return t.v; } thread_local T t;
  T::T() : v(8) {} T::~T() {} int cpp_test_entry() { int r = early(); t.v++; return r * 10 + early(); }
'''),
    ('reference-and-array', 5566, r'''
int make() { return 3; } struct P { int a, b; }; int use() { thread_local P p{make(), 2};
  thread_local int a[3] = {1, make()}; thread_local P &r = p; r.a++; a[1]++; return p.a * 10 + a[1]; }
  static thread_local P whole = {make(), make() * 2}; static thread_local const int k = make();
  int cpp_test_entry() { use(); return use() * 100 + whole.a + whole.b * 10 + k; }
'''),
    ('jump', 64, r'''
struct T { int v; T(int v) : v(v) {} ~T() {} }; int use(int k) { switch (k) { case 1: { thread_local T t(k + 4);
  return t.v++; } case 2: { static thread_local T t{k}; return ++t.v; } } return 0; } int cpp_test_entry() { use(1);
  use(2); return use(1) * 10 + use(2); }
'''),
    ('constinit', 566, r'''
struct T { int v; constexpr T(int v) : v(v) {} }; constinit thread_local T a{4}; thread_local T b = 5;
  extern thread_local T c; int g() { return c.v; } thread_local T c{6}; int cpp_test_entry() { a.v++; b.v++;
  return a.v * 100 + b.v * 10 + g(); }
'''),
    ('scalars', 18107383, r'''
int count; int next() { return ++count; }
extern thread_local int a; struct S { static thread_local int m, n; static thread_local const char *text; static int sum(); };
static thread_local int d; int early() { return a + S::m + d; }
int S::sum() { return m * 10 + n; }
thread_local int a = next() + 1; thread_local int S::m = a + 5; thread_local int S::n{3}; thread_local const char *S::text = "xy" + (next() > 100);
static thread_local int e = next(); extern "C" thread_local int plain = 9; extern "C" int plain_twice() { return plain * 2; }
struct Inc; extern thread_local Inc inc; Inc *where() { return &inc; } struct Inc { int v = next(); }; thread_local Inc inc; extern thread_local int table[3]; int third() { return table[2]; } thread_local int table[3] = {1, next(), 7};
namespace { struct L { static thread_local int q; static int get() { return q; } }; thread_local int L::q = next(); }
int cpp_test_entry() { int x = early(); d = 4; return x + S::sum() * 100 + (S::text[0] == 'x') * 100000 + plain_twice() * 1000000 + (where()->v != 0) * 2 + third() * 10 + (e != 0) + (L::get() != 0); }
'''),
    ('class-arrays', 88124, r'''
int n; struct T { int v; T() : v(++n) {} ~T() { --n; } }; thread_local T a, b, c[2]; thread_local T d[2][2];
int cpp_test_entry() { return c[1].v + b.v * 10 + a.v * 100 + d[1][1].v * 1000 + n * 10000; }
'''),
    ('jump-past-block-object', 73, r'''
int made; struct T { int v; T() : v(7) { ++made; } }; int f(bool skip) { if (skip) goto done; { thread_local T t;
  t.v += 0; } done: return made; } int g(int n) { if (n) goto l; thread_local T t; return t.v; l: return 3; }
  int cpp_test_entry() { int before = f(true); return g(1) + g(0) * 10 + before; }
'''),
)
INVALID = (
    'struct T{T();};thread_local T t;static T t;',
    'struct T{T();};extern T t;thread_local T t;',
    'struct T{T();};extern thread_local T t;T t;',
    'struct T{T();};constinit thread_local T t;',
    'struct T{T();~T();};void f(){thread_local T t;static T u;constinit thread_local T v;}',
    'struct T{T(int);};thread_local T t;',
    'struct T{private:~T();};thread_local T t;',
    'struct T{T();};thread_local T t;constexpr T*p=&t;',
    'thread_local int n=1;template<int*>struct A{};A<&n>a;',
    'int f();constinit thread_local int a=f();',
    'struct T{thread_local T t;};',
    'int f();constexpr int g(){thread_local int a=f();return a;}',
    'struct T{T();int v;};void f(){goto l;T t;l:;}',
    'struct T{T();int v;};thread_local T t;auto l=[t]{return 1;};',
    'struct T{T();int v;};int f(){thread_local T t;return [t]{return t.v;}();}',
)
GAPS = (
    ('struct T{T();};inline thread_local T t;', 'cpp.unsupported.thread-local-objects'),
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
