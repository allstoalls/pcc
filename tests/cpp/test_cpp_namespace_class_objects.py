"""Namespace objects whose classes have constructors or destructors.

N4659 [basic.start.dynamic], [basic.start.term], [dcl.init]/16, [dcl.ambig.res].
A unit constructs its objects in their order before `main` and destroys them
in the opposite order when the program exits (`dynamic_initialization.py`).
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
    ('objects-are-initialized-in-their-order', 246065, '''
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct A {
  int v;
  A(int x) : v(x) { note(1 + x); }
  A(const A &other) : v(other.v + 100) { note(2); }
  ~A() { note(3); }
};
A a(1);
static A b = 2;
namespace inner { A c{3}; }
int k = a.v + 5;
const int z = k * 2;
const A d(z);
A e = d;
extern A f;
int early = f.v;
A f(9);
int cpp_test_entry() {
  note(k); note(z); note(early); note(b.v + inner::c.v); note(e.v); note(f.v);
  return trace;
}
'''),
    ('temporaries-end-with-each-initializer', 288706, '''
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct T { int v; T(int x) : v(x) { note(v); } ~T() { note(10 + v); } };
struct B { int v; B(const T &t, const T &u) : v(t.v * 10 + u.v) { note(v); } ~B() { note(4); } };
struct Pair { int a, b; };
struct Q { int a; Q() : a(7) {} };
static T make(int x) { return T(x); }
T one(1);
B b(one, T(2));
T t = make(5);
T u(make(6));
Q q;
static Q r = Q();
const Q s;
Pair p = {t.v, u.v};
int cpp_test_entry() {
  note(b.v); note(t.v); note(u.v); note(q.a + r.a + s.a); note(p.a); note(p.b);
  return trace;
}
'''),
    ('objects-are-destroyed-in-reverse-order-with-exit-handlers', 42, '''
#include <cstdlib>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
static void finish() { if (trace != 933084) _Exit(1); }
struct First { First() { std::atexit(finish); } };
First first;
static void between() { note(77); }
struct A {
  int v;
  A(int x) : v(x) { if (x == 2) std::atexit(between); }
  ~A() { note(v); }
};
A a(1), b(2), c(3);
int cpp_test_entry() {
  A local(4);
  note(5);
  return 42;
}
'''),
    ('library-objects', 481928, '''
#include <string>
#include <vector>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
std::vector<int> v = {1, 2, 3};
static const std::vector<int> w(4, 7);
std::string s = "abc";
int cpp_test_entry() {
  v.push_back(4);
  for (int x : v) note(x);
  for (int x : w) note(x);
  note((int)s.size()); note(s[2]);
  return trace;
}
'''),
    ('parenthesized-initializers', 978288, '''
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
enum Color { red = 3 };
struct Big;
union U;
enum Color paint(enum Color);
Big *look(struct Big *);
int pick(union U &);
struct S { int a; S(int x) : a(x) {} S(double, int y) : a(y) {} };
int g = 4;
S s1(static_cast<int>(2.5)), s2(sizeof(int)), s3(1.5, (int)3.5);
double v(1.5);
int n(3);
int m(g + 1);
int *p(&g);
int f(int(x));
int f(int x) { return x; }
bool b(!g);
int negative(-3);
char c('a');
int cpp_test_entry() {
  note(s1.a); note(s2.a); note(s3.a); note((int)(v * 2)); note(n); note(m); note(*p); note(f(1)); note(b);
  note(-negative); note(c);
  return trace;
}
'''),
    ('lists-of-objects-with-constructors', 147830, '''
#include <initializer_list>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct F {
  int (*p)(int);
  F(int (*q)(int)) : p(q) { note(1); }
  F(const F &other) : p(other.p) { note(2); }
  ~F() { note(3); }
};
struct P {
  const int first;
  F second;
  P(const int &a, const F &b) : first(a), second(b) {}
  P(const P &other) : first(other.first), second(other.second) {}
};
struct M {
  int s;
  M(std::initializer_list<P> list) : s(0) { for (const P &p : list) s = s * 10 + p.first + p.second.p(0); }
};
template <class T> static int g(int x) { return x + (int)sizeof(T); }
static int one(int) { return 1; }
M m = {{1, g<char>}, {2, g<int>}, {3, &g<double>}, {4, one}};
union Bits { double value; unsigned long long bits; };
static int bits(double x, double y) {
  Bits a{x}, b{y};
  int sum = 0;
  for (const Bits &u : {a, b}) sum = sum * 31 + (int)(u.bits >> 50);
  return sum;
}
int cpp_test_entry() {
  note(m.s);
  M local({{3, one}});
  note(local.s);
  note(bits(3, 4));
  return trace;
}
'''),
    ('default-initialized-objects', 4960, '''
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct A { A() {} int a; };
struct B { B() = default; int a; };
struct C { int a = 5; };
struct E { int a; ~E() {} };
A a;
B b;
C c;
const C d;
E e;
int cpp_test_entry() { note(a.a); note(b.a); note(c.a); note(d.a); note(e.a); return trace; }
'''),
]
INVALID = [
    ('struct S{S()=delete;int a;};S s;', 'cpp.use-of-deleted-function'),
    ('struct S{~S()=delete;int a;};S s;', 'cpp.invalid-destructor'),
    ('struct S{S(int){}};S s;', 'cpp.no-viable-overload'),
    ('struct S{explicit S(int){}};S s=1;', 'cpp.no-viable-overload'),
    ('class S{S(){}};S s;', 'cpp.member-access'),
]
# Valid C++17 that stays diagnosed.
GAPS = [
    ('struct S{int v;constexpr S(int x):v(x){}S(const S&o):v(o.v){}};S s(3);', 'cpp.unsupported.dynamic-initialization'),
    ('struct S{S();}s;', 'cpp.unsupported.syntax'),
    ('struct S{S();};S s[2];', 'cpp.unsupported.class-array-lifetime'),
    ('struct S{int a=1;};S s={};', 'cpp.unsupported.default-member-initializer-path'),
    ('struct S{S();};const S&s=S();', 'cpp.unsupported.references'),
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


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
