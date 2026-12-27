"""Array members of temporaries and the members of an array element after `->`, N4659 [expr.ref], [conv.array].

The array of a temporary lives until the full-expression ends. A member template can use every array member.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY + '.globl strcpy\nstrcpy:\n  ud2\n.globl strlen\nstrlen:\n  ud2\n.globl strncpy\nstrncpy:\n  ud2\n'
PROGRAMS = (
    ('first-look', 364465397, r'''
#include <cstring>
#include <string>
#include <utility>
''' + RECORDER + r'''
struct Text { char data[12]; int n; };
Text text(const char *s) { Text t = {}; strncpy(t.data, s, 11); t.n = (int)strlen(s); return t; }
struct Maker { int calls = 0; Text name(int i) { ++calls; Text t = text("name-"); t.data[5] = char('0' + i); return t; } };
struct Matrix { int m[2][3]; };
Matrix matrix(int k) { return {{{k, k + 1, k + 2}, {k + 3, k + 4, k + 5}}}; }
struct Outer { Matrix inner; };
Outer outer(int k) { return {matrix(k)}; }
static int live;
struct Item { int v; Item(int v) : v(v) { ++live; } Item(const Item &o) : v(o.v) { ++live; } ~Item() { v = -1; --live; } };
struct Items { Item all[2]; const char *tag; };
Items items(int a, int b) { return {{a, b}, "tag"}; }
int kind(const char (&)[12]) { return 1; }
int kind(char (&&)[12]) { return 2; }
template <int N> int length(const char (&)[N]) { return N; }
template <class T> int first(T maker) { return maker(3).m[1][0] + *maker(4).m[0]; }
static int stored = matrix(7).m[1][2];
struct Holder { int k = matrix(1).m[0][1]; std::string s = text("holder").data; };
int sum(const int *p, const int *q) { return p[0] * 100 + q[2]; }
int cpp_test_entry() {
  Maker maker;
  printf("%s %s %d\n", text("one").data, maker.name(2).data, maker.calls);
  printf("%d %d\n", kind(text("x").data), length(text("y").data));
  printf("%d %d %d\n", matrix(1).m[1][1], outer(5).inner.m[1][0], first(matrix));
  printf("%d %d %d\n", sum(matrix(1).m[0], matrix(2).m[1]), stored, Holder().k);
  printf("%s %d %d", Holder().s.c_str(), items(3, 4).all[1].v, live);
  printf(" %d %s %d\n", items(5, 6).all->v, items(7, 8).tag, live);
  std::string joined = std::string(text("ab").data) + text("cd").data;
  for (int i = 0; i < 3; ++i) joined += maker.name(i).data[5];
  for (char c : text("loop").data) joined += c ? c : '.';
  printf("%s %zu\n", joined.c_str(), sizeof(text("z").data));
  const char *kept = joined.size() > 3 ? text("cond").data : "no";
  printf("%d %d\n", kept != nullptr, strcmp(text("a").data, text("b").data) < 0);
  if (text("test").data[0] == 't' && matrix(0).m[0][0] == 0) printf("yes\n");
  return recorded();
}
'''),
    ('arrow', 1017845338, r'''
''' + RECORDER + r'''
struct R { int v; int f() const { return v * 2; } int f() { return ++v; } };
struct K { R b[2]; const R c[2] = {{40}, {41}}; template <class T> int g(T x) { return b->v * 100 + b->f() * 10 + c->f() + x; }
  int plain() const { return b->f() + c->v; } };
template <class T> struct B { T a[2]; R b[3]; const T *k[2]; int g() { return a->v * 10 + b->v + b->f() + k[0]->v; }
  struct In { T t[1]; } in[2]; int h() { return in->t->v + (in + 1)->t->f(); } };
template <class T> int each(T &a) { R b[2] = {{7}, {8}}; int n = a->v + b->f(); for (auto *p = b; p != b + 2; ++p) n = n * 10 + p->v; return n; }
static R table[2][2] = {{{1}, {2}}, {{3}, {4}}};
int cpp_test_entry() {
  K k = {{{1}, {2}}}; B<R> b = {{{3}, {4}}, {{5}, {6}, {7}}, {table[0], table[1]}, {{{{8}}}, {{{9}}}}};
  R local[2] = {{10}, {20}}; R(&ref)[2] = local;
  printf("%d %d %d %d\n", k.g(5), k.plain(), b.g(), b.h());
  printf("%d %d %d %d\n", each(table[1]), ref->f(), (*table)->v, table[1]->f());
  local->v = 5; ++ref->v; (&local)[0]->v *= 2;
  printf("%d %d\n", local[0].v, k.b->v);
  return recorded();
}
'''),
    ('member-templates', 1793456395, r'''
#include <cstring>
''' + RECORDER + r'''
struct Point { int x, y; int sum() const { return x + y; } };
enum Color { Red, Green = 5 };
class Store {
  int numbers[4]; char name[8]; double grid[2][2]; Point points[2]; const char *words[2];
public:
  Store() : numbers{1, 2, 3, 4}, grid{{0.5, 1.5}, {2.5, 3.5}}, points{{1, 2}, {3, 4}}, words{"left", "right"} { strcpy(name, "store"); }
  template <class T> T at(T index) const { return T(numbers[index]) + index; }
  template <class T> void set(int index, T value) { numbers[index] = (int)value; name[index] = 'A' + (int)value; *numbers += 1; }
  template <class T> T total(T start);
  template <class T> int describe(T value) const;
  template <class T> int describe(T *value) const;
  template <class T, int N> int fill(T (&out)[N]) const { int n = 0; for (int i = 0; i < N; ++i) { out[i] = T(numbers[i % 4]); n += points[i % 2].sum(); } return n; }
  template <class F> int each(F f) const { int n = 0; for (const Point &p : points) n = n * 10 + f(p); for (int i = 0; i < 2; ++i) n += f(points[i]); return n; }
  template <class T> static int text(T value) { static const char table[3][4] = {"abc", "def", "ghi"}; char copy[4]; strcpy(copy, table[value]); return copy[1]; }
  template <class T> const char *word(T value) const { switch (value) { case 0: return words[0]; default: while (true) { if (value) break; } return words[1]; } }
  const char *text() const { return name; }
};
template <class U> U Store::total(U sum) { for (int i = 0; i < 4; ++i) sum += numbers[i]; for (auto &row : grid) for (double d : row) sum += (U)d; return sum + (U)points->sum(); }
template <class V> int Store::describe(V v) const { V copy = v; return copy.x * 100 + points[1].y; }
template <> int Store::describe(Color c) const { return c + numbers[0]; }
template <class V> int Store::describe(V *v) const { return v->y + (int)grid[1][0] + points->x; }
int cpp_test_entry() {
  Store s; Point p = {7, 8}; float out[3];
  printf("%d %ld %.1f %.2f\n", s.at(1), s.at(2L), s.total(0.5), (double)s.total(1.0f));
  s.set(2, 9.9); s.set(1, 3L);
  printf("%d %d %d %s\n", s.describe(p), s.describe(&p), s.describe(Green), s.text());
  printf("%d %g %g %g\n", s.fill(out), out[0], out[1], out[2]);
  printf("%d %d %d\n", s.each([](const Point &q) { return q.y; }), Store::text(1), Store::text('\2'));
  printf("%s %s %s\n", s.word(0), s.word(3), s.word(1L));
  return recorded();
}
'''),
)
INVALID = (
    'struct T{char d[8];};T make();int f(char(&)[8]);int g(){return f(make().d);}',
    'struct T{char d[8];~T();};T make();int f(char(&)[8]);int g(){return f(make().d);}',
    'int a[2];int g(){return a->v;}',
    'struct R{int v;};R a[2][2];int g(){return a->v;}',
    'struct R{int f();};struct T{R d[2];};int g(const T&t){return t.d->f();}',
    'struct K{int b[2];template<class T>int g(T x);};template<class T>int K::g(T x){return b[0];}template<class T>int K::g(T x){return b[1];}',
    'struct K{int b[2];template<class T>int g(T x){return b[0].c+x;}};int h(K&k){return k.g(1);}',
    'struct K{int b;template<class T>int g(T x);};template<class T>int K::g(T x){return missing;}',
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
