"""Objects of type std::initializer_list, whose array of elements lives as long as they do, N4659 [dcl.init.list]/6.

A list in a range-based for is such an object ([stmt.ranged]/1). list_objects.py declares the arrays.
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
    ('first-look', 144442065, r'''
#include <initializer_list>
#include <string>
''' + RECORDER + r'''
struct Option { std::string name; std::initializer_list<std::string> values; };
static const Option options[] = {{"mode", {"fast", "a value that does not fit into the object itself"}}, {"level", {"3"}}};
static const std::initializer_list<int> primes = {2, 3, 5, 7};
int cpp_test_entry() {
  for (const std::string &word : {std::string("first"), std::string(20, 'x')}) printf("%s ", word.c_str());
  printf("\n");
  for (const Option &option : options)
    for (const std::string &value : option.values) printf("%s=%s\n", option.name.c_str(), value.c_str());
  int sum = 0;
  for (int prime : primes) sum += prime;
  auto names = {std::string("local"), std::string("list")};
  printf("%d %d %s\n", sum, (int)names.size(), (names.begin() + 1)->c_str());
  return recorded();
}
'''),
    ('listed-range-lifetime', 123220, r'''
#include <cstdio>
#include <initializer_list>
#include <functional>
static int live, total;
struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } R(R &&o) : v(o.v) { o.v = -1;
  ++live; } ~R() { v = -100; --live; } };
R operator+(const R &a, const R &b) { return R(a.v + b.v); }
R make(int n) { return R(n); }
template <template <typename> class Op> void run() {
  for (const auto &a : {R(4), make(4)}) for (const auto &b : {R(2), make(3)}) {
    total = total * 10 + Op<R>()(a, b).v + live; }
}
int cpp_test_entry() { run<std::plus>(); return total * 10 + live; }
'''),
    ('listed-range-virtual', 67670, r'''
#include <initializer_list>
#include <memory>
#include <functional>
static int live, total;
struct N { virtual int num() { return -7; } virtual std::shared_ptr<N> add(const std::shared_ptr<N> &o) {
  return nullptr; } virtual ~N() { --live; } N() { ++live; } };
struct C : N { int v; C(int n) : v(n) {} int num() override { return v; }
  std::shared_ptr<N> add(const std::shared_ptr<N> &o) override { return std::make_shared<C>(num() + o->num()); } };
struct R { std::shared_ptr<N> p; long d; R(long n) : d(n) {} R(std::shared_ptr<N> q) : p(std::move(q)), d(0) {}
  std::shared_ptr<N> node() const { return p ? p : std::make_shared<C>((int)d); }
  R slow(const R &o) const { return R(node()->add(o.node())); } R operator+(const R &o) const {
    if (!p && !o.p) return R(d + o.d); return slow(o); } int get() const { return p ? p->num() : (int)d; } };
R make(int n) { return R(std::shared_ptr<N>(std::make_shared<C>(n))); }
template <template <typename> class Op> void run() {
  for (const auto &a : {R(4), make(4)}) for (const auto &b : {R(2), make(3)}) {
    total = total * 10 + Op<R>()(a, b).get(); }
}
int cpp_test_entry() { run<std::plus>(); return total * 10 + live; }
'''),
    ('nested-in-template', 56670, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
template <class T> int run() { int t = 0;
  for (const auto &a : {R(4), R(5)}) for (const auto &b : {R(1), R(2)}) t = t * 10 + a.v + b.v;
  return t * 10 + live; }
int cpp_test_entry() { return run<int>(); }
'''),
    ('sum-in-loop', 1230, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } }; R operator+(const R &a, const R &b) { return R(a.v + b.v); }
int cpp_test_entry() { int t = 0; for (const auto &a : {R(4), R(5)}) { t = t * 10 + (a + a).v + live; }
  return t * 10 + live; }
'''),
    ('auto-list', 4520, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
int cpp_test_entry() { int t; { auto l = {R(4), R(5)}; t = l.begin()[0].v * 10 + l.begin()[1].v; t = t * 10 + live;
  } return t * 10 + live; }
'''),
    ('typed-list', 4520, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
int cpp_test_entry() { int t; { std::initializer_list<R> l = {4, R(5)}; t = l.begin()[0].v * 10 + l.begin()[1].v;
  t = t * 10 + live; } return t * 10 + live; }
'''),
    ('typed-list-direct', 4520, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
int cpp_test_entry() { int t; { const std::initializer_list<R> l{4, R(5)}; t = l.begin()[0].v * 10 + l.begin()[1].v;
  t = t * 10 + live; } return t * 10 + live; }
'''),
    ('argument-list', 450, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
int f(std::initializer_list<R> l) { return l.begin()[0].v * 10 + l.begin()[1].v; }
int cpp_test_entry() { int t = f({4, 5}); return t * 10 + live; }
'''),
    ('strings', 4200, r'''
#include <initializer_list>
#include <string>
int cpp_test_entry() { int t = 0;
  for (const auto &s : {std::string(40, 'a'), std::string(50, 'b')}) t = t * 100 + (int)s.size() + s[39] - s[0];
  std::initializer_list<std::string> l = {std::string(30, 'x'), "y"};
  return t + (int)l.begin()->size() + l.begin()[0][29]; }
'''),
    ('static-list', 4547, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
int f() { static const std::initializer_list<R> l = {R(4), R(5)}; return l.begin()[0].v * 10 + l.begin()[1].v; }
int cpp_test_entry() { int t = f(); return t * 100 + f() + live; }
'''),
    ('global-list', 452, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
std::initializer_list<R> l = {R(4), R(5)};
int cpp_test_entry() { return (l.begin()[0].v * 10 + l.begin()[1].v) * 10 + live; }
'''),
    ('global-ints', 457, r'''
#include <initializer_list>
std::initializer_list<int> l = {4, 5}; static const auto m = {6, 7};
int cpp_test_entry() { return (l.begin()[0] * 10 + l.begin()[1]) * 10 + m.begin()[1]; }
'''),
    ('static-ints', 4857, r'''
#include <initializer_list>
int f(int n) { static std::initializer_list<int> l = {4, 5, n};
  return l.begin()[0] * 10 + l.begin()[1] + l.begin()[2]; }
int cpp_test_entry() { int t = f(3); int pad[8]; for (int &p : pad) p = 9; return t * 100 + f(1) + pad[3]; }
'''),
    ('ints-in-loop', 216, r'''
#include <initializer_list>
int cpp_test_entry() { int t = 0; for (int i = 0; i < 3; i++) { std::initializer_list<int> l = {i, i + 1};
  for (int x : l) t = t * 2 + x; for (int x : {i, t}) t += x; } return t; }
'''),
    ('condition-list', 36, r'''
#include <initializer_list>
#include <string>
int cpp_test_entry() { int t = 0;
  if (auto l = {std::string(20, 'a'), std::string("b")}; l.size() == 2) t = (int)l.begin()->size();
  for (auto l = {std::string(20, 'a')}; t < 30; t += 7) t += l.begin()[0][19] == 'a'; return t; }
'''),
    ('break-return', 23020, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
int f(int n) { for (const R &r : {R(1), R(2), R(3)}) { if (r.v == n) return r.v * 10 + live; if (r.v == 3) break; }
  return live; }
int g(int n) { try { for (const R &r : {R(1), R(2), R(3)}) if (r.v == n) throw n; } catch (int v) { return v + live;
  } return 9; }
int cpp_test_entry() { return ((f(2) * 10 + f(7)) * 10 + g(2)) * 10 + live; }
'''),
    ('constexpr-block', 45612, r'''
#include <initializer_list>
int cpp_test_entry() { static constexpr std::initializer_list<int> l = {4, 5, 6}; constexpr static auto m = {1, 2};
  int t = 0; for (int x : l) t = t * 10 + x; for (int x : m) t = t * 10 + x; return t; }
'''),
    ('inline-global', 45613, r'''
#include <initializer_list>
inline std::initializer_list<int> l = {4, 5, 6}; inline const std::initializer_list<const char *> n = {"ab", "cde"};
int cpp_test_entry() { int t = 0; for (int x : l) t = t * 10 + x; for (const char *x : n) t = t * 10 + x[1] - 'a';
  return t; }
'''),
    ('static-member', 45612, r'''
#include <initializer_list>
struct A { static constexpr std::initializer_list<int> l = {4, 5, 6}; static const std::initializer_list<int> m; };
  const std::initializer_list<int> A::m = {1, 2};
int cpp_test_entry() { int t = 0; for (int x : A::l) t = t * 10 + x; for (int x : A::m) t = t * 10 + x; return t; }
'''),
    ('static-member-of-template', 45612, r'''
#include <initializer_list>
template <class T> struct A { static constexpr std::initializer_list<T> l = {4, 5, 6};
  static const std::initializer_list<T> m; }; template <class T> const std::initializer_list<T> A<T>::m = {1, 2};
int cpp_test_entry() { int t = 0; for (int x : A<int>::l) t = t * 10 + x; for (int x : A<int>::m) t = t * 10 + x;
  return t; }
'''),
    ('strings-global', 53012, r'''
#include <initializer_list>
#include <string>
static const std::initializer_list<std::string> names = {"alpha", std::string(30, 'b')};
  static const std::initializer_list<std::pair<const char *, int>> pairs = {{"a", 1}, {"b", 2}};
int cpp_test_entry() { int t = 0; for (auto &s : names) t = t * 100 + s.size();
  for (auto &p : pairs) t = t * 10 + p.second; return t; }
'''),
    ('many-declarators', 12220, r'''
#include <initializer_list>
#include <string>
int cpp_test_entry() { std::initializer_list<std::string> a = {"x", "yy"}, b = {std::string(20, 'c')}; int t = 0;
  for (int i = 0; i < 2; ++i) { std::initializer_list<std::string> c = {std::string(i + 1, 'd')};
  t = t * 10 + c.begin()->size(); } return t * 1000 + a.begin()[1].size() * 100 + b.begin()->size(); }
'''),
    ('options-table', 1239, r'''
#include <initializer_list>
struct Opt { const char *name; std::initializer_list<int> v; };
static Opt table[] = {{"ab", {1, 2}}, {"cd", {3}}}; const Opt one = {"x", {7, 8, 9}};
int cpp_test_entry() { int t = 0; for (const Opt &o : table) for (int x : o.v) t = t * 10 + x;
  return t * 10 + one.v.begin()[2]; }
'''),
    ('options-static-local', 2478, r'''
#include <initializer_list>
struct Opt { const char *name; std::initializer_list<int> v; };
int f(int n) { static Opt table[] = {{"ab", {1, n}}, {"cd", {3}}}; static const Opt one = {"x", {7, 8, 9}};
  int t = 0; for (const Opt &o : table) for (int x : o.v) t = t * 10 + x; return t * 10 + one.v.begin()[2]; }
int cpp_test_entry() { int t = f(2); return t + f(5); }
'''),
    ('options-local', 1239, r'''
#include <initializer_list>
struct Opt { const char *name; std::initializer_list<int> v; };
int cpp_test_entry() { Opt table[] = {{"ab", {1, 2}}, {"cd", {3}}}; const Opt one = {"x", {7, 8, 9}}; int t = 0;
  for (const Opt &o : table) for (int x : o.v) t = t * 10 + x; return t * 10 + one.v.begin()[2]; }
'''),
    ('options-strings', 12330, r'''
#include <initializer_list>
#include <string>
struct Opt { std::string name; std::initializer_list<std::string> v; };
static Opt table[] = {{"ab", {"1", "2"}}, {"cd", {"3"}}}; const Opt one = {"x", {"7", "8", std::string(30, '9')}};
int cpp_test_entry() { int t = 0; for (const Opt &o : table) for (auto &x : o.v) t = t * 10 + x[0] - '0';
  return t * 100 + one.v.begin()[2].size(); }
'''),
    ('copy-of-list', 5416, r'''
#include <initializer_list>
std::initializer_list<int> g = {1, 2}; std::initializer_list<int> h = g;
int cpp_test_entry() { std::initializer_list<int> a = {4, 5}, b(a), c = b, e{}, k = {};
  static std::initializer_list<int> s = a;
  return a.begin()[1] * 1000 + b.begin()[0] * 100 + (b.begin() == c.begin()) * 10 + (int)e.size() + (int)k.size() + h.begin()[1] + s.begin()[0]; }
'''),
    ('static-in-template', 47480, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
template <class T> int f(int n) { static const std::initializer_list<T> l = {T(4), T(n)};
  static std::initializer_list<int> m = {1, 2}; return l.begin()[0].v * 10 + l.begin()[1].v + m.begin()[1]; }
inline int g(int n) { static const std::initializer_list<R> l = {R(4), R(n)}; return l.begin()[1].v; }
int cpp_test_entry() { int t = f<R>(5); return (t * 100 + f<R>(7)) * 10 + g(3) + g(4) + live; }
'''),
    ('constexpr-uses', 15, r'''
#include <initializer_list>
constexpr std::initializer_list<int> l = {4, 5, 6}; int sum() { int t = 0; for (int x : l) t += x; return t; }
int cpp_test_entry() { return sum(); }
'''),
    ('throwing-second', 33033, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { if (n == 3) throw 3; ++live; } R(const R &o) : v(o.v) { ++live;
  } ~R() { v = -100; --live; } };
int f(int n) { try { std::initializer_list<R> l = {1, 2, n}; return live * 10; } catch (int e) {
  return live * 10 + e; } }
int g(std::initializer_list<R> l) { return live; } int h(int n) { try { return g({1, 2, n}); } catch (int e) {
  return live * 10 + e; } }
int cpp_test_entry() { return (f(3) * 100 + f(4)) * 100 + h(3) * 10 + h(4); }
'''),
    ('aggregate-in-static-lambda', 220, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
struct Opt { const char *name; std::initializer_list<R> v; };
int f() { static int n = [] { Opt o{"x", {1, 2}}; return o.v.begin()[1].v * 10 + live; }(); return n; }
int cpp_test_entry() { return f() * 10 + live; }
'''),
    ('auto-prvalue', -10000, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
struct Opt { const char *name; std::initializer_list<R> v; }; struct Two { Opt o; int n; }; int use(const Opt &o) {
  return o.v.begin()[1].v * 10 + live; }
int cpp_test_entry() { int t; { auto o = Opt{"x", {1, 2}}; t = o.v.begin()[1].v * 10 + live; } return t * 10 + live;
  }
'''),
    ('nested', 620, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
struct Opt { const char *name; std::initializer_list<R> v; }; struct Two { Opt o; int n; }; int use(const Opt &o) {
  return o.v.begin()[1].v * 10 + live; }
int cpp_test_entry() { int t; { Two w{{"z", {5, 6}}, 1}; t = w.o.v.begin()[1].v * 10 + live; } return t * 10 + live;
  }
'''),
    ('argument', 720, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
struct Opt { const char *name; std::initializer_list<R> v; }; struct Two { Opt o; int n; }; int use(const Opt &o) {
  return o.v.begin()[1].v * 10 + live; }
int cpp_test_entry() { int t; t = use({"q", {1, 7}}); return t * 10 + live; }
'''),
    ('array', 6730, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
struct Opt { const char *name; std::initializer_list<R> v; }; struct Two { Opt o; int n; }; int use(const Opt &o) {
  return o.v.begin()[1].v * 10 + live; }
int cpp_test_entry() { int t; { Opt a[2] = {{"z", {5, 6}}, {"q", {7}}};
  t = a[0].v.begin()[1].v * 100 + a[1].v.begin()[0].v * 10 + live; } return t * 10 + live; }
'''),
    ('copied', 620, r'''
#include <initializer_list>
static int live; struct R { int v; R(int n) : v(n) { ++live; } R(const R &o) : v(o.v) { ++live; } ~R() { v = -100;
  --live; } };
struct Opt { const char *name; std::initializer_list<R> v; }; struct Two { Opt o; int n; }; int use(const Opt &o) {
  return o.v.begin()[1].v * 10 + live; }
int cpp_test_entry() { int t; { Opt a{"z", {5, 6}}; Opt b = a; Opt c{b}; t = c.v.begin()[1].v * 10 + live; }
  return t * 10 + live; }
'''),
)
INVALID = (
    '#include <initializer_list>\nstd::initializer_list<int> l={1,2.5};',
    '#include <initializer_list>\nvoid f(){std::initializer_list<int> l={1,"a"};}',
    '#include <initializer_list>\nstruct R{explicit R(int);};void f(){std::initializer_list<R> l={1};}',
    '#include <initializer_list>\nstruct R{R(int);private:~R();};void f(){std::initializer_list<R> l={1};}',
    '#include <initializer_list>\nvoid f(){auto l={1,2L};}',
    '#include <initializer_list>\nstruct R{R(int);R(const R&)=delete;};void f(R&r){std::initializer_list<R> l={r};}',
    '#include <initializer_list>\nstruct R{R(int);~R();};void f(){static constexpr std::initializer_list<R> l={1};}',
)
GAPS = (
    ('#include <initializer_list>\nthread_local std::initializer_list<int> l={1};', 'cpp.unsupported.braced-lists'),
    ('#include <initializer_list>\nvoid f(){auto&&l={1,2};}', 'cpp.unsupported.syntax'),
    ('#include <initializer_list>\nconstexpr std::initializer_list<int> l={1,2};static_assert(l.size()==2);', 'cpp.unsupported.static-assert'),
    ('#include <initializer_list>\nstruct R{R(int);~R();};struct O{std::initializer_list<R> v;};void f(){const O&o=O{{1}};}', 'cpp.unsupported.class-temporaries'),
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
