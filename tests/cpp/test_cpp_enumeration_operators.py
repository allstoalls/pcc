"""Operator functions for enumerations and for operands of dependent type.

N4659 [over.match.oper]/3, [over.oper]/6. Members and other functions take part in one overload resolution.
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
    ('operators', 1200135154, r'''
#include <type_traits>
#include <utility>
''' + RECORDER + r'''
enum class E : unsigned { a = 1, b = 2, c = 4 };
constexpr E operator|(E x, E y) { return E(unsigned(x) | unsigned(y)); }
constexpr E operator&(E x, E y) { return E(unsigned(x) & unsigned(y)); }
constexpr E operator~(E x) { return E(~unsigned(x)); }
constexpr bool operator!(E x) { return unsigned(x) == 0; }
inline E &operator|=(E &x, E y) { return x = x | y; }
inline E &operator++(E &x) { x = E(unsigned(x) * 2); return x; }
inline E operator++(E &x, int) { E old = x; ++x; return old; }
struct Base { enum fmt : unsigned { x = 1, y = 2 }; };
inline Base::fmt operator|(Base::fmt a, Base::fmt b) { return Base::fmt(unsigned(a) | unsigned(b)); }
int compared;
enum class Order { low = 1, high = 2 };
bool operator<(Order x, Order y) { ++compared; return int(x) > int(y); }
bool operator==(Order x, int y) { ++compared; return int(x) == y; }
enum Plain { one = 1, two = 2 };
struct FromPlain { int n; FromPlain(Plain e) : n(e) {} };
int operator|(FromPlain, FromPlain) { return 100; }
struct Sum { int v; };
inline Sum operator+(Order e, int k) { return Sum{int(e) + k}; }
namespace other {
enum class Tag { t = 1 };
struct Out { int n = 0; };
inline Out &operator<<(Out &o, Tag e) { o.n += int(e); return o; }
inline Tag operator-(Tag e) { return Tag(-int(e)); }
}
template<class T, class = std::enable_if_t<std::is_same<T, Order>::value>>
constexpr T operator|(T a, T b) { return T(int(a) | int(b)); }
struct Sink { int n = 0; Sink &operator<<(int k) { n += k; return *this; } };
template<class S, class T, class = std::enable_if_t<std::is_base_of<Sink, S>::value && !std::is_lvalue_reference<S>::value>>
inline S &&operator<<(S &&s, const T &t) { static_cast<Sink &>(s) << t; return std::move(s); }
struct A { int n; int operator+(int k) const { return n + k; } int operator-(const A &) { return 1; } };
int operator+(const A &a, const char *) { return a.n * 10; }
int operator+(const A &, double) { return 7; }
int operator-(const A &, const A &) { return 2; }
struct Q { int operator+(int) & { return 1; } int operator+(int) && { return 2; } };
int operator+(Q &&, long) { return 3; }
int cpp_test_entry() {
    constexpr E k = E::a | E::c;
    static_assert(unsigned(k) == 5, "");
    E x = E::a;
    x |= E::b;
    E y = x++;
    ++y;
    printf("%u %u %d %u\n", unsigned(x), unsigned(y), int(!x), unsigned(x & ~E::b));
    Base::fmt f = Base::x | Base::y;
    printf("%d %d %d %d\n", int(f), f + 1, f | 4, one | two);
    bool less = Order::high < Order::low;
    printf("%d %d %d %d %d\n", int(less), int(Order::high == 2), int(Order::low != Order::high), int(Order::low <= Order::high), compared);
    printf("%d %d %d\n", (Order::high + 4).v, int(Order::low | Order::high), 1 | 2);
    other::Out o;
    o << other::Tag::t << -other::Tag::t << other::Tag::t;
    printf("%d %d %d\n", o.n, (Sink() << 3).n, 1 << 2);
    A a{2};
    const A c{3};
    Q q;
    printf("%d %d %d %d %d\n", a + 1, a + "x", a + 1.5, a - a, c - a);
    printf("%d %d %d\n", q + 1, Q() + 1, Q() + 1L);
  return recorded();
}
'''),
)
INVALID = (
    'int operator|(int a, int b);',
    'struct S; int operator+(S *a, int b);',
    'enum class E { a }; int f() { return (int)(E::a | E::a); }',
    'enum class E { a }; enum class F { a }; E operator|(E, E); void f() { E::a | F::a; }',
    'enum E { a }; int operator+(E, double); int f() { return a + 1; }',
    'enum class E { a }; struct S { S(E); }; int operator|(S, S); int f() { return E::a | E::a; }',
    'struct A { int operator+(int k) const; }; int operator+(const A &, int); int f(A a) { return a + 1; }',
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
