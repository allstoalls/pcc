"""<functional>: std::function, std::invoke, reference_wrapper, not_fn, the function objects and hash.

N4659 [function.objects], [func.bind.bind] and [meta.rel].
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
    ('function-objects', 1984829349, r'''
#include <functional>
#include <string>
#include <type_traits>
#include <utility>
''' + RECORDER + r'''
int twice(int n) { return n * 2; } int count; void bump() noexcept { ++count; } long over(long a, long b = 3) { return a - b; }
struct Counter { int n = 0; int operator()(int k) { return n += k; } int operator()(int k) const { return -k; } }; struct Big { long data[8]; int operator()() const { return int(data[7]); } };
struct Live { static int alive; Live() { ++alive; } Live(const Live &) { ++alive; } Live(Live &&) noexcept { ++alive; } ~Live() { --alive; } bool operator()(const std::string &s) const { return s.size() == 3; } }; int Live::alive = 0;
int pick(const std::function<int(int)> &f) { return f(1); } int pick(const std::function<int(int, int)> &f) { return f(1, 2) + 100; }
struct Base { virtual ~Base() {} virtual int id() const { return 1; } }; struct Derived : Base { int id() const override { return 2; } };
struct Quiet { int operator()(int) const noexcept; };
enum class Color : unsigned char { red = 3 }; enum Old { big = 70000 };
int cpp_test_entry() {
    std::function<int(int)> f = twice, g, h(nullptr), i = f; printf("%d %d %d %d %d\n", f(4), !g, h == nullptr, nullptr != f, i(5));
    int (*none)(int) = nullptr; std::function<int(int)> k = none; printf("%d ", bool(k)); k = std::function<int(int)>(); printf("%d ", bool(k)); try { k(1); } catch (const std::bad_function_call &e) { printf("bad\n"); }
    Counter c; std::function<int(int)> m = c, r = std::ref(c); m(5); r(7); r(1); printf("%d %d %d ", m(1), c.n, r(1)); std::function<int(int)> n = m; n(10); printf("%d %d\n", m(0), n(0));
    { std::function<bool(const std::string &)> l = Live(); auto o = l; printf("%d %d %d ", Live::alive, l("abc"), o("ab")); o = std::move(l); printf("%d ", Live::alive); o = nullptr; printf("%d ", Live::alive); } printf("%d\n", Live::alive);
    std::function<void()> v = bump; v(); v = twice(1) == 2 ? std::function<void()>([] { count += 10; }) : v; v(); printf("%d ", count); std::function<void(int)> w = twice; w(3); std::function<long(int)> x = twice; printf("%ld\n", x(-3));
    Big b{}; b.data[7] = 77; std::function<int()> y = b; f.swap(m); swap(f, i); printf("%d %d %d\n", y(), f(3), pick([](int a) { return a; }) + pick([](int a, int b) { return a + b; }));
    printf("%d %d %d\n", y.target<Big>() != nullptr, y.target<Counter>() == nullptr, (*std::function<int(int)>(twice).target<int (*)(int)>())(8));
    int num = 5; std::reference_wrapper<int> rw = num; rw.get() = 6; int &back = rw; back++; std::reference_wrapper<int> other = std::ref(rw); const std::reference_wrapper<const int> cr = std::cref(num); printf("%d %d %d %d\n", num, other + 1, cr.get(), std::ref(twice)(21));
    printf("%d %d %d %d %d\n", std::plus<int>()(3, 4), std::minus<>()(3, 4.5) < 0, std::modulus<>{}(17, 5), std::negate<>{}(3), std::multiplies<double>()(1.5, 4) == 6.0);
    printf("%d %d %d %d ", std::less<>{}(1, 2L), std::greater<std::string>()("a", "b"), std::equal_to<>()(std::string("a"), "a"), std::not_equal_to<int>()(1, 1)); printf("%d %d %d %d %d %d %d\n", std::less_equal<>()(2, 2), std::greater_equal<int>()(1, 2), std::logical_and<>()(1, 0), std::logical_or<int>()(1, 0), std::logical_not<>()(0), std::bit_and<>()(6, 3) + std::bit_or<int>()(6, 3) * 10, std::bit_xor<>()(6, 3) + std::bit_not<>()(0));
    std::string s1 = "ab"; std::string sum = std::plus<>()(s1, "cd"); auto odd = [](int q) { return q % 2 == 1; }; auto even = std::not_fn(odd); const auto ceven = even; printf("%s %d %d %d %d\n", sum.c_str(), even(4), ceven(3), std::not_fn(std::less<>())(1, 2), std::invoke(twice, 4) + std::invoke(even, 2));
    printf("%d %d %d %d\n", std::hash<int>()(5) == std::hash<int>{}(5), std::hash<Color>()(Color::red) == std::hash<Color>()(Color::red), std::hash<Old>()(big) != std::hash<Old>()(Old(0)), std::hash<double>()(0.0) == std::hash<double>()(-0.0));
    printf("%d %d\n", std::hash<std::string>()("text") == std::hash<std::string>()(std::string("te") + "xt"), std::hash<float>()(1.5f) != std::hash<float>()(2.5f)); Derived d; std::function<const Base &(const Derived &)> up = [](const Derived &z) -> const Base & { return z; }; printf("%d\n", up(d).id());
    static_assert(std::is_same<std::invoke_result_t<Counter &, int>, int>::value && std::is_same_v<std::invoke_result_t<decltype(over) &, int, long>, long>, ""); static_assert(!std::is_invocable<int, int>::value && std::is_invocable_v<decltype(twice), short> && !std::is_invocable_v<decltype(over), int> && std::is_invocable_r_v<void, decltype(twice), int>, "");
    static_assert(std::is_nothrow_invocable_v<Quiet, int> && !std::is_nothrow_invocable_v<decltype(twice), int> && !std::is_invocable_r_v<std::string, decltype(twice) &, int> && std::is_nothrow_invocable_r_v<long, Quiet, char>, ""); static_assert(!std::is_constructible<std::function<int()>, int (*)(int)>::value && std::is_constructible<std::function<void()>, int (*)()>::value, "");
    static_assert(!std::is_default_constructible<std::hash<Base>>::value && std::is_default_constructible<std::hash<Color>>::value, "");
  return recorded();
}
'''),
    ('member-functions', 477930, r'''
#include <functional>
#include <memory>
struct Matrix { int operator()(int i, int j, int k) const { return i * 100 + j*10 + k; } };
int sum(int a, int b) { return a * 2 + b; }
int inc(int &a, int b) { return a += b; }
int check_bound() {
  Matrix matrix;
  int first=3;
  using namespace std::placeholders;
  const auto f=std::bind(matrix, first, _2, _1);
  first=7;
  auto add=std::bind(inc,std::ref(first),_1);
  auto g=std::bind(sum,std::bind(sum,_1,2),_2);
  if (f(2,4)!=342 || add(3)!=10 || first!=10 || g(3,5)!=21) return 1;
  return 42;
}
struct C { int n = 0; void add(int a) { n += a; } int plus(int a) { return n += a; } int get() const { return n; } int fast() noexcept { return 1; } };
struct D : C {}; int cpp_test_entry() {
  if (check_bound() != 42) return 0;
  C c; D d; const C k{4}; auto p = std::make_unique<C>();
  std::invoke(&C::add, c, 5); std::invoke(&C::add, &c, 2); std::invoke(&C::add, d, 3); std::invoke(&C::add, p, 1);
  long long r = std::invoke(&C::get, c) * 1000 + std::invoke(&C::get, d) * 100 + std::invoke(&C::get, k) * 10 + std::invoke(&C::get, p);
  using G = int (C::*)() const; using S = void (C::*)(int);
  r = r * 31 + std::is_invocable_v<G, C &> * 1 + std::is_invocable_v<G, const C *> * 2 + std::is_invocable_v<S, const C &, int> * 4
    + std::is_invocable_v<S, C *, int> * 8 + std::is_invocable_v<S, C *> * 16 + std::is_same_v<std::invoke_result_t<G, C &>, int> * 32
    + std::is_invocable_v<int, C> * 64 + std::is_invocable_v<S, int, int> * 128 + std::is_invocable_r_v<long, G, D &> * 256;
  std::function<int(C &, int)> f = &C::plus; std::function<int(C *, int)> g = &C::plus; r = r * 31 + f(c, 3) + g(&c, 4);
  G none = nullptr; std::function<int(const C &)> e = none; r = r * 31 + !e; e = &C::get; auto o = e; e = nullptr;
  return (r * 31 + o(c) * 2 + !e) % 1000003;
}
'''),
    ('searchers', 2283179, r'''
#include <functional>
#include <algorithm>
#include <string>
#include <vector>
struct Lower { bool operator()(char a, char b) const { return (a | 32) == (b | 32); } }; struct LowerHash {
  std::size_t operator()(char c) const { return c | 32; } }; int cpp_test_entry() {
  std::string t = "a needle in the haystack of needles, NEEDLEs too", p = "needles", e;
  auto at = [&](const auto &s) { return int(std::search(t.begin(), t.end(), s) - t.begin()); };
  int r = at(std::default_searcher(p.begin(), p.end()));
  r = r * 100 + at(std::boyer_moore_searcher(p.begin(), p.end()));
  r = r * 100 + at(std::boyer_moore_horspool_searcher(p.begin(), p.end()));
  r += at(std::boyer_moore_searcher(e.begin(), e.end())); std::string m = "needlez";
  r += at(std::boyer_moore_searcher(m.begin(), m.end())); std::string u = "NEEDLES";
  std::boyer_moore_searcher<std::string::iterator, LowerHash, Lower> f(u.begin(), u.end());
  auto g = f(t.begin() + 30, t.end()); std::vector<int> v = {1, 2, 1, 2, 3, 1, 2}, q = {1, 2, 3};
  return r + int(g.first - t.begin()) * 7 + int(g.second - t.begin()) + int(std::search(v.begin(), v.end(), std::boyer_moore_horspool_searcher(q.begin(), q.end())) - v.begin()) * 1000000; }
'''),
    ('functional-names-the-maps', 5, r'''
#include <functional>
#if __cplusplus >= 201703L
int cpp_test_entry() { std::unordered_map<int, int> m{{1, 2}}; return m[1] + std::plus<>()(1, 2); }
#endif
'''),
    ('constexpr-default-searcher', 1, r'''
#include <functional>
#include <algorithm>
constexpr int t[] = {1, 2, 3, 4, 5}, p[] = {3, 4};
  static_assert(std::search(t, t + 5, std::default_searcher(p, p + 2)) == t + 2); int cpp_test_entry() { return 1; }
'''),
)
INVALID = (
    '#include <functional>\nint f(int); std::function<int()> g = f;',
    '#include <functional>\n#include <string>\nstd::string f(); void g() { std::function<int()> h = f; }',
    '#include <functional>\nauto r = std::ref(5);',
    '#include <functional>\nstruct S {}; std::hash<S> h;',
    '#include <functional>\nbool b = std::less<int *>()(1, 2);',
    '#include <functional>\nint f(int); int g() { return std::invoke(f); }',
    '#include <functional>\nstruct S {}; int f(S s) { return std::plus<>()(s, 1); }',
)
BIND_DECLARATION = '#include <functional>\nint f(int, int); auto g = std::bind(f, std::placeholders::_1, 2);'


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


def test_bound_function_declaration():
    CppParser('arm64-apple-darwin').parse(units(BIND_DECLARATION)[0][1])
