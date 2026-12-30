"""Anonymous structures in a class, a GNU extension with the rules of [class.union.anon].

`struct { T a; U b; };` declares its members in the scope of the class. RE2 and
vector types keep them in anonymous unions. The expected values come from the
reference compiler.
"""
import subprocess

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE, REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('unions-and-constructors', 9257272, r'''
struct Node {
  unsigned char op;
  union {
    Node **many;
    Node *one;
  };
  union {
    struct { int max; int min; };
    struct { int cap; long *name; };
    struct { int count; struct { short low, high; }; };
    int rune;
    void *all[2];
  };
  Node() : op(1), one(nullptr), all{} {}
  Node(int a, int b) : op(2), many(nullptr), max(a), min(b) {}
  int width() const { return max - min; }
};
struct Plain { int a; struct { int b; union { int c; char d; }; }; };
struct Pair {
  struct { int first; const char *second; int third; };
  Pair(int a) : third(a), first(a + 1) { second = "xyz"; }
};
class Hidden {
  struct { int secret; };
 public:
  Hidden() : secret(4) {}
  int seen() const { return secret; }
};
struct Derived : Plain { int e; };
int cpp_test_entry() {
  Node n;
  n.max = 9; n.min = 4;
  int r = n.width() + (n.rune == 9) * 10 + (n.cap == 9) * 100;
  long value = 6;
  n.name = &value;
  r += *n.name * 1000;
  n.count = 1; n.low = 2; n.high = 3;
  r += (n.low + n.high) * 10000;
  Plain p = {1, {2, {3}}}, q = {4, 5, 6}, copy = p;
  static Plain fixed = {1, {2, {3}}};
  copy.d = 1;
  r += (p.a + p.b + p.c + p.d + copy.c + fixed.b) * 100000;
  r ^= (q.b * q.c) << 3;
  Pair pair(7);
  Node m(30, 10);
  Hidden hidden;
  Derived derived;
  derived.b = 11;
  r += (pair.first + pair.third + pair.second[1] + m.width() + hidden.seen() + derived.b) * 7;
  int *inside = &p.c;
  *inside = 8;
  return r + (int)sizeof(Node) + ((char *)&n.name - (char *)&n.max) + p.c * 1000003 + __builtin_offsetof(Plain, c);
}
'''),
    ('copies-aggregates-and-templates', 1852380, r'''
#include <string>
struct Bits {
  union {
    unsigned long word;
    struct { unsigned low : 4, mid : 12; unsigned short high; char tail[2]; };
  };
};
struct Mixed {
  std::string name;
  struct { int x, y; union { float f; unsigned bits; }; };
  int z = 9;
  Mixed(const char *n) : name(n), x(1), bits(0x3f800000u) { y = x + 1; }
  Mixed(int a) : name("n"), y(a), x(a * 2), f(1.5f), z(a + 1) {}
};
struct Defaulted {
  union {
    int plain = 3;
    struct { char a, b; } named;
    struct { short p, q; };
  };
};
template <class T> struct Vec {
  union { struct { T x, y, z; }; T at[3]; };
  Vec(T a, T b, T c) : x(a), y(b), z(c) {}
  T dot(const Vec &o) const { return x * o.x + y * o.y + z * o.z; }
};
struct Color { union { struct { unsigned char r, g, b, a; }; unsigned value; }; };
struct Hold { struct { int one, two; }; int three; };
constexpr Hold table = {{1, 2}, 3};
struct Fixed {
  struct { int one; int two; };
  constexpr Fixed(int v) : one(v), two(v + 1) {}
  constexpr int sum() const { return one + two; }
};
Fixed global(4);
int take(Hold h) { return h.one * 100 + h.two * 10 + h.three; }
Hold make(int v) { Hold h; h.one = v; h.two = v + 1; h.three = v + 2; return h; }
int cpp_test_entry() {
  Bits b; b.word = 0; b.low = 5; b.mid = 7; b.high = 2; b.tail[1] = 1;
  int r = (int)(b.word % 1000003);
  Mixed m("long enough to need the heap for this"), n(4), copy(m), moved(static_cast<Mixed &&>(n));
  copy = moved; moved = m;
  r += m.x + m.y * 2 + (int)m.f * 4 + m.z * 8 + (int)copy.name.size() * 100 + copy.x * 1000 + copy.y * 3000 + (moved.bits == 0x3f800000u) * 70000 + (int)moved.name.size();
  Defaulted d; Defaulted e = d; e.q = 1;
  r += d.plain * 100000 + (e.plain == 65539) * 1000000;
  Vec<int> v(1, 2, 3), w(v); w.at[1] = 10;
  r += v.dot(w) * 11;
  const Vec<double> c(0.5, 1, 2);
  r += (int)(c.at[0] * 2 + c.z);
  Color color = {{{1, 2, 3, 4}}};
  r += color.value % 1009;
  Hold h = make(5), *p = &h;
  auto read = [&h](int k) { return h.two * k; };
  r += take(h) + p->one + read(3) + table.two + take(table) + global.sum();
  Hold list[2] = {{{7, 8}, 9}};
  r += list[0].two + list[1].three + sizeof(Bits) + alignof(Vec<double>);
  Hold zero = Hold();
  return r + zero.one + zero.two;
}
'''),
)
INVALID = (
    ('struct S{struct{int a;};int a;};', 'cpp.redeclaration'),
    ('struct S{struct{int a;};struct{int a;};};', 'cpp.redeclaration'),
    ('struct S{struct{int S;};};', 'cpp.class-name-member'),
    ('struct S{struct{int a;private:int b;};};', 'cpp.invalid-anonymous-union'),
    ('struct S{class{int a;};};', 'cpp.invalid-anonymous-union'),
    ('struct S{struct{int a;};S():a(1),a(2){}};', 'cpp.duplicate-member-initializer'),
    ('struct S{union{struct{int a;int b;};int c;};S():a(1),c(2){}};', 'cpp.duplicate-member-initializer'),
    ('struct S{union{struct{int a;int b;};struct{int c;int d;};};S():a(1),c(2){}};', 'cpp.duplicate-member-initializer'),
    ('struct S{struct{union{int a;int b;};int c;};S():a(1),b(2){}};', 'cpp.duplicate-member-initializer'),
    ('struct S{struct{int a;};};int f(S s){auto[x]=s;return x;}', 'cpp.invalid-structured-binding'),
    ('struct S{struct{int a;};};int f(const S&s){s.a=1;return 0;}', 'cpp.const-assignment'),
    ('class S{struct{int a;};};int f(S s){return s.a;}', 'cpp.member-access'),
)
GAPS = (
    ('struct S{struct{const int a;};};', 'cpp.unsupported.classes'),
    ('struct S{struct{int&a;};};', 'cpp.unsupported.classes'),
    ('struct T{~T();};struct S{struct{T a;};};', 'cpp.unsupported.classes'),
    ('struct S{struct{int a=1;int b=2;};};', 'cpp.unsupported.classes'),
    ('struct S{union{struct{int a=1;int b=2;};int c;};};', 'cpp.unsupported.classes'),
    ('struct S{struct{};};', 'cpp.unsupported.classes'),
    ('struct S{const struct{int a;};};', 'cpp.unsupported.classes'),
    ('struct S{struct{int a,b;};constexpr S():a(1){}};', 'cpp.unsupported.classes'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp', cpp_args=['-std=c++17'])),)


def parse(source, target='arm64-apple-darwin'):
    return CppParser(target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.parametrize('target', ['x86_64-unknown-linux-gnu', 'aarch64-unknown-linux-gnu'])
def test_programs_have_a_linux_form(name, expected, source, target):
    assert parse(source, target).ext


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(TRAPPING_LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(TRAPPING_LIBRARY,))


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
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code


@pytest.mark.parametrize('source,code', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, code, tmp_path):
    # Without the option that makes the extension itself an error.
    path = tmp_path / 'unit.cpp'
    path.write_text(source)
    run = subprocess.run([REFERENCE, '-std=c++17', '-fsyntax-only', str(path)], capture_output=True, text=True, timeout=120)
    rejected, message = run.returncode != 0, run.stderr
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code
