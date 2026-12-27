"""decltype as a type or a qualifier in expressions, function templates with an ellipsis, and constexpr objects
initialized in parentheses. N4659 [dcl.type.simple]/4, [expr.prim.id.qual]/1, [dcl.fct]/4, [dcl.constexpr]/9.

The comma operator in decltype checks an expression and then gives the type.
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
    ('first-look', 1945085116, r'''
#include <cstdarg>
#include <vector>
''' + RECORDER + r'''
template <class T> auto length(const T &t) -> decltype(t.size(), int()) { return int(t.size()); }
int length(int, ...) { return -1; }
template <class T> int count(const T &wanted, int n, ...) {
  va_list ap;
  va_start(ap, n);
  int found = 0;
  while (n-- > 0) found += va_arg(ap, int) == wanted;
  va_end(ap);
  return found;
}
int cpp_test_entry() {
  constexpr int size(3);
  std::vector<int> v(size, 4);
  int total = 0;
  for (int x : decltype(v)(v)) total += x;
  decltype(v)::value_type last = decltype(v)::value_type(v.back());
  printf("%d %d %d %d %d\n", total, last, length(v), length(2), count(v[0], 4, 4, 5, 4, 6));
  return recorded();
}
'''),
    ('decltype-names', 31376749, r'''
#include <vector>
#include <type_traits>
struct S { int n; typedef long L; static int s() { return 7; } enum { E = 9 }; int m(int k) { return n + k; } };
template <class T> int f(T t) { decltype(t) u(t); return (int)decltype(t)(u) + decltype(t){3}; }
template <class T> int g(T t) { return decltype(t)::s() + (int)sizeof(typename decltype(t)::L) + decltype(t)::E; }
int cpp_test_entry() { std::vector<int> v{1, 2, 3}; int k = 0; for (int x : decltype(v)(v)) k += x; S s{5};
  decltype(s)::L l = 6; auto p = &decltype(s)::m; auto lam = [](int a) { return a; };
  auto q = &decltype(lam)::operator(); static_assert(std::is_same_v<decltype(s)::L, long>);
  return k + (int)decltype(v){4, 5}.size() * 10 + decltype(s)::s() * 100 + (int)l * 1000 + (s.*p)(2) * 10000 + (lam.*q)(3) * 100000 + (f(4) + g(s)) * 1000000 + decltype(k)(2.9) * 7 + decltype(k)() + decltype(s)::E; }
'''),
    ('constexpr-results', 1, r'''
#include <tuple>
struct K { int v; constexpr K(int n = 0) : v(n) {} constexpr K &operator=(const K &o) { v = o.v; return *this; } };
constexpr std::tuple<K, long> one_two() { constexpr K src(1); K a; K b; a = b = src; return std::make_tuple(a, 2L);
  }
void t() { constexpr auto tup = one_two(); static_assert(std::get<K>(tup).v == 1); }
int cpp_test_entry() { t(); return std::get<0>(one_two()).v; }
'''),
    ('member-addresses', 4, r'''
#include <type_traits>
struct F { int operator()(int a) const { return a; } int get(int) { return 1; } static int s(char) { return 1; } };
int cpp_test_entry() { static_assert(std::is_same_v<decltype(&F::get), int (F::*)(int)>);
  static_assert(std::is_same_v<decltype(&F::s), int (*)(char)>); return 4; }
'''),
    ('operator-address', 54, r'''
struct F { int operator()(int a) const { return a; } };
int cpp_test_entry() { int (F::*p)(int) const = &F::operator(); F f; auto q = &F::operator();
  return (f.*p)(4) + (f.*q)(5) * 10; }
'''),
    ('closure-operator-address', 3, r'''
#include <type_traits>
int f(int a) { return a; }
int cpp_test_entry() { static_assert(std::is_same_v<decltype(&f), int (*)(int)>);
  static_assert(std::is_same_v<decltype(f), int(int)>); auto l = [](int a) { return a; };
  auto p = &decltype(l)::operator(); return (l.*p)(3); }
'''),
    ('member-operator', 4, r'''
#include <type_traits>
struct F { int operator()(int a) const { return a; } };
template <class T> struct strip; template <class C, class R, class... A> struct strip<R (C::*)(A...) const> {
  using type = R(A...); }; template <class C, class R, class... A> struct strip<R (C::*)(A...)> {
  using type = R(A...); };
template <class T> struct G { using type = typename strip<decltype(&T::operator())>::type; };
int cpp_test_entry() { static_assert(std::is_same_v<G<F>::type, int(int)>); auto l = [](char, long) { return 1.0; };
  static_assert(std::is_same_v<G<decltype(l)>::type, double(char, long)>);
  static_assert(std::is_same_v<decltype(&F::operator()), int (F::*)(int) const>); return 4; }
'''),
    ('lambda-pack', 1063, r'''
#include <vector>
#include <tuple>
#include <string>
template <class P> struct R { template <class... V> static int add(const std::tuple<V...> &t) {
  std::vector<P> &all = *new std::vector<P>();
  std::apply([&all](const V &...value) { (all.push_back(P(value)), ...); }, t); return (int)all.size(); }
  template <class... V> static int two(const V &...v) { int n = 0; auto l = [&n](const V &...value) {
    ((n += (int)P(value)), ...); }; l(v...); return n; } };
int cpp_test_entry() { return R<long>::add(std::make_tuple(1, 'a', 3L)) + R<int>::two(4L, 5, 'a') * 10; }
'''),
    ('ref-from-wrapper', 10, r'''
#include <functional>
struct S { int v; };
template <class T> int f(const T &a) { const S &s = std::ref(a); return s.v; }
int cpp_test_entry() { S s{5}; const S &t = std::ref(s); return f(s) + t.v; }
'''),
    ('call-auto', 1, r'''
#include <tuple>
constexpr std::tuple<int, long> one_two() { constexpr int a(1); std::tuple<int, long> r{a, 2}; return r; }
void inner() { constexpr auto tup = one_two(); static_assert(std::get<long>(tup) == 2); }
int cpp_test_entry() { inner(); return std::get<0>(one_two()); }
'''),
    ('outside-member', 1, r'''
#include <functional>
struct S { int v; };
struct M { template <class T> bool m(const T &a) const; };
template <class T> bool M::m(const T &arg) const { const S &s = std::ref(arg); return s.v == 5; }
int cpp_test_entry() { S s{5}; return M().m(s); }
'''),
    ('return-only', 9945, r'''
#include <string>
template <typename T> T sample();
template <> bool sample() { return true; }
template <> long sample() { return 42; }
template <> std::string sample() { return "hello"; }
template <class A, class B> A two(B); template <> int two(char c) { return c; } template <> long two(char c) {
  return 100 * c; }
int cpp_test_entry() {
  return sample<bool>() + sample<long>() + (int)sample<std::string>().size() + two<int>('a') + two<long>('b'); }
'''),
    ('void-cast', 477, r'''
#include <string>
int n = 0; struct D { int v; D(int k) : v(k) { ++n; } ~D() { n += 10; } }; D make(int k) { return D(k); }
std::string join(const std::string &a, int b) { if (b > 3) throw b; return a + char('0' + b); }
int cpp_test_entry() { (void)make(1); static_cast<void>(make(2)); void(make(3)); (void)D(4); try {
  (void)join(std::string("ab"), 4); } catch (int k) { n += k * 100; }
  for (int i = 0; i < 2; ++i) if (i) (void)join("x", 1); else (void)make(3); (void)(make(1), make(2)); return n; }
'''),
    ('constexpr-parens', 9408, r'''
constexpr int g(3);
struct C { int v; constexpr C(int k) : v(k) {} };
template <class T> T h() { constexpr T a(4); static constexpr T b(5); constexpr double d(a + 0.5);
  return a + b + (int)(d * 2); }
int cpp_test_entry() { constexpr int a(1); static constexpr long b(a + 1), c(7); constexpr const char *s("abc");
  constexpr double d(2.5); constexpr C o(9); static_assert(a == 1 && b == 2 && c == 7); enum E { X = 4 };
  constexpr E e(X); constexpr auto z(12); int arr[a + 1] = {1, 2};
  return a + b * 10 + s[1] + (int)(d * 100) + o.v * 1000 + e + g + h<int>() + z + arr[1]; }
'''),
    ('variadic-reference', 923586, r'''
#include <cstdarg>
struct V { int a[3]; int size() const { return 3; } };
static int sum(const V &v, unsigned n, ...) { va_list ap; va_start(ap, n); int s = v.size();
  for (unsigned i = 0; i < n; ++i) s = s * 10 + va_arg(ap, int); va_end(ap); return s; }
template <class T> int check(T &v, unsigned n, ...) { va_list ap; va_start(ap, n); int s = 0;
  for (unsigned i = 0; i < n; ++i) s += va_arg(ap, int) == v.a[i]; va_end(ap); v.a[0] = 9; return s; }
struct K { template <class T> int m(T &v, unsigned n, ...) { va_list ap; va_start(ap, n); int s = 0;
  for (unsigned i = 0; i < n; ++i) s += va_arg(ap, int) * v.a[i]; va_end(ap); return s; } };
int cpp_test_entry() { V v{{1, 2, 3}}; int s = sum(v, 3, 4, 5, 6); int k = check(v, 3u, 1, 2, 4);
  return s + k * 10000 + v.a[0] * 100000 + K().m(v, 2, 10, 20); }
'''),
    ('pack-name-reused', 19703, r'''
#include <vector>
#include <tuple>
#include <functional>
template <class P> struct R { template <class... V> static int add(const std::tuple<V...> &t) {
  std::vector<P> &all = *new std::vector<P>();
  std::apply([&all](const V &...value) { (all.push_back(P(value)), ...); }, t);
  int s = 0; for (unsigned i = 0; i < all.size(); ++i) { const P *value = &all[i];
    std::function<int()> f = [value] { return (int)*value; }; s = s * 100 + f(); } return s; } };
int cpp_test_entry() { return R<long>::add(std::make_tuple(1, 'a', 3L)); }
'''),
    ('comma-types', 1271, r'''
template <class A, class B> struct Same { static const int v = 0; }; template <class A> struct Same<A, A> {
  static const int v = 1; };
struct No { ~No() = delete; int q; }; No make();
struct C { int n; }; int operator,(C, int) { return 0; }
int cpp_test_entry() { int a = 1; long b = 2; const int &r = a; C c{1};
  int n = Same<decltype(a, b), long &>::v; n = n * 2 + Same<decltype(b, a + 1), int>::v;
    n = n * 2 + Same<decltype((void)0, r), const int &>::v;
  n = n * 2 + Same<decltype(a, 1, 'c'), char>::v; n = n * 2 + Same<decltype(c, 1), int>::v;
    n = n * 2 + Same<decltype((a, b)), long &>::v; n = n * 2 + Same<decltype(++a, a), int &>::v; return n * 10 + a;
    }
'''),
    ('comma-sfinae', 1321, r'''
#include <functional>
#include <type_traits>
#include <string>
template <class T, class V> using NotEnum = std::enable_if_t<!std::is_enum_v<T>, V>;
template <class T> auto d(const T &o) -> decltype(std::hash<T>()(o), NotEnum<T, unsigned long>()) { return 1; }
template <class T> std::enable_if_t<std::is_enum_v<T>, unsigned long> d(const T &o) { return 2; }
template <class T> auto d(const T &o) -> decltype(T::hash(o), sizeof(o)) { return T::hash(o); }
struct H { static int hash(const H &) { return 3; } }; enum E { x };
int cpp_test_entry() { return d(1) + d(x) * 10 + d(H()) * 100 + d(std::string("a")) * 1000; }
'''),
    ('constexpr-implicit-assignment', 2, r'''
template <class T> struct alignas(sizeof(T) * 2) K { T r = T(0), i = T(0); constexpr K() = default;
  constexpr K(const T &a, const T &b = T()) : r(a), i(b) {} constexpr K &operator=(T x) { r = x; i = 0;
  return *this; } template <class U> constexpr K &operator=(const K<U> &o) { r = o.r; i = o.i; return *this; } };
constexpr K<double> two() { constexpr K<float> src(1, 2); K<double> a; K<float> b; a = b = src; return a; }
int cpp_test_entry() { constexpr auto t = two(); static_assert(t.r == 1 && t.i == 2); return (int)t.i; }
'''),
    ('constexpr-plain-assignment', 2, r'''
struct K { float r = 0, i = 0; constexpr K() = default; constexpr K(float a, float b) : r(a), i(b) {}
  constexpr K &operator=(float x) { r = x; i = 0; return *this; } };
constexpr K two() { constexpr K src(1, 2); K b; b = src; return b; }
int cpp_test_entry() { constexpr auto t = two(); static_assert(t.r == 1 && t.i == 2); return (int)t.i; }
'''),
    ('member-type-conversions', 7433731, r'''
#include <vector>
#include <string>
#include <map>
template <class T> struct V { typedef T *p; enum E { a, b }; typedef void none; struct In { int k; };
  using text = std::string; };
template <class T> int g() { return typename T::value_type(3.5) + typename T::value_type{4}; }
int cpp_test_entry() {
  V<int>::none(); std::map<int, long>::mapped_type wide = std::map<int, long>::mapped_type(1) << 20;
    std::vector<int> v{7};
  bool same = V<int>::p() == nullptr && V<int>::E(1) == V<int>::b && V<int>::p{}
    == V<int>::p(nullptr) && V<int>::p(&v[0]) == &v[0];
  return same + std::vector<char>::value_type(3.9) * 10 + g<std::vector<int>>() * 100 + V<int>::In{3}.k * 1000 + (int)V<long>::text("abc").size() * 10000 + (int)(wide >> 18) * 100000 + decltype(v)::value_type(v[0]) * 1000000;
}
'''),
)
INVALID = (
    'int f(){constexpr int a(g());return a;}',
    'struct S{};int f(){S s;return decltype(s)::x;}',
    'int f(){int a=1;return decltype(a)::x;}',
    'template<class T>int f(T n,...,int);',
    'int f(){int n=1;constexpr int a(n);return a;}',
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
