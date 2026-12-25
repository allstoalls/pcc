"""Braced mem-initializers and delegating constructors.

N4659 [class.base.init], [except.ctor]/4: an exception after the other constructor destroys the object.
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
    ('lists-and-delegation', 1766475451, r'''
#include <string>
#include <utility>
#include <vector>
''' + RECORDER + r'''
struct Log { const char *n; Log(const char *s) : n{s} { printf("+%s ", n); } ~Log() { printf("-%s ", n); } };
struct S { int a, b; Log l; S() : S(1) { printf("body0 "); } explicit S(int x) : S(x, 2) {} S(int x, int y) : a{x}, b{y}, l{"s"} { printf("%d %d ", a, b); } S(const char *) : S{7, 8} { throw 3; } ~S() { printf("~S "); } };
template<class T> struct Box { T value; std::vector<T> more; Box() : Box(T(), 0) {} Box(T t, int n) : value{std::move(t)}, more(n, value) {} template<class U> Box(U u, long) : Box<T>(T(u), 3) {} explicit Box(const Box &o, int k) : Box(o) { more.resize(k); } };
struct Mixed { int data[3]; double d; const int c; int &r; std::string s; std::pair<int, std::string> p; unsigned char byte; explicit Mixed(int &x) : data{1, 2}, d{2.5}, c{}, r{x}, s{"text"}, p{4, "pair"}, byte{'a'} {} };
struct Point { int x, y; }; struct Labeled : Point { std::string name; Labeled() : Point{3, 4}, name{"l"} {} Labeled(int) : Point(), name(2, 'z') {} };
struct Named { std::string n; int k; }; struct Deep : Named { Deep() : Named{"deep", 5} {} Deep(int) : Named() {} };
struct Base { int n; Base(int k = 9) : n{k} {} }; struct Over : Base { using Self = Over; int m{3}; Over() : Base{} {} Over(int a) : Base{a}, m{a + 1} {} Over(long a) : Self(int(a) * 2) { ++m; } };
int cpp_test_entry() {
    { S s; printf("| "); } printf("\n"); try { S t("x"); } catch (int e) { printf("caught%d\n", e); }
    Box<std::string> a, b(std::string("q"), 2), c("r", 1L), d(c, 1); printf("%zu %zu %zu %s %zu\n", a.more.size(), b.more.size(), c.more.size(), d.value.c_str(), d.more.size());
    int n = 6; Mixed m(n); m.r++; printf("%d %d %d %.1f %d %d %s %d %s %c\n", m.data[0], m.data[1], m.data[2], m.d, m.c, n, m.s.c_str(), m.p.first, m.p.second.c_str(), m.byte);
    Labeled l, k(1); Deep e, f(1); printf("%d %d %s %d %d %s %s%d %s%d\n", l.x, l.y, l.name.c_str(), k.x, k.y, k.name.c_str(), e.n.c_str(), e.k, f.n.c_str(), f.k);
    Over o, p(4), q(5L); printf("%d%d %d%d %d %d\n", o.n, o.m, p.n, p.m, q.n, q.m);
  return recorded();
}
'''),
    ('constexpr-constructors-at-run-time', 2040074907, r'''
''' + RECORDER + r'''
class Kind { using value_type = const int *; public: constexpr Kind() = default; explicit constexpr Kind(value_type v) : value(v) { if (v == nullptr) missing(); } int read() const { return value == nullptr ? -1 : *value; } static void missing() { printf("missing "); } private: value_type value = nullptr; };
struct Pair { int n; constexpr Pair(int a, int b) : n(a * b) {} constexpr Pair(int a) : Pair(a, 3) {} };
struct Named : Pair { double d; const char *s; constexpr Named(int a, const char *t) : Pair(a), d(a / 2.0), s(t) {} };
struct Event { int total = 0; template<class S> int block(const S &s) { return total += s.id; } };
struct Stream { int id; template<class T> int wait(T &event) const { return event.block(*this); } template<class T> int twice(T &event) { return event.block(*this) + event.block(*this); } };
int cpp_test_entry() {
    int n = 8; Kind a, b(&n), c(nullptr); printf("%d %d %d\n", a.read(), b.read(), c.read());
    Pair p(2), q(4, 5); Named m(7, "seven"); printf("%d %d %d %.1f %s\n", p.n, q.n, m.n, m.d, m.s);
    Stream s{4}; Event e; printf("%d ", s.wait(e));
    int twice = s.twice(e); printf("%d %d\n", twice, e.total);
  return recorded();
}
'''),
    ('injected-names-of-bases', 82070799, r'''
template <class D, class U> struct Id { U v; constexpr explicit Id(U u) : v(u) {} constexpr U id() const { return v; } };
struct Crc final : Id<Crc, unsigned long> { constexpr Crc(unsigned long c) : Id(c) {} constexpr unsigned long sum() const { return Id::id() + this->Id::v; } };
struct B { int b = 1; };
namespace n { template <class T> struct B { T t = 7; B(T a) : t(a) {} B() {} static int size() { return sizeof(T); } }; struct P { int p; P(int a) : p(a) {} }; }
struct Two : n::B<int>, n::B<long> { Two() : B<int>(1), B<long>(2) {} int sum() { return B<int>::t * 10 + B<long>::t + B<long>::size(); } };
struct Mixed : n::B<char>, n::P { Mixed() : B{5}, P(6) {} B *self() { return this; } int both() { return P::p * 10 + B::size() + B<char>(4).t; } };
struct Hides : n::B<int> { int f() { B x; return x.t; } int g() { ::B y; return y.b; } };
struct Member : n::B<int> { int B = 3; int f() { return B; } };
struct Far : Hides { int f() { B<short> x(4); B y(5); return x.t * 10 + y.t + B::t; } };
template <class T> struct Derived : n::B<int> { T u; Derived(T a) : B(3), u(a) {} int f() { return B::t * 10 + u; } };
int cpp_test_entry() {
    static_assert(Crc(20).sum() == 40, "");
    Two two; Mixed mixed; int result = Crc(4).sum() * 100 + two.sum();
    result = result * 100 + mixed.self()->t + mixed.both();
    result = result * 100 + Hides().f() * 10 + Hides().g();
    return result * 10 + Member().f() + Far().f() + Derived<long>(4).f();
}
'''),
)
INVALID = (
    'struct S { int n; S() : S(1), n(2) {} S(int) {} };',
    'struct S { int n; S() : n{2.5} {} };',
    'struct S { int n; S() : n{1, 2} {} };',
    'struct M { explicit M(int) {} }; struct S { M m; S() : m{1.5} {} };',
    'struct A { int n; }; struct S : A { S() : A{1, 2} {} };',
    'struct A { A(int) {} }; struct S { int n; S() : A(1) {} };',
    'class S { S(int) {} }; struct T : S { T() : S(1) {} };',
    'struct S { int d[2]; S() : d{1, 2, 3} {} };',
    'struct S { const int c; S() {} };',
    'struct S { S(); }; S::S() : S() {}',
    'struct S { S() : S(1) {} S(int) : S() {} };',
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


def test_a_delegating_constructor_makes_a_constant():
    source = ('struct S { int n; constexpr S(int a, int) : n(a) {} constexpr S(int a) : S(a, 0) {} }; '
              'constexpr S s(1); static_assert(s.n == 1, "");')
    CppParser('arm64-apple-darwin').parse(units(source)[0][1])
