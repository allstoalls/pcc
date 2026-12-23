"""C++17 [optional.ctor], [optional.observe] and [optional.mod]."""

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only


HEADER = """
#include <optional>
#include <optional>
"""
PROGRAMS = {
    "engagement": HEADER + """
int cpp_test_entry() {
    std::optional<int> a;
    std::optional<int> b(0);
    if (a || a.has_value() || !b || *b != 0) return 1;
    int &held = a.emplace(37);
    if (&held != &*a) return 2;
    held += 5;
    a.swap(b);
    if (!a || *a != 0 || *b != 42) return 3;
    a.reset();
    a.reset();
    a.swap(b);
    if (b || !a.has_value()) return 4;
    a.swap(a);
    return *a;
}
""",
    "fallback": HEADER + """
int calls = 0;
int fallback() { ++calls; return 7; }
int cpp_test_entry() {
    const std::optional<double> a(35.75);
    const std::optional<double> b;
    if (*a != 35.75 || b.has_value()) return 1;
    double first = a.value_or(fallback());
    double second = b.value_or(fallback());
    if (first != 35.75 || second != 7.0 || calls != 2) return 2;
    return static_cast<int>(first + second);
}
""",
    "false-is-present": HEADER + """
int cpp_test_entry() {
    std::optional<bool> flag(false);
    if (!flag || !flag.has_value() || *flag) return 1;
    *flag = true;
    if (!*flag) return 2;
    flag.reset();
    if (flag || flag.value_or(false)) return 3;
    return flag.value_or(true) ? 42 : 4;
}
""",
}


@pytest.mark.parametrize("name", PROGRAMS)
def test_arithmetic_optional_owned_linux(name, owned_only):
    source = preprocess_cpp(PROGRAMS[name], target_triple="x86_64-unknown-linux-gnu",
                            source_name="engaged.cpp")
    units = [("engaged.cpp", source)]
    assert compile_host_cpp(units).objects == compile_host_cpp(units).objects


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_arithmetic_optional_darwin(name, tmp_path, monkeypatch):
    source = preprocess_cpp(PROGRAMS[name], target_triple=TARGET, source_name="engaged.cpp")
    assert run_owned_cpp([("engaged.cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_reference_arithmetic_optional(name, tmp_path):
    assert run_reference_cpp([("engaged.cpp", PROGRAMS[name])], tmp_path) == 42


@pytest.mark.parametrize(("body", "code"), [
    ("std::optional<Payload> p;", "cpp.static-assertion-failed"),
    ("std::optional<const int> p;", "cpp.static-assertion-failed"),
    ("std::optional<int&> p;", "cpp.static-assertion-failed"),
    ("std::optional<void> p;", "cpp.static-assertion-failed"),
    ("std::optional<int> p; p.value();", "cpp.no-member"),
    ("const std::optional<int> p(8); *p = 1;", "cpp.const-assignment"),
    # [over.match.conv]/1: the conversion to bool is explicit.
    ("std::optional<int> p; bool x = p;", "cpp.invalid-conversion"),
])
def test_unsupported_optional_domains_are_diagnosed(body, code):
    source = HEADER + "struct Payload { ~Payload() {} }; void test() {" + body + "}"
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(preprocess_cpp(source, target_triple=TARGET))
    assert error.value.code == code
