"""Static arrays of classes with constructors or destructors, N4659 [basic.start.static], [dcl.init.aggr].

A constant evaluation gives the array its values where [expr.const] permits. Code constructs any other
array before main, or with the first use of a local one, and exit destroys its elements in reverse.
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
    ('first-look', 349791996, r'''
#include <string_view>
#include <utility>
''' + RECORDER + r'''
enum class Action { Alloc, Free, Map };
constexpr Action parse(std::string_view name) {
  constexpr std::pair<std::string_view, Action> table[] = {
    {"alloc", Action::Alloc}, {"free", Action::Free}, {"map", Action::Map},
  };
  for (const auto &[key, value] : table)
    if (key == name) return value;
  return Action::Alloc;
}
static_assert(parse("map") == Action::Map);
struct Port {
  int number;
  Port(int n) : number(n) { printf("open %d\n", n); }
  ~Port() { number = 0; }
};
static Port ports[] = {80, Port(443)};
struct Limits {
  static constexpr int sizes[] = {8, 16, 32};
  static const Port reserved[2];
};
const Port Limits::reserved[2] = {1, 2};
int cpp_test_entry() {
  printf("%d %d\n", int(parse("free")), ports[1].number);
  for (int size : Limits::sizes) printf("%d ", size);
  printf("%d\n", Limits::reserved[1].number);
  return recorded();
}
'''),
    ('local-static-dynamic', 33737, r'''
int made, gone; struct S { int v; S(int x) : v(x) { ++made; } ~S() { ++gone; } }; int f(int k) {
  static S a[] = {S(1), S(k), 7}; return a[1].v * 10 + a[2].v; } int cpp_test_entry() {
  return f(3) * 100 + f(5) + made * 10000 + gone; }
'''),
    ('local-static-constexpr', 98109, r'''
#include <utility>
#include <string_view>
enum class E { A, B, C }; const char *name(E e) {
  static constexpr std::pair<std::string_view, E> t[] = {{"alpha", E::A}, {"beta", E::B}, {"gamma", E::C}};
  for (const auto &p : t) if (p.second == e) return p.first.data(); return "?"; } int cpp_test_entry() {
  return name(E::B)[0] * 1000 + name(E::C)[2]; }
'''),
    ('block-constexpr', 5122, r'''
#include <utility>
#include <string_view>
int f(int i) { constexpr std::pair<std::string_view, int> t[] = {{"alpha", 1}, {"be", 2}};
  static_assert(t[1].second == 2); static_assert(sizeof(t) / sizeof(t[0]) == 2);
  return t[i].first.size() * 10 + t[i].second; } int cpp_test_entry() { return f(0) * 100 + f(1); }
'''),
    ('namespace-constexpr', 329079, r'''
struct P { int a, b; constexpr P(int x) : a(x), b(x * x) {} constexpr P(int x, int y) : a(x), b(y) {}
  constexpr int sum() const { return a + b; } }; constexpr P t[] = {1, P(3), {4, 5}};
  static_assert(t[1].b == 9 && t[2].sum() == 9); namespace n { static constexpr P g[2][2] = {{1, 2}, {{3, 3}, 4}};
  const P k[3] = {5, 6, 7}; } int cpp_test_entry() { int s = 0; for (auto &p : t) s = s * 10 + p.sum();
  return s * 1000 + n::g[1][0].b * 10 + n::k[2].b; }
'''),
    ('constant-initialization-first', 86, r'''
struct S { int v; constexpr S(int x) : v(x) {} constexpr S() : v(2) {} }; extern S a[3];
  int early = a[1].v + a[2].v; S a[3] = {5, 6}; int cpp_test_entry() { a[0].v++; return early * 10 + a[0].v; }
'''),
    ('static-member', 12853, r'''
#include <string_view>
struct T { int x; constexpr T(int k) : x(k) {} }; struct H { static constexpr T t[] = {1, 2, 3};
  static const std::string_view names[2]; static T m[2]; }; const std::string_view H::names[2] = {"one", "three"};
  T H::m[2] = {7, 8}; int cpp_test_entry() { H::m[0].x += 1;
  return H::t[2].x + H::names[1].size() * 10 + H::m[0].x * 100 + sizeof(H::t) * 1000; }
'''),
    ('inline-and-template', 845, r'''
struct T { int x; constexpr T(int k) : x(k) {} }; inline constexpr T shared[] = {4, 5};
  template<class U> int g(int i) { static constexpr T t[] = {1, sizeof(U)}; return t[i].x; }
  template<class U> struct C { static constexpr T t[] = {T(sizeof(U)), 9}; }; int cpp_test_entry() {
  return shared[1].x + g<int>(1) * 10 + C<double>::t[0].x * 100; }
'''),
    ('default-constructed-constants', 4434, r'''
struct S { int v; constexpr S() : v(4) {} }; struct D { int k = 3; }; constexpr S a[2]; constexpr D d[2] = {};
  struct H { static constexpr S t[3]; }; static_assert(a[1].v == 4); int cpp_test_entry() { static constexpr S l[2];
  return a[0].v + d[1].k * 10 + H::t[2].v * 100 + l[1].v * 1000; }
'''),
    ('inline-arrays', 8632, r'''
struct S { int v; constexpr S(int x) : v(x) {} }; inline const S a[] = {1, 2};
  inline constexpr S b[2][2] = {{1, 2}, {3, 4}}; inline constexpr int c[] = {5, 6}; const S &get() { return a[1]; }
  int cpp_test_entry() { return get().v + b[1][0].v * 10 + c[1] * 100 + sizeof(a) * 1000; }
'''),
    ('namespace-dynamic', 14973, r'''
int order; struct S { int v; S() : v(++order) {} S(int x) : v(x * 100 + ++order) {} }; S a[3];
  S b[] = {4, S(5), S()}; static S c[4] = {9}; struct D { int k = 3; }; D d[2]; D e[2] = {{1}}; int before = order;
  int cpp_test_entry() {
  return a[2].v + b[0].v * 10 + b[2].v + c[0].v + c[3].v * 1000 + d[1].k + e[0].k + e[1].k + before; }
'''),
    ('strings', 38384, r'''
#include <string>
static const std::string words[] = {"zero", "a rather long word that needs the heap", "two"}; std::string plain[2];
  int cpp_test_entry() { plain[1] = words[1];
  return words[0].size() + words[1].size() * 10 + plain[1].size() * 1000 + plain[0].size(); }
'''),
    ('member-tables', 341262, r'''
struct H { static constexpr int t[] = {1, 2, 3}; static constexpr double d[2] = {0.5};
  static constexpr char s[] = "abc"; static constexpr const char *names[] = {"x", "yz"};
  static constexpr int g[2][2] = {{1, 2}, {3, 4}}; static_assert(t[2] == 3); static constexpr int last = t[2];
  enum { N = sizeof(t) / sizeof(t[0]) }; int buf[N]; }; constexpr int H::t[]; int cpp_test_entry() { int s = 0;
  for (int v : H::t) s = s * 10 + v; const int *p = H::t;
  return s + H::d[0] * 2000 + sizeof(H::s) * 10000 + H::names[1][1] + H::g[1][0] * 100000 + sizeof(H) + p[1] + H::last; }
'''),
    ('class-member-tables', 1263, r'''
struct T { int x; constexpr T(int k) : x(k) {} constexpr bool operator==(const T &o) const { return x == o.x; } };
  class H { static constexpr T a[2][2] = {{1, 2}, {3, 4}}; static T b[]; static const T c[3];
  public: static int sum() { int s = 0; for (auto &r : a) for (auto &v : r) s = s * 10 + v.x;
  return s + b[1].x + c[2].x; } }; T H::b[] = {10, 20}; const T H::c[] = {7, 8, 9}; int cpp_test_entry() {
  return H::sum(); }
'''),
    ('template-member-tables', 9118, r'''
struct T { int x; constexpr T(int k) : x(k) {} }; template<class U> struct C {
  static constexpr int t[] = {int(sizeof(U)), 2}; static constexpr T c[] = {T(sizeof(U)), T(3)}; static int sum() {
  int s = 0; for (auto &v : c) s = s * 10 + v.x; return s + t[0]; } }; int cpp_test_entry() {
  return C<char>::sum() + C<double>::sum() * 100 + C<int>::t[0]; }
'''),
    ('destruction-order', 4324, r'''
int log_; struct S { int v; S(int x) : v(x) {} ~S() { log_ = log_ * 10 + v; } }; struct Check { ~Check() {} } ;
  S a[3] = {1, 2, 3}; void f() { { S l[2][2] = {{1, 2}, {3, 4}}; } } int cpp_test_entry() { f();
  return log_ + a[2].v; }
'''),
    ('extern-and-static', 614, r'''
struct S { int v; S(int x) : v(x) {} }; extern S a[]; extern const S k[2]; int early() { return a[1].v + k[1].v; }
  S a[] = {1, 2}; const S k[2] = {3, 4}; static S z[2][3] = {{1, 2, 3}, {4, 5, 6}}; int cpp_test_entry() {
  return early() * 100 + z[1][2].v + sizeof(a); }
'''),
    ('thread', 6056, r'''
struct S { int v; S(int x) : v(x) {} ~S() {} }; static thread_local S a[2] = {1, 2}; int f() {
  static thread_local S b[] = {3, a[1].v}; return b[1].v++ * 10 + b[0].v; } int cpp_test_entry() { a[0].v += 5;
  return a[0].v * 1000 + f() + f(); }
'''),
    ('aggregates-with-strings', 45423, r'''
#include <string>
#include <vector>
struct Row { std::string name; std::vector<int> v; int k = 4; };
  static const Row rows[] = {{"one", {1, 2}, 3}, {"two", {5}}, {}}; int cpp_test_entry() {
  return rows[0].name.size() + rows[0].v[1] * 10 + rows[1].k * 100 + rows[1].v[0] * 1000 + rows[2].v.size() + rows[2].k * 10000; }
'''),
    ('function-pointer-members', 1363, r'''
struct Op { const char *n; int (*f)(int); constexpr Op(const char *a, int (*g)(int)) : n(a), f(g) {} };
  int inc(int v) { return v + 1; } int dbl(int v) { return v * 2; }
  static constexpr Op ops[] = {{"inc", inc}, {"dbl", &dbl}}; int cpp_test_entry() { int v = 5;
  for (const Op &o : ops) v = o.f(v) * 10 + o.n[0] - 'a'; return v; }
'''),
    ('unknown-bounds', 13003, r'''
struct S { static int a[]; static const char *const n[]; static int get() { return a[1] + n[1][0]; } };
  int early() { return S::a[2]; } int S::a[] = {1, 2, 3}; const char *const S::n[] = {"a", "b"};
  int cpp_test_entry() { return early() + S::get() * 10 + sizeof(S::a) * 1000; }
'''),
)
INVALID = (
    'struct S{~S();};constexpr S a[1]={};',
    'struct S{int v;S(int x):v(x){}};constexpr S a[]={1};',
    'int g();struct S{int v;constexpr S(int x):v(x){}};constexpr S a[]={g()};',
    'struct S{S(int);};S a[2]={1};',
    'struct S{S(int);};S a[1]={1,2};',
    'struct S{explicit S(int);};S a[1]={1};',
    'struct S{int k; S()=delete;}; S a[2];',
    'struct S{int v;constexpr S(int x):v(x){}};struct H{static const S a[2]={1,2};};',
    'class S{S(int);};S a[1]={1};',
    'struct S{constexpr S(int){}};constexpr S a[1]={1};void f(){a[0]=S(2);}',
    'struct S{virtual int f()=0;S();};S a[1];',
    'struct H{static constexpr int t[]={1,2};};static_assert(H::t[2]==0);',
)
GAPS = (
    ('struct S{int v; S(int x):v(x){}}; inline thread_local S a[]={1,2}; int f(){return a[1].v;}', 'cpp.unsupported.thread-local-objects'),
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
