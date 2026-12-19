"""Signedness and floating-point type traits, executed and compared with a reference compiler.

N4659 [meta.unary.cat], [meta.unary.prop], [meta.trans.sign]. NumPy's radix
sort selects its key type this way. INVALID instantiations have no member type
in either library. GAPS are valid C++17 that this header does not specialize.
"""
import platform
import sys

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)

PROGRAM = '''#include <type_traits>
enum Plain { one };
struct Box { int n; };
template <class T> int traits() {
    return std::is_floating_point<T>::value + std::is_signed<T>::value * 2 + std::is_unsigned<T>::value * 4
         + std::is_integral<T>::value * 8 + std::is_floating_point_v<T> * 16 + std::is_signed_v<T> * 32;
}
template <class T> int sign(T x) {
    using U = typename std::make_unsigned<T>::type;
    using S = typename std::make_signed<T>::type;
    return (int)((U)x % 1000) + (U(0) - 1 > 0) * 1000 + (S(0) - 1 < 0) * 2000
         + (sizeof(U) == sizeof(T)) * 4000 + std::is_unsigned<U>::value * 8000;
}
int cpp_test_entry() {
    long total = 0;
    total = total * 3 + traits<bool>();
    total = total * 3 + traits<char>();
    total = total * 3 + traits<signed char>();
    total = total * 3 + traits<unsigned char>();
    total = total * 3 + traits<short>();
    total = total * 3 + traits<unsigned>();
    total = total * 3 + std::is_signed<const long>::value;
    total = total * 3 + traits<unsigned long long>();
    total = total * 3 + traits<float>();
    total = total * 3 + std::is_floating_point<const double>::value;
    total = total * 3 + traits<long double>();
    total = total * 3 + std::is_floating_point<int *>::value + std::is_signed<Plain>::value * 2
          + std::is_signed<Box>::value * 4 + std::is_signed<wchar_t>::value * 8
          + std::is_signed<int *>::value * 16 + std::is_floating_point<Box>::value * 32;
    total = total * 3 + sign((signed char)-3) + sign((short)-300) + sign(-70000) + sign(-5L)
          + sign(7ull) + sign((unsigned char)200) + sign((char)65);
    static_assert(std::is_same<std::make_unsigned<const int>::type, const unsigned>::value, "const is kept");
    static_assert(std::is_same_v<std::make_signed<unsigned long>::type, long>, "long keeps its rank");
    return (int)(total % 1000003);
}
'''
EXPECTED = 946432
HEADER = '#include <type_traits>\nenum E { a };\n'
INVALID = ('make_unsigned<bool>', 'make_unsigned<float>', 'make_signed<int *>')
GAPS = ('make_unsigned<E>', 'make_signed<wchar_t>')


def units(source):
    return (('signs.cpp', source),)


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_traits_run_natively_with_owned_compile_assemble_and_link(tmp_path, monkeypatch):
    target = 'arm64-apple-darwin'
    source = preprocess_cpp(PROGRAM, target_triple=target, source_name='signs.cpp')
    assert run_owned_cpp(units(source), tmp_path, monkeypatch) == EXPECTED


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(tmp_path):
    expected = EXPECTED
    if sys.platform == "linux" and platform.machine().lower() in ("aarch64", "arm64"):
        # The AArch64 Linux ABI makes char and wchar_t unsigned. The char
        # term changes from 42 to 12 with eleven multiplications remaining.
        # The wchar_t term loses its signed bit with one remaining.
        expected = (EXPECTED - 30 * 3**11 - 8 * 3) % 1000003
    assert run_reference_cpp(units(PROGRAM), tmp_path) == expected


@pytest.mark.parametrize("target,plain,wide", (
    ("arm64-apple-darwin", True, True),
    ("x86_64-unknown-linux-gnu", True, True),
    ("aarch64-unknown-linux-gnu", False, False),
    ("x86_64-pc-windows-msvc", True, False),
))
def test_character_traits_follow_the_target_abi(target, plain, wide):
    source = "#include <type_traits>\n"
    for spelling, signed in (("char", plain), ("wchar_t", wide)):
        source += f'static_assert(std::is_signed<{spelling}>::value == {int(signed)}, "signed");\n'
        source += f'static_assert(std::is_unsigned<{spelling}>::value == {int(not signed)}, "unsigned");\n'
    parser = CppParser(target)
    parser.parse(preprocess_cpp(source, target_triple=target, source_name="signs.cpp"), "signs.cpp")


@pytest.mark.parametrize('target', ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu', 'x86_64-pc-windows-msvc'))
@pytest.mark.parametrize('trait', INVALID + GAPS)
def test_a_missing_member_type_is_diagnosed(trait, target):
    source = preprocess_cpp(HEADER + 'using X = std::' + trait + '::type;\n', target_triple=target,
                            source_name='missing.cpp')
    with pytest.raises(CppDiagnostic):
        CppParser(target_triple=target).parse(source)


@pytest.mark.parametrize('trait,valid', [(trait, False) for trait in INVALID] + [(trait, True) for trait in GAPS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(trait, valid, tmp_path):
    rejected, output = reference_rejects(units(HEADER + 'using X = std::' + trait + '::type;\n'), tmp_path)
    assert rejected is not valid, output
