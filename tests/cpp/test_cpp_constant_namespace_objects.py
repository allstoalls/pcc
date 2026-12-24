"""Namespace objects whose constexpr constructor gives them their value before any code runs.

N4659 [basic.start.static]/2: an earlier object with a dynamic initializer already reads them.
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
    ('values-before-dynamic-initialization', 1426076483, r'''
#include <atomic>
''' + RECORDER + r'''
struct Early { int seen; Early(); };
Early early;
std::atomic<int> counter{41};
static std::atomic<long long> wide(1LL << 40);
std::atomic<bool> flag{true};
std::atomic<int> zero;
struct Unit { int v = 7; char c; constexpr Unit() : c('u') {} constexpr Unit(int x, char y = 'd') : v(x), c(y) {} Unit(const Unit &o) : v(o.v), c(o.c) {} };
Unit first, second(3), third{4, 't'}, fourth = 5;
static Unit fifth = Unit(6, 'f');
template<class T> struct Holder { T v; constexpr Holder(T x) noexcept : v(x) {} Holder(const Holder &) = delete; int get() const { return int(v) + 1; } };
Holder<short> holder(9);
Early::Early() : seen(counter.load() + second.v + third.v + fourth.v + holder.get()) { counter.fetch_add(1); first.v = 70; }
int cpp_test_entry() {
    printf("%d %d %lld %d %d\n", early.seen, counter.load(), wide.load(), int(flag.load()), zero.load());
    printf("%d%c %d%c %d%c %d%c %d%c %d\n", first.v, first.c, second.v, second.c, third.v, third.c, fourth.v, fourth.c, fifth.v, fifth.c, holder.get());
    second.v = 30; counter.store(-1); printf("%d %d\n", second.v, counter.load());
  return recorded();
}
'''),
)
INVALID = (
    'struct S { int v; explicit constexpr S(int x) : v(x) {} S(const S &o) : v(o.v) {} }; S s = 3;',
    'struct S { int v; constexpr S(int x) : v(x) {} S(const S &o) : v(o.v) {} }; S s{2.5};',
)
GAPS = (
    ('int g(); struct S { int v; constexpr S(int x) : v(x) {} S(const S &o) : v(o.v) {} }; S s(g());', 'cpp.unsupported.dynamic-initialization'),
    ('struct S { int v; constexpr S(int x) : v(x + 1) {} S(const S &o) : v(o.v) {} }; S s(3);', 'cpp.unsupported.dynamic-initialization'),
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
