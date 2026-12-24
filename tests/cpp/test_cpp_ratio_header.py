"""<ratio>: normalized fractions, their arithmetic without overflow, and their order.

N4659 [ratio].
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
    ('arithmetic-and-order', 2127634164, r'''
#include <ratio>
''' + RECORDER + r'''
template<class R> void show() { printf("%lld/%lld ", (long long)R::num, (long long)R::den); }
using Third = std::ratio<1, 3>;
using Big = std::ratio<9223372036854775807, 2>;
using Near = std::ratio<9223372036854775806, 9223372036854775807>;
static_assert(std::is_same<std::ratio<4, -6>::type, std::ratio<-2, 3>>::value, "normalized");
static_assert(std::ratio_equal<std::ratio<2, 4>, std::ratio<1, 2>>::value, "equal");
int cpp_test_entry() {
    show<std::ratio<4, -6>>(); show<std::ratio<0, 5>>(); show<std::ratio<-7, -21>>(); printf("\n");
    show<std::ratio_add<Third, std::ratio<1, 6>>>(); show<std::ratio_subtract<Third, std::ratio<1, 2>>>();
    show<std::ratio_multiply<std::ratio<3, 4>, std::ratio<-2, 9>>>(); show<std::ratio_divide<Third, std::ratio<-2, 9>>>();
    printf("\n");
    show<std::ratio_multiply<std::exa, std::atto>>(); show<std::ratio_add<std::nano, std::giga>>();
    show<std::ratio_multiply<Big, std::ratio<2, 9223372036854775807>>>(); printf("\n");
    printf("%d%d%d%d%d%d", std::ratio_less_v<Third, std::ratio<1, 2>>, std::ratio_less_v<std::ratio<-1, 2>, std::ratio<-1, 3>>,
           std::ratio_less_v<Third, Third>, std::ratio_less_v<Near, std::ratio<1>>, std::ratio_less_v<Big, Near>,
           std::ratio_less_v<std::ratio<9223372036854775805, 9223372036854775806>, Near>);
    printf("%d%d%d%d\n", std::ratio_less_equal_v<Third, Third>, std::ratio_greater_v<Big, std::exa>,
           std::ratio_greater_equal_v<Third, Big>, std::ratio_not_equal_v<Third, std::ratio<3, 9>>);
    show<std::atto>(); show<std::femto>(); show<std::pico>(); show<std::micro>(); show<std::milli>(); printf("\n");
    show<std::centi>(); show<std::deci>(); show<std::deca>(); show<std::hecto>(); show<std::kilo>(); printf("\n");
    show<std::mega>(); show<std::tera>(); show<std::peta>(); printf("\n");
  return recorded();
}
'''),
)
INVALID = (
    '#include <ratio>\nusing R = std::ratio<1, 0>; int f() { return R::num; }',
    '#include <ratio>\nusing R = std::ratio_divide<std::ratio<1>, std::ratio<0>>; R r;',
    '#include <ratio>\nusing R = std::ratio_multiply<std::exa, std::exa>; R r;',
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
