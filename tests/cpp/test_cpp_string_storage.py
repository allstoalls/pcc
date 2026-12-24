"""N4659 [basic.string], [string.cons], [string.append], [string.accessors]."""

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.cpp import CppDiagnostic
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.test_cpp_owned_execution import owned_only
from tests.cpp.test_cpp_string_declaration import parse


HEADER = "#include <string>\n#include <string>\n"
PROGRAMS = {
    "pointer-assignment": HEADER + """
int order = 0;
const char *right(const std::string &s) { order = order * 10 + 1; return s.c_str() + 2; }
std::string &left(std::string &s) { order = order * 10 + 2; return s; }
int cpp_test_entry() {
    std::string text;
    text = "abcde";
    std::string &result = (left(text) = right(text));
    if (order != 12 || &text != &result) return 1;
    if (text.size() != 3 || text[0] != 'c' || text[2] != 'e') return 2;
    return 42;
}
""",
    "lifetime": HEADER + """
int cpp_test_entry() {
    std::string result;
    if (!result.empty() || result.size() || result.c_str()[0]) return 1;
    {
        char local[] = "alpha";
        std::string first(local);
        local[0] = 'x';
        if (first[0] != 'a') return 2;
        std::string second(first);
        second.front() = 'o';
        if (first.front() != 'a' || second.front() != 'o') return 3;
        std::string &assigned = (result = second);
        second.clear();
        if (&assigned != &result || result.size() != 5 || result.front() != 'o') return 4;
    }
    result = result;
    const std::string &c = result;
    if (c.c_str()[5] != 0 || c.back() != 'a' || c.data() != &c[0]) return 5;
    if (c.data() != &*c.begin() || c.end() - c.begin() != 5) return 6;
    return c.length() + 37;
}
""",
    "search-and-substring": HEADER + """
static std::string file_name(const std::string &path) {
    const size_t slash = path.find_last_of("/\\\\");
    if (slash == std::string::npos) return path;
    return path.substr(slash + 1);
}
static bool same(const char *a, const std::string &b) {
    size_t i = 0;
    for (; a[i]; ++i) if (i >= b.size() || a[i] != b[i]) return false;
    return i == b.size() && b.c_str()[i] == 0;
}
int cpp_test_entry() {
    if (!same("c.cc", file_name("a/b/c.cc")) || !same("q.cc", file_name("a/w\\\\q.cc"))) return 1;
    if (!same("plain", file_name("plain")) || !same("", file_name("dir/"))) return 2;
    const std::string s("abcabc");
    if (s.find_last_of('b') != 4 || s.find_last_of('b', 3) != 1 || s.find_last_of('z') != s.npos) return 3;
    if (s.find_last_of("ac", 2) != 2 || s.find_last_of("xyc", 5, 2) != std::string::npos) return 4;
    if (s.find_last_of(std::string("a"), 100) != 3 || s.find_last_of("") != s.npos) return 5;
    if (std::string().find_last_of('a') != s.npos || s.find_last_of('a', 0) != 0) return 6;
    if (!same("cab", s.substr(2, 3)) || !same("bc", s.substr(4, 9)) || !same("abcabc", s.substr())) return 7;
    if (s.substr(6).size() || s.substr(1, 0).size()) return 8;
    std::string joined = s.substr(0, 1) += s.substr(5);
    joined = joined.substr(1);
    joined = "x" + joined.size();
    return same("", joined) ? 42 : 9;
}
""",
    "alias": HEADER + """
int cpp_test_entry() {
    std::string a("abc");
    a.append(a.data() + 1, 2);
    if (a.size() != 5 || a[3] != 'b' || a[4] != 'c') return 1;
    a.reserve(24);
    if (a.capacity() < 24 || a.c_str()[5]) return 2;
    a.append(a.data() + 2, 4);
    if (a.size() != 9 || a[5] != 'c' || a[6] != 'b' || a[7] != 'c') return 3;
    if (a[8] != 0 || a.c_str()[9]) return 4;
    a.pop_back();
    a.push_back('!');
    a.append(a);
    if (a[17] != '!' || a.size() != 18 || a.c_str()[18]) return 5;
    a += a;
    a += "five!";
    a += '.';
    if (a.back() != '.' || a.c_str()[42]) return 6;
    return a.size();
}
""",
    "counted": HEADER + r"""
int cpp_test_entry() {
    std::string text("ab\0cd", 5);
    if (text.length() != 5 || text[2] != 0 || text[4] != 'd' || text[5] != 0) return 1;
    std::string other;
    other.swap(text);
    if (!text.empty() || text.data()[0]) return 2;
    for (int i = 0; i < 37; ++i) other.push_back('x');
    return other.size();
}
""",
    "comparison": HEADER + r"""
int cpp_test_entry() {
    std::string a("abc"), b("abd"), high("\xff"), low("a");
    const char *p = "abc";
    if (!(a == p) || a == b || !(p == a) || a != "abc" || !(a != b)) return 1;
    if (!(a < b) || b < a || !(a <= p) || !(b > a) || !(a >= p) || !("abcd" > a) || !("ab" < a)) return 2;
    if (!(high > low) || a.compare("ab") <= 0 || a.compare("abcd") >= 0 || a.compare(b) >= 0) return 3;
    const wchar_t xy[3] = {120, 121, 0}, xz[3] = {120, 122, 0};
    std::wstring w(xy);
    return w == xy && w < std::wstring(xz) ? 42 : 4;
}
""",
    "wide": HEADER + """
int cpp_test_entry() {
    std::wstring w;
    w.push_back(42);
    w.push_back(1024);
    std::wstring copy(w);
    w.clear();
    if (copy.size() != 2 || copy[1] != 1024 || copy[2] != 0 || w.size() != 0) return 1;
    return copy[0];
}
""",
}


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_string_lifetime_darwin(name, tmp_path, monkeypatch):
    source = preprocess_cpp(PROGRAMS[name], target_triple=TARGET, source_name="storage.cpp")
    assert run_owned_cpp([("storage.cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_string_lifetime_reference(name, tmp_path):
    assert run_reference_cpp([("storage.cpp", PROGRAMS[name])], tmp_path) == 42


@pytest.mark.parametrize("target", ["x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"])
@pytest.mark.parametrize("name", PROGRAMS)
def test_owned_string_linux_object(name, target, owned_only):
    evaluator = CEvaluator(target_triple=target, backend="self")
    units = evaluator.compile_translation_units(
        [TranslationUnit("storage.cpp", None, PROGRAMS[name])], use_compile_cache=False,
        use_system_cpp=False, frontend_opt_level=0,
    )
    ir = units[0][1]
    obj = emit_owned_object(ir, target)
    assert obj[:4] == b"\x7fELF" and obj == emit_owned_object(ir, target)


@pytest.mark.parametrize("decl,code", [
    ("std::basic_string<int> text;", "cpp.incomplete-class"),
    ("std::basic_string<char, int> text;", "cpp.not-a-namespace"),
    ("std::basic_string<char, std::char_traits<char>, int> text;", "cpp.static-assertion-failed"),
])
def test_unknown_string_storage_policies_rejected(decl, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(HEADER + "void f() {" + decl + "}")
    assert error.value.code == code
