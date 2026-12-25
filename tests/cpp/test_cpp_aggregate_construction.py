"""Lists for aggregates whose members have constructors, and designated initializers.

N4659 [dcl.init.aggr], [class.copy.elision] and C++20 [dcl.init.aggr]/3.1.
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
    ('designated-initializers', 265408380, r'''
#include <string>
''' + RECORDER + r'''
struct P { int x, y = 7, z; };
struct Q { P p; const char *name; double d[2]; };
struct N { std::string s; int n = 3; std::string t; };
union U { int i; float f; };
struct H { U u; int k; };
struct E {};
struct C { E e; int v; };
int sum(P p) { return p.x + p.y * 10 + p.z * 100; }
int pick(P) { return 1; } int pick(U) { return 2; } int pick(C) { return 3; }
P make(int x) { return {.x = x, .z = x + 1}; }
template<class T> P generic(T v) { return P{.y = static_cast<int>(v)}; }
template<class T> struct Holder { T first; T second; static constexpr Holder of(T v) { return {.first = v, .second = v}; } };
struct R { int x, y, z; }; static R table[] = {{.x = 1}, {.y = 2, .z = 3}, {4, 5, 6}};
int tick; int next() { return ++tick; }
int cpp_test_entry() {
    P a{.x = 1}, b = {.x = 1, .y = 2, .z = 3}, c{.z{4}}, d = {.y = 5,};
    printf("%d %d %d %d\n", sum(a), sum(b), sum(c), sum(d));
    Q q = {.p = {.y = 1}, .d = {1.5, 2}};
    printf("%d %d %g %g\n", sum(q.p), q.name == nullptr, q.d[0], q.d[1]);
    N n{.s = "one", .t = "two"}, m{.t = "x"};
    printf("%s %d %s [%s] %s\n", n.s.c_str(), n.n, n.t.c_str(), m.s.c_str(), m.t.c_str());
    H h = {.u = {.f = 1.5f}, .k = 2};
    printf("%g %d %d\n", h.u.f, h.k, sum({.x = 3, .y = 4}));
    printf("%d %d %d\n", pick({.x = 1, .z = 2}), pick({.f = 2}), pick({.v = 1}));
    printf("%d %d %d\n", sum(make(5)), sum(generic(6.5)), Holder<int>::of(4).second);
    printf("%d %d %d\n", table[0].x + table[0].z, table[1].y * table[1].z, table[2].y);
    P o{.x = next(), .y = next(), .z = next()};
    printf("%d\n", sum(o));
    static const P s = {.x = 9}; P *heap = new P{.z = 8}; auto f = [](P p) { return sum(p); };
    printf("%d %d %d\n", sum(s), sum(*heap), f({.x = 2})); delete heap;
  return recorded();
}
'''),
    ('constructed-members', 1887513610, r'''
#include <string>
#include <vector>
#include <optional>
#include <utility>
''' + RECORDER + r'''
struct Loud {
    int id;
    Loud(int n) : id(n) { if (n == 13) throw n; printf("+%d ", n); }
    Loud(const Loud &o) : id(o.id + 100) { printf("c%d ", id); }
    Loud(Loud &&o) : id(o.id + 1000) { printf("m%d ", id); }
    ~Loud() { printf("-%d ", id); }
};
struct Pair { Loud a, b; };
struct Deep { int n; Pair p; const Loud last; int tail[3]; };
struct Named { std::string name; int count = 4; std::vector<int> items; const char *note = "none"; };
struct View { const std::string &s; const int k; Named n; };
struct Plain { int x; double y; };
struct Mixed { std::string s; Plain p; Plain q = {}; int m[2][2]; };
struct Later { std::string s = "later"; Loud l = 5; };
template<class T> struct Box { T value; std::string label; };
Pair make(int n) { return {n, n + 1}; }
Pair moved(Loud &x) { return Pair{std::move(x), x}; }
Loud either(int n) { return n ? Loud(1) : Loud(2); }
struct Kept { int a, b = a + 1; ~Kept() { printf("~%d ", a); } }; Kept keep(int n) { return {n}; }
struct Outer { Plain p; Pair q; };
int size(const Named &n) { return (int)n.name.size() + n.count + (int)n.items.size(); }
int by_value(Named n) { n.name += "!"; return size(n); }
int cpp_test_entry() {
    { Pair p{1, 2}; printf("| "); } printf("\n");
    { Deep d{3, {4, 5}, 6, {7, 8}}; printf("| %d %d %d ", d.p.b.id, d.last.id, d.tail[1] + d.tail[2]); } printf("\n");
    { Deep d = {3, 4, 5, 6, 7}; printf("| %d ", d.tail[0]); } printf("\n");
    { Pair p = make(20); Loud x(30); Pair q = moved(x); printf("| %d %d ", p.a.id, q.b.id); } printf("\n");
    { Kept k = keep(4), l{5, 6}; printf("| %d %d ", k.b, l.b); } printf("\n");
    { Loud l = either(1); Plain p{1, 2}; Outer o{p, {3, 4}}, q{p, make(5)}; printf("| %d %g %d ", l.id, o.p.y, q.q.b.id); } printf("\n");
    try { Pair p{11, 13}; printf("never"); } catch (int n) { printf("caught %d\n", n); }
    try { Deep d{1, {2, 3}, 13}; printf("never"); } catch (int n) { printf("caught %d\n", n); }
    Named n{"abc", 2, {1, 2, 3}}, m{"xy"}, e{};
    printf("%d %d %d %s\n", size(n), size(m), size(e), m.note);
    printf("%d %d %d\n", size({"temporary"}), by_value({"q", 1}), by_value(n));
    View v{n.name, 7, {"inner"}};
    printf("%s %d %s\n", v.s.c_str(), v.k, v.n.name.c_str());
    Mixed x{"s", {1, 2.5}, {}, {{1, 2}, {3}}}, y{"t", 3, 4.5};
    printf("%d %g %d %d %d %g\n", x.p.x, x.p.y, x.q.x, x.m[1][0], y.p.x, y.p.y);
    { Later l{}, k{"now"}; printf("%s %s ", l.s.c_str(), k.s.c_str()); } printf("\n");
    Box<std::string> b{"v", "l"}; Box<Box<int>> c{{1, "in"}, "out"};
    printf("%s%s %d %s %s\n", b.value.c_str(), b.label.c_str(), c.value.value, c.value.label.c_str(), c.label.c_str());
    Named one = n; one = {"one", 1}; Named two = Named{"two", 2, {5}};
    for (const Named &item : {two, Named{"three"}, one}) printf("%s %d %d;", item.name.c_str(), item.count, (int)item.items.size());
    Named *heap = new Named{"heap", 9, {1}}; printf("%d\n", size(*heap)); delete heap;
    std::optional<Named> maybe = Named{"maybe"}; maybe->count++; printf("%s %d\n", maybe->name.c_str(), maybe->count);
    static Named once{"static", 6}; printf("%s %d\n", once.name.c_str(), once.count);
    n = {"assigned", 3}; m = n; printf("%s %s %d\n", n.name.c_str(), m.name.c_str(), (int)n.items.size());
    auto f = [](std::string s) { return Named{std::move(s), 1}; }; printf("%s\n", f("lambda").name.c_str());
    printf("%d\n", size(n.count ? Named{"yes"} : Named{"nope"}));
  return recorded();
}
'''),
    ('constructed-elements-of-values', 202481, r'''
struct V { const char *p; unsigned long n; constexpr V(const char *s) : p(s), n(3) {} constexpr V(const char *s, int k) : p(s), n(k) {} constexpr V() : p("z"), n(7) {} V(const V &) = default; }; struct S { V v; int n; V w; int m[2]; }; template <class T, unsigned long N> struct A { T e[N]; constexpr const T &operator[](unsigned long i) const { return e[i]; } };
constexpr S one(int k) { return {{"abc", k}, 3}; } S two() { return {"q", 4, {}, {5}}; } S three() { S s = {{"rr", 2}, 3, {"t"}, {1, 2}}; return s; } constexpr A<V, 3> four() { return {{"ab", {"cd", 9}}}; } struct N { S s; V x; }; constexpr N five() { return {{{"n", 1}, 2, "k", {3}}, {}}; } constexpr S made = one(5); static_assert(made.v.n == 5 && made.w.n == 7 && made.m[1] == 0, ""); constexpr auto arr = four(); static_assert(arr[1].n == 9 && arr[2].n == 7, ""); static const S st{{"abc", 4}, 3};
int val(const S &s) { return int(s.v.n) + s.n * 10 + int(s.w.n) * 100 + s.m[0] * 1000 + s.m[1] * 10000 + s.v.p[0] + s.w.p[0]; } int cpp_test_entry() { static const S local{{"ab", 6}, 3}; N n = five(); return val(one(2)) + val(two()) * 3 + val(three()) * 7 + int(four()[0].n) + int(four()[2].n) * 11 + val(n.s) + int(n.x.n) + val(st) * 13 + val(local) * 17 + val({{"arg", 8}, 1, {"b", 2}}); }
'''),
    ('braces-in-order', 12069, r'''
int order = 0; struct R { int v; R(int a) : v(order = order * 10 + a) {} }; struct T3 { R a; int b; R c; }; T3 make() { return {{1}, order += 1, {3}}; } int cpp_test_entry() { T3 t = make(); int first = t.a.v * 10000 + t.b * 1000 + t.c.v; order = 0; T3 u{{4}, 5, {6}}; return first + u.c.v; }
'''),
    ('initializers-that-name-members', 6412, r'''
struct S { int a = 1, b = a; };
S one() { return S{2}; }
S none() { return S{}; }
S two() { return {3, 4}; }
struct T { S s = {5}; int c = s.b + 1; };
T deep() { return T{}; }
int cpp_test_entry() { return one().b + none().b * 10 + two().b * 100 + deep().c * 1000; }
'''),
)
INVALID = (
    'struct P { int x, y; }; P p{.y = 1, .x = 2};',
    'struct P { int x, y; }; P p{.x = 1, .x = 2};',
    'struct P { int x, y; }; P p{.z = 1};',
    'struct P { int x, y; }; P p{.x = 1, 2};',
    'struct P { P(int); int x; }; P p{.x = 1};',
    'int n{.x = 1};',
    'union U { int i; float f; }; U u{.i = 1, .f = 2};',
    'struct P { int x; }; P p{.x = 1.5};',
    'struct S { S(int); S(const S &); }; struct P { S a; }; void f() { P p{1, 2}; }',
    'struct S { S(int); S(const S &); }; struct P { S a, b; }; void f() { P p{1}; }',
    'struct S { explicit S(int); S(const S &); }; struct P { S a; }; void f() { P p{1}; }',
    'struct S { S(int); ~S(); }; struct P { S a; int n; }; void f() { P p{1, "x"}; }',
)
GAPS = (
    ('struct P { union { int i; float f; }; int n; }; P p{.i = 1, .n = 2};', 'cpp.unsupported.designators'),
    ('struct S { ~S(); }; struct P { const S &s; }; S make(); void f() { P p{make()}; }', 'cpp.unsupported.references'),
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
