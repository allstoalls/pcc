"""C++17 [alg.min.max] binary overloads with retained reference identity."""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp


CASES = {
    "alignment": """
#include <cstddef>
int cpp_test_entry() {
    std::size_t align = 2;
    align = std::max(align, alignof(std::max_align_t));
    return align == alignof(std::max_align_t) ? 42 : 1;
}
""",
    "first-equal": """
int cpp_test_entry() {
    int a = 7;
    int b = 7;
    if (&std::max(a, b) != &a || &std::min(b, a) != &b) return 1;
    const int& ref = std::max(a, b);
    a = 42;
    if (&std::max(b, a) != &a || &std::min(a, b) != &b) return 2;
    return ref;
}
""",
    "nested": """
int count = 0;
int next(int n) { ++count; return n; }
int cpp_test_entry() {
    int n = std::max(next(1), std::min(next(42), next(50)));
    return count == 3 ? n : 1;
}
""",
    "const-input": """
int cpp_test_entry() {
    const int a = 43;
    int b = 42;
    if (&std::max(a, b) != &a) return 1;
    return std::min(b, a);
}
""",
    "two-live-temporaries": """
const int& borrow(const int& value) { return value; }
int read_both(const int& a, const int& b) {
    if (&a == &b) return 1;
    return a + b;
}
int cpp_test_entry() {
    if (read_both(borrow(21), borrow(21)) != 42) return 2;
    return read_both(borrow(17), borrow(25));
}
""",
    "member-short-circuit": """
int count = 0;
int next(int n) { ++count; return n; }
struct Holder {
    const int& borrow(const int& value) const { return value; }
};
int cpp_test_entry() {
    Holder h;
    int sum = 0;
    for (int i = 0; i < 3; ++i) {
        if (i == 0 && h.borrow(next(0))) return 1;
        sum += h.borrow(next(i + 13));
    }
    return count == 4 ? sum : 2;
}
""",
}


def unit(name, target):
    source = "#include <algorithm>\n" + CASES[name]
    return (("choose.cpp", preprocess_cpp(source, target_triple=target, source_name="choose.cpp")),)


@pytest.mark.parametrize("name", CASES)
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_source_group(legacy="cpp-darwin-native", name="cpp-darwin-owned")
def test_choose_native(name, tmp_path, monkeypatch):
    assert run_owned_cpp(unit(name, TARGET), tmp_path, monkeypatch) == 42


@pytest.mark.parametrize("name", CASES)
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.xdist_group(name="cpp-darwin-native")
def test_choose_reference(name, tmp_path):
    assert run_reference_cpp((("choose.cpp", "#include <algorithm>\n" + CASES[name]),), tmp_path) == 42


@pytest.mark.parametrize("name", [name for name in CASES if name != "alignment"])
def test_choose_stable_elf(name):
    units = unit(name, "x86_64-unknown-linux-gnu")
    assert compile_host_cpp(units) == compile_host_cpp(units)


@pytest.mark.parametrize("call,code", [
    ("std::max(1, 2L)", "cpp.no-viable-overload"),
    ("std::min(1, 2) = 0", "cpp.const-assignment"),
])
def test_invalid_calls_are_rejected(call, code):
    source = "#include <algorithm>\nvoid f(){ " + call + "; }"
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(preprocess_cpp(source, target_triple=TARGET))
    assert error.value.code == code
