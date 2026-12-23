"""<limits>, <cfloat> and the infinity and NaN builtins.

C++17 [numeric.limits], [cfloat.syn]; [expr]/4 for the constant expressions.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.constants import KNOWN
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)

LINUX_X86, LINUX_ARM = "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"
WINDOWS, DARWIN = "x86_64-pc-windows-msvc", TARGET
# long bits, char is signed, long double mantissa bits and largest exponent
TARGETS = (
    (LINUX_X86, 64, True, 64, 16384),
    (LINUX_ARM, 64, False, 113, 16384),
    (WINDOWS, 32, True, 53, 1024),
    (DARWIN, 64, True, 53, 1024),
)
HEADERS = "#include <limits>\n#include <cfloat>\n#include <limits>\n"

PROGRAMS = {
    "numeric-limits": """
#include <climits>
#include <cstdint>
template<class T> constexpr T top() { return std::numeric_limits<T>::max(); }
template<class T> bool is_top(T v) { return v == std::numeric_limits<T>::max(); }
static_assert(std::numeric_limits<int>::max() == INT_MAX && std::numeric_limits<int>::min() == INT_MIN, "int");
static_assert(std::numeric_limits<char>::max() == CHAR_MAX && std::numeric_limits<char>::min() == CHAR_MIN, "char");
static_assert(std::numeric_limits<uint64_t>::digits == 64 && std::numeric_limits<uint64_t>::digits10 == 19, "u64");
static_assert(std::numeric_limits<int64_t>::digits10 == 18 && std::numeric_limits<int64_t>::lowest() == LLONG_MIN, "i64");
static_assert(std::numeric_limits<const int>::digits == 31 && std::numeric_limits<const volatile float>::digits == 24, "cv");
static_assert(!std::numeric_limits<bool>::is_modulo && std::numeric_limits<bool>::digits == 1, "bool");
static_assert(std::numeric_limits<double>::infinity() > DBL_MAX && std::numeric_limits<float>::lowest() == -FLT_MAX, "floating");
struct Other {};
static_assert(!std::numeric_limits<Other>::is_specialized, "primary");
constexpr float inf = std::numeric_limits<float>::infinity();
int cpp_test_entry() {
    double nan = std::numeric_limits<double>::quiet_NaN();
    float least = std::numeric_limits<float>::denorm_min();
    if (nan == nan || !(-inf < std::numeric_limits<float>::lowest())) return 1;
    if (!(least > 0) || least / 2 != 0) return 2;
    if (!is_top(INT_MAX) || !is_top<unsigned char>(255) || top<short>() != 32767) return 3;
    return std::numeric_limits<long double>::epsilon() == LDBL_EPSILON ? 42 : 4;
}
""",
    "builtins": """
constexpr float a = __builtin_inff();
constexpr double b = -a;
constexpr double c = b - 1.0;
constexpr double q = __builtin_nan("");
constexpr long double l = __builtin_huge_vall();
static_assert(a > __FLT_MAX__ && b < -__DBL_MAX__ && q != q && c == b, "special values");
struct Limits {
    static constexpr double top() noexcept { return __builtin_huge_val(); }
    static constexpr float inf = __builtin_huge_valf();
    static constexpr double nan = __builtin_nan("");
};
double table[2] = {__builtin_inf(), -__builtin_inf()};
int cpp_test_entry() {
    float p = Limits::inf;
    double n = Limits::nan;
    if (p != a || n == n || !(Limits::top() > __DBL_MAX__)) return 1;
    return table[0] > 1e308 && table[1] < -1e308 && l > __LDBL_MAX__ ? 42 : 2;
}
""",
}


def values(target, expressions):
    headers = "#include <cfloat>\n" if target == WINDOWS else HEADERS
    source = headers + "".join("constexpr long long v%d = %s;" % row for row in enumerate(expressions))
    parser = CppParser(target_triple=target)
    parser.parse(preprocess_cpp(source, target_triple=target))
    facts = [parser.scope.names["v%d" % index].constant_fact for index in range(len(expressions))]
    assert all(fact.status == KNOWN for fact in facts)
    return [fact.value for fact in facts]


@pytest.mark.parametrize("target,long_bits,signed_char,mantissa,exponent", TARGETS)
def test_cfloat_follows_the_target(target, long_bits, signed_char, mantissa, exponent):
    assert values(target, ("LDBL_MANT_DIG", "LDBL_MAX_EXP", "DBL_DIG", "FLT_RADIX")) == [mantissa, exponent, 15, 2]


# The member functions of a class need weak definitions, which the Windows target lacks.
@pytest.mark.parametrize("target,long_bits,signed_char,mantissa,exponent", [row for row in TARGETS if row[0] != WINDOWS])
def test_numeric_limits_follow_the_target(target, long_bits, signed_char, mantissa, exponent):
    assert values(target, (
        "std::numeric_limits<long>::max()", "std::numeric_limits<long>::min()",
        "std::numeric_limits<char>::is_signed", "std::numeric_limits<char>::max()",
        "std::numeric_limits<int>::traps", "std::numeric_limits<double>::traps",
        "std::numeric_limits<long double>::digits", "std::numeric_limits<long double>::max_exponent",
    )) == [
        (1 << long_bits - 1) - 1, -(1 << long_bits - 1), int(signed_char), 127 if signed_char else 255,
        int(target.startswith("x86_64")), 0, mantissa, exponent,
    ]


def test_binary128_values_are_diagnosed():
    with pytest.raises(CppDiagnostic) as error:
        values(LINUX_ARM, ("std::numeric_limits<long double>::max() > 0",))
    assert error.value.code == "cpp.no-member"


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("case", PROGRAMS)
def test_owned_program(case, tmp_path, monkeypatch):
    source = preprocess_cpp(HEADERS + PROGRAMS[case], target_triple=TARGET, source_name="limits.cpp")
    assert run_owned_cpp([("limits.cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("case", PROGRAMS)
def test_reference_program(case, tmp_path):
    assert run_reference_cpp([("limits.cpp", HEADERS + PROGRAMS[case])], tmp_path) == 42


@pytest.mark.parametrize("source,code", (
    ("double n = __builtin_nan(\"1\");", "cpp.unsupported.nan-payload"),
    ("constexpr int n = __builtin_inf();", None),
    ("constexpr double n = __builtin_inf() - __builtin_inf();", None),
    (HEADERS + "float n = std::numeric_limits<float>::signaling_NaN();", None),
))
def test_values_without_a_meaning_are_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple=TARGET).parse(preprocess_cpp(source, target_triple=TARGET))
    assert code in (None, error.value.code)
