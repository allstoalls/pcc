"""Variable templates in a function template's signature ([temp.over.link]).

The names are those of the Itanium C++ ABI, 5.1.6.1 (unresolved names).
"""
import re

import pytest

from pcc.frontends.cpp import CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)

PROGRAM = """
template<bool B, class T> struct only {}; template<class T> struct only<true, T> { typedef T type; };
template<bool B, class T> using only_t = typename only<B, T>::type;
namespace u {
template<class T> inline constexpr bool ok_v = sizeof(T) > 0;
namespace w { template<class T, class U> inline constexpr bool two_v = sizeof(T) >= sizeof(U); }
}
template<class T> inline constexpr bool g_v = true;
template<class To, class From>
only_t<sizeof(To) == sizeof(From) && u::ok_v<From> && u::ok_v<To>, To> bc(const From &f) { return To(f); }
template<class T> only_t<u::w::two_v<T, char> && ::g_v<T *>, T> b(T t) { return t; }
namespace u { template<class T> only_t<ok_v<T>, T> c(T t) { return t; } }
int cpp_test_entry() { return bc<int>(36u) + b(3) + u::c(3); }
"""
NAMES = {
    "_Z2bcIijEN4onlyIXaaaaeqstT_stT0_sr1uE4ok_vIS2_Esr1uE4ok_vIS1_EES1_E4typeERKS2_",
    "_Z1bIiEN4onlyIXaasr1u1wE5two_vIT_cEgs3g_vIPS1_EES1_E4typeES1_",
    "_ZN1u1cIiEEN4onlyIX4ok_vIT_EES2_E4typeES2_",
}


def test_symbol_names():
    parser = CppParser(TARGET)
    tree = parser.parse(PROGRAM)
    names = {node.decl.name for node in tree.ext if hasattr(node, "decl")}
    assert {name for name in names if re.match("_Z(2bc|1b|N1u1c)", name)} == NAMES


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_owned_result(tmp_path, monkeypatch):
    assert run_owned_cpp([("signature.cpp", PROGRAM)], tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_result(tmp_path):
    assert run_reference_cpp([("signature.cpp", PROGRAM)], tmp_path) == 42
