"""Target scalar alignment from the C++17 <cstddef> and C compatibility headers."""
import pytest

from pcc.frontends.cpp import CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)


SOURCE = """
#include <cstddef>
#include <stddef.h>
#include <type_traits>
static_assert(std::is_same<std::max_align_t, long double>::value, "Darwin identity");
static_assert(std::is_same<max_align_t, std::max_align_t>::value, "same declaration");
static_assert(sizeof(max_align_t) == 8, "Apple arm64");
static_assert(alignof(std::max_align_t) == 8, "Apple arm64");
int cpp_test_entry() {
    return 4 * sizeof(std::max_align_t) + alignof(max_align_t) + 2;
}
"""


def test_darwin_alignment_type_follows_target():
    parser = CppParser(target_triple=TARGET)
    parser.parse(preprocess_cpp(SOURCE, target_triple=TARGET))
    assert parser.scope.names["max_align_t"].dtype == "long double"


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_source_group(legacy="cpp-darwin-native", name="cpp-darwin-owned")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_alignment_with_owned_headers(tmp_path, monkeypatch):
    source = preprocess_cpp(SOURCE, target_triple=TARGET, source_name="align.cpp")
    assert run_owned_cpp((("align.cpp", source),), tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_source_group(legacy="cpp-darwin-native", name="cpp-darwin-owned")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or REFERENCE_UNAVAILABLE)
def test_alignment_with_independent_platform_headers(tmp_path):
    assert run_reference_cpp((("align.cpp", SOURCE),), tmp_path) == 42


def test_linux_sysv_max_align_t_matches_its_abi():
    triple = "x86_64-unknown-linux-gnu"
    source = """
#include <cstddef>
#include <stddef.h>
#include <type_traits>
static_assert(std::is_same<max_align_t, std::max_align_t>::value, "same declaration");
static_assert(sizeof(std::max_align_t) == 32, "SysV Linux size");
static_assert(alignof(max_align_t) == 16, "SysV Linux alignment");
"""
    CppParser(target_triple=triple).parse(preprocess_cpp(source, target_triple=triple))
