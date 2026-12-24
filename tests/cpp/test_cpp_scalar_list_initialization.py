"""Braced lists that initialize pointers, enumerations and scalars with static storage.

N4659 [dcl.init.list]/3 and /3.8, [expr.type.conv]/2.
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
    ('lists', 772233773, r'''
#include <cstddef>
''' + RECORDER + r'''
enum class Kind : unsigned char { None, Small, Large = 200 };
enum Plain { P0, P1, P2 };
enum class Code { Ok, Bad = 7 };
struct Base { int b; }; struct Derived : Base { int d; };
int source() { static int n{40}; return ++n; }
int a{2}, b = {3}, zero{};
const long k{4}; constexpr int bound{5}; static unsigned char c{200};
float x{1.5}; double d{}; constexpr double e = {2.5};
int *p{&a}; int *none{}; const char *text{"abc"}; int twice(int v) { return v * 2; } int (*step)(int){twice};
Kind kind{Kind::Large}, number{200}, empty{}; const Code code{7}; Plain plain = {P2};
int early{source()}, later = {source()};
struct Members {
    static constexpr int size{bound + 1}; static constexpr double half{0.5}; static constexpr Kind small{1}; static const int plus{9};
    Kind held{Kind::Small}; int *where{}; Plain level; Members() : level{P1} {}
};
template<class T> struct Traits { static constexpr T unit{1}; static constexpr bool wide{sizeof(T) > 4}; };
template<class T> constexpr T three{3};
template<class T> bool vacant(T v) { return v == T{}; }
template<class T, class U> T made(U v) { return T{v}; }
template<class T, class = void> struct Shows { static constexpr int value{0}; };
template<class T> struct Shows<T, decltype((void)(T{} == T{}))> { static constexpr int value{1}; };
Code back(bool bad) { if (bad) return {Code::Bad}; return {}; }
int cpp_test_entry() {
    int array[bound]{}; constexpr int local{3}, next{local + 1}; constexpr const char *name{"local"}; Derived derived{}; derived.b = 11;
    printf("%d %d %d %ld %d %.1f %.1f %.1f %d %d %s %d\n", a, b, zero, k, int(c), x, d, e, *p, none == nullptr, text, step(21));
    printf("%d %d %d %d %d %d %d\n", int(kind), int(number), int(empty), int(code), int(plain), early, later);
    Members m; printf("%d %.1f %d %d %d %d %d\n", Members::size, Members::half, int(Members::small), Members::plus, int(m.held), m.where == nullptr, int(m.level));
    printf("%d %d %d %ld\n", Traits<int>::unit, int(Traits<int>::wide), int(Traits<long>::wide), three<int> + three<long>);
    printf("%d %d %d %d %d\n", vacant(p), vacant(none), vacant(Kind::None), vacant(Code::Bad), vacant(nullptr));
    printf("%d %d %d %d\n", *made<const int *>(p), made<Base *>(&derived)->b, int(made<Kind>((unsigned char)77)), made<const char *>("xyz")[1]);
    printf("%d %d %d\n", Shows<const char *>::value, Shows<Kind>::value, Shows<Base>::value);
    Kind first{Kind::Small}, second{250}; Code third{}; const Plain fourth{P1}; printf("%d %d %d %d %d %d\n", int(first), int(second), int(third), int(fourth), int(back(true)), int(back(false)));
    printf("%d %d %s %zu %d\n", local, next, name, sizeof array, int(std::byte{9}));
  return recorded();
}
'''),
)
INVALID = (
    'enum class E : unsigned char {}; E e{300};',
    'enum class E : unsigned char {}; E f(int x) { return E{x}; }',
    'enum class E { A }; int f() { E e = {1}; return int(e); }',
    'enum U { A, B }; int f() { U e{1}; return e; }',
    'enum class E { A }; enum class F { B }; E e{F::B};',
    'enum class E { A }; int f() { E e{E::A, E::A}; return int(e); }',
    'using P = int *; int *f() { return P{1}; }',
    'using P = int *; int *f(const int *p) { return P{p}; }',
    'int a{1, 2};',
    'long g(); int a{g()};',
    'struct S { static constexpr int k{1.5}; };',
    'int f() { constexpr int k{2.0}; return k; }',
)
GAPS = (
    ('int f() { constexpr int a(1); return a; }', 'cpp.unsupported.constexpr-objects'),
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
