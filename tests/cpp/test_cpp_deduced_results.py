"""Functions whose result type comes from their return statements.

N4659 [dcl.spec.auto]: `auto`, `auto &`, `const auto &`, `auto *` and `decltype(auto)`, in
functions, member functions, templates, class template members and lambda-expressions.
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
    ('deduced-results', 1604288770, r'''
#include <string>
#include <initializer_list>
#include <type_traits>
#include <utility>
''' + RECORDER + r'''
auto plain(int a) { return a + 1; }
auto nothing() { printf("nothing\n"); }
auto early(int a) { if (a > 3) return 1.5; for (int i = 0; i < a; ++i) if (i == 2) return 2.5; return 3.5; }
auto fact(int n) { if (n < 2) return 1; return n * fact(n - 1); }
inline auto text(int n) { std::string s(n, 'x'); s += "y"; return s; }
static auto twice(const std::string &s) { return s + s; }
int global = 5;
auto &ref() { return global; } const auto &cref() { return global; } auto *ptr() { return &global; } decltype(auto) exact() { return (global); } decltype(auto) value() { return global; }
template<class T> auto add(T a, T b) { return a + b; }
template<class... Args> decltype(auto) join(const char *, const Args &...args) { std::string s; (void)std::initializer_list<int>{(s += std::to_string(args), 0)...}; return s; }
inline const char *join(const char *m) { return m; } inline const char *join(const char *, const char *a) { return a; }
template<class F, class... A> decltype(auto) call(F &&f, A &&...a) { return std::forward<F>(f)(std::forward<A>(a)...); }
template<class T> auto &&pass(T &&t) { return std::forward<T>(t); }
template<class T> constexpr auto square(T t) { return t * t; }
auto counter(int start) { return [start]() mutable { return start++; }; }
template<class T> auto adder(T by) { return [by](T x) { return x + by; }; }
struct Point {
    int x, y; auto sum() const { return x + y; } auto scaled(int k) const { return Point{x * k, y * k}; } auto name() const { return "p" + std::to_string(sum()); }
    auto &first() { return x; } static auto origin() { return Point{0, 0}; } auto later() const { return y * 10; } int total() const { return later() + sum(); } template<class F> auto with(F &&f) const { return f(*this); }
};
template<class T> struct Box { T value; auto get() const { return value; } auto &item() { return value; } auto size() const { return 2 * get().size(); } template<class CB> auto with(CB &&cb) { return cb(value); } template<class CB> auto with(CB &&cb) const { return cb(value); } };
int cpp_test_entry() {
    printf("%d %.1f %.1f %.1f %d\n", plain(1), early(1), early(3), early(9), fact(5)); nothing(); std::string t = text(3); printf("%s %s\n", t.c_str(), twice(text(1)).c_str());
    ref() = 7; exact() += 1; printf("%d %d %d %d\n", global, cref(), *ptr(), value()); static_assert(std::is_same<decltype(exact()), int &>::value && std::is_same<decltype(value()), int>::value && std::is_same<decltype(cref()), const int &>::value, "");
    printf("%d %.2f %s %s %s\n", add(1, 2), add(1.5, 2.25), join("m", 1, 2).c_str(), join("m"), join("a", "b")); int n = 4; auto inc = [](int &a) -> int & { return ++a; }; call(inc, n) += 10; printf("%d %d\n", n, call(plain, 3)); int &same = pass(n); printf("%d\n", &same == &n);
    constexpr int s = square(7); static_assert(s == 49, ""); auto c = counter(5); c(); printf("%d %d %d\n", c(), c(), adder(10)(5));
    Point p{1, 2}; p.first() = 3; printf("%d %d %s %d %d %d\n", p.sum(), p.scaled(3).y, p.name().c_str(), Point::origin().sum(), p.total(), p.with([](const Point &q) { return q.x * 100; }));
    Box<std::string> b{"box"}; b.item() += "!"; printf("%s %zu %zu %d\n", b.get().c_str(), b.size(), b.with([](std::string &v) { v += "?"; return v.size(); }), static_cast<const Box<std::string> &>(b).with([](const std::string &v) { return v == "box!?"; }));
  return recorded();
}
'''),
    ('nested-lambdas-and-declarations', 871963042, r'''
#include <string>
''' + RECORDER + r'''
auto declared(int a); auto declared(int a) { return a * 2L; }
struct Outside { int n; auto twice() const; auto &self(); }; inline auto Outside::twice() const { return n * 2; } auto &Outside::self() { return *this; }
struct Qualified { auto get() const & { return 1; } auto get() && { return 2.5; } friend auto scaled(const Qualified &q, int k) { return q.get() * k; } static auto make() { return Qualified(); } };
template<class T> struct Series { T base; auto at(int n) const { if (n == 0) return T(1); return at(n - 1) * base; } };
template<bool B> auto pick() { if constexpr (B) return 1; else return 2.5; }
template<class T> auto name(T t) { return t.missing; } template<class T> int name(T *) { return 3; }
namespace n { auto null() { return nullptr; } inline auto words(int k) { return [k](std::string s) { return [k, s] { std::string r; for (int i = 0; i < k; ++i) r += s; return r; }; }; } }
auto next(int a) { return a + 1; }
auto kept() { static int calls = 0; struct Count { int now; } c; c.now = ++calls; return c; }
int cpp_test_entry() {
    printf("%ld %d %d\n", declared(4), Outside{5}.twice(), Outside{6}.self().n);
    Qualified q; printf("%d %.1f %d %d\n", q.get(), Qualified().get(), scaled(q, 3), Qualified::make().get() > 2);
    printf("%d %.2f %d %.1f\n", Series<int>{3}.at(4), Series<double>{1.5}.at(2), pick<true>(), pick<false>());
    int v = 0; int *p = n::null(); printf("%d %d\n", name(&v), p == nullptr); auto repeat = n::words(3)("ab"); printf("%s\n", repeat().c_str());
    int m = 2; auto outer = [&](int k) { return [&, k](int j) { return m + k + j; }; }; m = 10; printf("%d %d\n", outer(3)(4), [] { return [] { return 7; }; }()());
    int (*f)(int) = next; auto g = &next; kept(); printf("%d %d %d\n", f(1), g(2), kept().now); [] {}(); [](int a) { if (a) return; printf("not here\n"); }(1);
  return recorded();
}
'''),
    ('closures-that-hold-objects', 1078386995, r'''
#include <functional>
#include <memory>
#include <string>
#include <utility>
''' + RECORDER + r'''
struct Live { static int alive; static int copies; int id; explicit Live(int n) : id(n) { ++alive; } Live(const Live &o) : id(o.id) { ++alive; ++copies; } Live(Live &&o) noexcept : id(o.id) { o.id = -1; ++alive; } ~Live() { --alive; } };
int Live::alive = 0; int Live::copies = 0;
struct Owner { std::string name; std::function<std::string()> later() { return [this, extra = std::string("!")] { return name + extra; }; } };
template<class F> int run(F f) { F g = f; return g() + f(); }
int cpp_test_entry() {
    std::string word = "word"; const std::string fixed = "fixed"; auto f = [word, fixed](int n) { return word.size() * n + fixed.size(); }; word = "changed"; printf("%zu\n", f(2));
    auto g = [=]() mutable { word += "!"; return word; }; g(); auto h = g; h(); printf("%s %s %s\n", g().c_str(), h().c_str(), word.c_str());
    { Live a(1); auto l = [a, &word] { return a.id + (int)word.size(); }; auto m = std::move(l); printf("%d %d %d ", Live::alive, l(), m()); printf("%d\n", run(m)); } printf("%d %d\n", Live::alive, Live::copies);
    { auto held = [live = Live(7)] { return live.id; }; std::function<int()> s = held, t = std::move(held); printf("%d %d %d %d\n", s(), t(), held(), Live::alive); } printf("%d\n", Live::alive);
    auto owned = [p = std::make_unique<int>(5)] { return ++*p; }; owned(); auto moved = std::move(owned); printf("%d\n", moved());
    Owner o{"own"}; auto later = o.later(); o.name = "new"; printf("%s\n", later().c_str());
    std::shared_ptr<int> shared(new int(3)); auto user = [shared] { return shared.use_count(); }; auto other = user; printf("%ld %ld\n", shared.use_count(), other());
    auto nest = [word](const std::string &a) { return [word, a](std::string b) { return word + a + b; }; }; printf("%s\n", nest("-")("z").c_str());
    try { auto thrown = [word]() -> int { throw word.size(); }; thrown(); } catch (std::size_t n) { printf("%zu\n", n); }
  return recorded();
}
'''),
)
INVALID = (
    'auto f(int a) { if (a) return 1; return 2.0; }',
    'auto f(int a); int g() { return f(1); } auto f(int a) { return a; }',
    'auto f() { return {1, 2}; }',
    'struct S { virtual auto f() { return 1; } };',
    'auto f(int n) { return n ? f(n - 1) : 0; }',
    'auto &f() { }',
    'auto *f(int n) { return n; }',
    'template<class T> auto f(T t) { return t.x; } int n = f(1);',
    'struct S { int f() { return g(); } auto g() { return 1; } };',
    'int g(int); int g(long); auto f() { return g; }',
)


def units(source, target='arm64-apple-darwin', standard='c++17'):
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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++17') == expected


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++17')
    assert rejected, message
