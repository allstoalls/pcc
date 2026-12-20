"""C++17 [string.view.cons], [string.view.access], [string.view.modifiers]."""

import pytest

from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.test_cpp_string_declaration import parse


HEADER = "#include <string_view>\n#include <string>\n#include <string_view>\n"
PROGRAMS = {
    "borrow": HEADER + """
int cpp_test_entry() {
    char text[5] = {'A', 'B', 0, 'C', 0};
    std::string_view short_view(text);
    std::string_view full(text, 4);
    if (short_view.size() != 2 || full.length() != 4 || full.data() != text) return 1;
    if (full[2] || full.back() != 'C') return 2;
    full.remove_prefix(1);
    full.remove_suffix(2);
    text[1] = 42;
    if (full.begin() != text + 1 || full.end() != text + 2) return 3;
    return full.front() == short_view.back() ? full[0] : 4;
}
""",
    "empty-and-search": HEADER + """
int cpp_test_entry() {
    std::string_view a;
    if (a.data() != nullptr || !a.empty() || a.begin() != a.end()) return 1;
    std::string_view b("xyxy");
    if (b.find('x') != 0 || b.find('x', 1) != 2) return 2;
    if (b.find('y', 4) != std::string_view::npos) return 3;
    b.swap(a);
    if (!b.empty() || a.front() != 'x' || a.back() != 'y') return 4;
    return a.end() - a.begin() + 38;
}
""",
    "wide": HEADER + """
int cpp_test_entry() {
    wchar_t values[4] = {1024, 42, 1024, 0};
    std::wstring_view s(values);
    if (s.size() != 3 || s.find(1024, 1) != 2) return 1;
    s.remove_prefix(1);
    return s.front();
}
""",
}


@pytest.mark.parametrize("target", [TARGET, "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
                                    "x86_64-pc-windows-msvc"])
def test_view_aliases_name_the_default_traits_specialization(target):
    parser = parse(HEADER + """
using Chars = std::basic_string_view<char, std::char_traits<char> >;
using Wide = std::basic_string_view<wchar_t>;
""", target)
    names = parser.scope.names
    std = names["std"].namespace_scope.names
    assert names["Chars"].dtype is std["string_view"].dtype
    assert names["Wide"].dtype is std["wstring_view"].dtype


@pytest.mark.parametrize("case", PROGRAMS)
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_native_view_borrows_the_input(case, tmp_path, monkeypatch):
    source = preprocess_cpp(PROGRAMS[case], target_triple=TARGET)
    assert run_owned_cpp([("view.cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.integration
@pytest.mark.parametrize("case", PROGRAMS)
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_view(case, tmp_path):
    assert run_reference_cpp([("view.cpp", PROGRAMS[case])], tmp_path) == 42
