"""std::common_type: the type of a conditional expression, a program's specializations, no type.

N4659 [meta.trans.other]/3.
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
    ('types-and-their-absence', 1071434060, r'''
#include <type_traits>
''' + RECORDER + r'''
struct S { S(int); }; struct B {}; struct D : B {}; struct N {}; struct W { long v; };
namespace std { template<> struct common_type<W, N> { using type = W; }; }
template<class V, class... T> struct has : std::false_type {}; template<class... T> struct has<std::void_t<typename std::common_type<T...>::type>, T...> : std::true_type {};
template<class A, class... T> constexpr bool is = std::is_same_v<A, std::common_type_t<T...>>;
static_assert(is<int, int>); static_assert(is<int, const int &>); static_assert(is<int, short, char>); static_assert(is<short, short, const short &>);
static_assert(is<double, int, long, double>); static_assert(is<unsigned, int, unsigned>); static_assert(is<long, int, long, short, char>);
static_assert(is<S, S, int>); static_assert(is<B, D, B>); static_assert(is<B, B &, D &>); static_assert(is<const int *, int *, const int *>); static_assert(is<int *, int *, decltype(nullptr)>);
static_assert(is<const char *, const char (&)[3], const char (&)[5]>); static_assert(is<void, void, void>); static_assert(is<W, W &, const N>); static_assert(is<bool, bool>); static_assert(is<int, bool, char>);
int cpp_test_entry() { printf("%d%d%d%d%d%d\n", has<void>::value, has<void, int, N>::value, has<void, N, N>::value, has<void, int, long, N>::value, has<void, W, N>::value, has<void, int *, char *>::value);
  return recorded();
}
'''),
)
INVALID = (
    '#include <type_traits>\nstruct A {}; std::common_type_t<A, int> *p;',
    '#include <type_traits>\nstd::common_type_t<> *p;',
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
