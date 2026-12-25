"""std::function from the owned <functional>, for up to five parameters.

N4659 [func.wrap.func], [func.wrap.badcall]. An object keeps a copy of its
target on the heap and calls it through one function per target type. The
reference compiles the same programs against its own header.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY as LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = [
    ('targets-copies-and-comparisons', 887868, '''
#include <functional>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
static int twice(int x) { return x * 2; }
template <class T> static int add(int x) { return x + (int)sizeof(T); }
int cpp_test_entry() {
  std::function<int(int)> f = twice, e;
  int k = 5;
  std::function<int(int)> h = [k](int x) { return x * k; };
  std::function<int(int)> c(h);
  note(f(3)); note(h(3)); note(c(4)); note((bool)e); note((bool)f);
  e = f;
  f = h;
  note(e(3)); note(f(3));
  f = nullptr;
  note(f == nullptr); note(h != nullptr); note(nullptr == h);
  h = add<char>;
  note(h(1));
  std::function<int(int)> m(std::move(c));
  note(m(2));
  std::swap(m, h);
  note(m(1)); note(h(1));
  c = std::move(h);
  note(c(6));
  h.swap(c);
  note(h(7));
  return trace;
}
'''),
    ('each-number-of-parameters', 295915, '''
#include <functional>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct Big { long a, b, c; };
static int none() { return 7; }
static void one(int x) { note(x); }
static long two(int x, double y) { return x + (long)y; }
static Big four(long a, long b, long c, short d) { Big r = {a, b, c + d}; return r; }
static int five(int a, int &b, const int &c, int *d, char e) { b++; return a + b + c + *d + e; }
int cpp_test_entry() {
  std::function<int()> f0 = none;
  std::function<void(int)> f1 = one;
  std::function<long(int, double)> f2 = two;
  std::function<int(int, int, int)> f3 = [](int a, int b, int c) { return a * 100 + b * 10 + c; };
  std::function<Big(long, long, long, short)> f4 = four;
  std::function<int(int, int &, const int &, int *, char)> f5 = &five;
  note(f0());
  f1(3);
  note((int)f2(4, 2.5));
  note(f3(1, 2, 3));
  Big r = f4(1, 2, 3, 4);
  note((int)(r.a + r.b * 10 + r.c * 100));
  int x = 1, y = 5;
  note(f5(1, x, 2, &y, 'a'));
  note(x);
  return trace;
}
'''),
    ('targets-with-state', 245501, '''
#include <functional>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct Add {
  static int live;
  int n;
  Add(int k) : n(k) { live++; }
  Add(const Add &other) : n(other.n) { live++; }
  ~Add() { live--; }
  int operator()(int a) const { return n + a; }
};
int Add::live;
int cpp_test_entry() {
  {
    std::function<int(int)> h = Add(5000);
    note(h(3)); note(Add::live);
    std::function<int(int)> c = h;
    note(Add::live);
    h = nullptr;
    note(Add::live); note(c(4));
    Add named(6);
    h = named;
    note(h(1));
    c = Add(70);
    note(Add::live); note(c(1));
  }
  note(Add::live);
  int t = 0;
  std::function<void(int)> sum = [&t](int x) { t += x; };
  sum(3);
  sum(4);
  note(t);
  return trace;
}
'''),
    ('calls-without-a-target', 161, '''
#include <functional>
#include <exception>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
int cpp_test_entry() {
  int (*null)(int) = nullptr;
  std::function<int(int)> empty, zero = null;
  note((bool)zero);
  try { empty(1); } catch (const std::bad_function_call &) { note(5); }
  try { zero(1); } catch (const std::exception &) { note(6); }
  return trace;
}
'''),
    ('members-pairs-and-namespace-objects', 840197, '''
#include <functional>
#include <utility>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct Object { int k; };
struct Array;
typedef std::function<Object *(Array *, unsigned char)> Function;
template <class T> static Object *make(Array *, unsigned char extra) {
  static Object result;
  result.k = (int)sizeof(T) + extra;
  return &result;
}
struct Entry { int key; Function call; Entry(const int &k, const Function &f) : key(k), call(f) {} };
Function global = make<int>;
int cpp_test_entry() {
  Function a = make<short>;
  Entry p(3, make<long>);
  Entry q = {4, make<char>};
  Entry r(q);
  const Function &s = p.call;
  std::pair<const int, Function> pair(8, make<double>);
  note(a(nullptr, 3)->k); note(p.call(nullptr, 0)->k); note(r.call(nullptr, 9)->k); note(s(nullptr, 1)->k);
  note(global(nullptr, 1)->k); note(pair.second(nullptr, 2)->k);
  return trace;
}
'''),
    ('references-and-casts-of-function-pointers', 98927, '''
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
static int twice(int x) { return x * 2; }
typedef int (*P)(int);
static int use(const P &p, P &&q, int k) { return p(k) + q(k) + (*p)(k); }
template <class F> static int call(const F &f, int k) { return f(k); }
template <class F> static int stored(void *s, int k) { return (*static_cast<F *>(s))(k); }
struct W { int k; int operator()(int x) const { return x + k; } };
int cpp_test_entry() {
  P a = twice;
  P &b = a;
  const P &c = a;
  P *d = &a;
  void *v = &a;
  const void *cv = &a;
  W w = {3};
  note(b(1)); note(c(2)); note((*d)(3)); note((*b)(4)); note((*c)(5)); note(use(a, &twice, 3)); note(call(a, 2));
  note((*static_cast<P *>(v))(6)); note((**static_cast<const P *>(cv))(7)); note(stored<P>(v, 8)); note(stored<W>(&w, 9));
  return trace;
}
'''),
    ('static-hook', 24, r'''
#include <functional>
#include <string>
#include <unordered_set>
struct A { static A &instance(); static std::function<void(const std::string &)> &hook();
  static std::unordered_set<std::string> &keys();
  static void set(std::function<void(const std::string &)> &&h, const std::unordered_set<std::string> &k) {
  hook() = std::move(h); auto &m = keys(); for (auto &x : k) { m.insert(x); } } };
  std::function<void(const std::string &)> &A::hook() { static std::function<void(const std::string &)> h; return h;
  } std::unordered_set<std::string> &A::keys() { static std::unordered_set<std::string> k; return k; }
int cpp_test_entry() { int n = 0; A::set([&](const std::string &s) { n = s.size(); }, {"a", "b"});
  A::hook()("abcd"); return n + A::keys().size() * 10; }
'''),
]
INVALID = [
    ('#include <functional>\nint main(){std::function<int(int)> f=3;return 0;}', 'cpp.no-viable-overload'),
    ('#include <functional>\nint main(){const std::function<int(int)> f;f=nullptr;return 0;}', 'cpp.no-viable-overload'),
    ('#include <functional>\nint main(){std::function<int(int)> f;return f(1,2);}', 'cpp.no-viable-overload'),
]


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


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


@pytest.mark.parametrize('source,code', INVALID)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source', [source for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected, message
