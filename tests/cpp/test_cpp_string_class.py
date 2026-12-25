"""std::basic_string and std::basic_string_view: construction, changes, searches and comparisons.

N4659 [basic.string], [string.view], [char.traits.specializations], [basic.string.hash].
Text can be a part of the string that it changes, and a short text needs no allocation.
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
    ('construction-changes-and-searches', 1282891720, r'''
#include <iterator>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>
''' + RECORDER + r'''

template<class S> void show(const char *name, const S &s) {
    printf("%s %zu [%.*s]\n", name, s.size(), static_cast<int>(s.size()), s.data());
}
template<class F> void error(const char *name, F f) {
    try {
        f();
        printf("%s none\n", name);
    } catch (const std::out_of_range &) {
        printf("%s out_of_range\n", name);
    } catch (const std::length_error &) {
        printf("%s length_error\n", name);
    }
}

// An input iterator that can be read only once.
struct Once {
    using iterator_category = std::input_iterator_tag;
    using value_type = char;
    using difference_type = std::ptrdiff_t;
    using pointer = const char *;
    using reference = char;
    const char *p;
    char operator*() const { return *p; }
    Once &operator++() { ++p; return *this; }
    Once operator++(int) { Once old = *this; ++p; return old; }
    friend bool operator==(const Once &a, const Once &b) { return a.p == b.p; }
    friend bool operator!=(const Once &a, const Once &b) { return a.p != b.p; }
};

void construct() {
    const std::string text("The quick brown fox jumps over the lazy dog");
    show("copy", std::string(text));
    show("tail", std::string(text, 40));
    show("part", std::string(text, 4, 5));
    show("beyond", std::string(text, 40, 100));
    show("count", std::string(5, 'x'));
    show("length", std::string("a\0b", 3));
    show("list", std::string{'a', 'b', 'c'});
    const char raw[] = "0123456789abcdefghij";
    show("pointers", std::string(raw + 2, raw + 19));
    show("once", std::string(Once{raw}, Once{raw + 18}));
    show("view", std::string(std::string_view(raw, 4)));
    show("viewpart", std::string(std::string_view(raw), 10, 3));
    show("reverse", std::string(text.rbegin(), text.rend()));
    std::vector<char> letters;
    letters.push_back('v');
    letters.push_back('w');
    show("vector", std::string(letters.begin(), letters.end()));
    std::string from(text);
    std::string to(std::move(from));
    show("moved", to);
    printf("%d %d\n", from.empty(), static_cast<int>(from.c_str()[0]));
    std::string small("abc");
    std::string taken(std::move(small));
    small = "again";
    show("small", taken);
    show("reused", small);
    error("position", [&] { std::string s(text, 44); });
    error("exact", [&] { std::string s(text, 43); });
}

void change() {
    std::string s("abc");
    s.append(s).append(s, 1, 2).append("defgh", 2).append("ijkl").append(3, '-').append({'x', 'y'});
    show("append", s);
    s.append(s.data() + 2, 6);
    show("self", s);
    s += '!'; s += "??"; s += std::string("..."); s += {'{', '}'}; s += std::string_view("view");
    show("plus", s);
    std::string t("hello");
    t.insert(0, "oh ").insert(t.size(), "!").insert(3, 2, '*').insert(5, std::string("abcdef"), 1, 3);
    show("insert", t);
    t.insert(2, t);
    show("insertself", t);
    t.insert(3, t.data() + 1, 4);
    show("insertpart", t);
    std::string::iterator at = t.insert(t.begin() + 1, 'Z');
    printf("%c %td\n", *at, at - t.begin());
    at = t.insert(t.end(), {'e', 'n', 'd'});
    printf("%c %td\n", *at, at - t.begin());
    const char raw[] = "pqr";
    at = t.insert(t.cbegin(), raw, raw + 3);
    show("inserts", t);
    t.erase(0, 3).erase(20);
    show("erase", t);
    at = t.erase(t.begin() + 1);
    printf("%c\n", *at);
    at = t.erase(t.begin() + 2, t.begin() + 5);
    printf("%c\n", *at);
    show("erased", t);
    t.replace(1, 2, "REPLACED").replace(0, 1, std::string("xyz"), 1, 1).replace(2, 3, 4, '#');
    show("replace", t);
    t.replace(4, 2, t);
    show("replaceself", t);
    t.replace(1, 5, t.data() + 3, 5);
    show("replacesame", t);
    t.replace(0, 6, t.data() + 4, 3);
    show("replaceless", t);
    t.replace(t.begin(), t.begin() + 2, "123", 3).replace(t.begin(), t.begin() + 1, 2, '4');
    t.replace(t.end() - 1, t.end(), {'5', '6'}).replace(t.begin() + 3, t.begin() + 4, raw, raw + 2);
    show("replacerange", t);
    t.assign(20, 'q').assign("assign").assign(t, 2, 3);
    show("assign", t);
    t.assign(raw, raw + 2);
    show("assignrange", t);
    t = t;
    t = 'c';
    show("char", t);
    t = {'l', 'i', 's', 't'};
    t.push_back('s');
    t.pop_back();
    t.resize(6, '+');
    show("resize", t);
    t.resize(2);
    show("shrink", t);
    t.resize(4);
    printf("%zu %d\n", t.size(), t[3]);
    std::string u(100, 'u');
    u.resize(3);
    u.shrink_to_fit();
    u.reserve(50);
    printf("%d %s\n", u.capacity() >= 50, u.c_str());
    std::string a("short"), b(40, 'b');
    a.swap(b);
    swap(a, b);
    a.swap(b);
    show("swap", a);
    show("swapped", b);
    error("insert", [&] { b.insert(6, "x"); });
    error("erase", [&] { b.erase(6); });
    error("replace", [&] { b.replace(6, 1, "x"); });
    error("append", [&] { b.append(a, 41, 1); });
    error("reserve", [&] { b.reserve(b.max_size() + 1); });
    error("resize", [&] { b.resize(b.max_size() + 1); });
}

void search() {
    const std::string s("abracadabra");
    printf("%zu %zu %zu %zu\n", s.find("abra"), s.find("abra", 1), s.find('c'), s.find("abra", 8) + 1);
    printf("%zu %zu %zu %zu\n", s.rfind("abra"), s.rfind("abra", 6), s.rfind('a'), s.rfind('z') + 1);
    printf("%zu %zu %zu %zu\n", s.find(""), s.find("", 11), s.find("", 12) + 1, s.rfind(""));
    printf("%zu %zu %zu\n", s.find_first_of("cd"), s.find_first_of("xyz") + 1, s.find_first_of("cdx", 5, 2));
    printf("%zu %zu %zu\n", s.find_last_of("cd"), s.find_last_of("cd", 5), s.find_last_of('b'));
    printf("%zu %zu %zu\n", s.find_first_not_of("abr"), s.find_first_not_of('a'), s.find_first_not_of(s) + 1);
    printf("%zu %zu %zu\n", s.find_last_not_of("abr"), s.find_last_not_of("a", 3), s.find_last_not_of(std::string_view("ab")));
    printf("%zu %zu\n", s.find(std::string_view("cad")), s.find(std::string("dab"), 2));
    show("substr", s.substr(3, 4));
    show("rest", s.substr(8));
    char out[8] = {};
    printf("%zu %s\n", s.copy(out, 4, 9), out);
    printf("%c%c%c%c\n", s.front(), s.back(), s[4], s.at(6));
    error("at", [&] { s.at(11); });
    error("substr", [&] { s.substr(12); });
}

int sign(int n) { return n < 0 ? -1 : n > 0; }
void compare() {
    const std::string a("apple"), b("apples"), c("\xff");
    printf("%d %d %d %d\n", sign(a.compare(b)), sign(b.compare(a)), sign(a.compare("apple")), sign(c.compare(a)));
    printf("%d %d %d\n", sign(b.compare(0, 5, a)), sign(b.compare(1, 3, "ppl")), sign(b.compare(1, 3, b, 2, 3)));
    printf("%d %d\n", sign(b.compare(4, 9, "esx", 2)), sign(a.compare(std::string_view("b"))));
    printf("%d%d%d%d%d%d\n", a == b, a != b, a < b, a <= b, a > b, a >= b);
    printf("%d%d%d%d%d%d\n", a == "apple", a != "apple", a < "b", a <= "a", a > "a", a >= "apple");
    printf("%d%d%d%d%d%d\n", "apple" == a, "apple" != a, "b" < a, "a" <= a, "a" > a, "apple" >= a);
    show("cc", a + b);
    show("cp", a + "-" + '+' + b);
    show("pc", "-" + a);
    show("hc", '<' + a);
    show("rr", ("(" + a) + (b + ")"));
    show("cr", a + ("[" + b));
    show("pr", "p" + (a + b));
    show("hr", 'h' + (a + b));
    std::hash<std::string> h;
    std::hash<std::string_view> v;
    printf("%d %d\n", h(a) == h(std::string("apple")), h(a) == v(std::string_view("apple")));
}

int cpp_test_entry() {
    construct();
    change();
    search();
    compare();
    std::wstring w(L"wide");
    w += L" text";
    w.insert(4, 1, L'r').replace(0, 1, L"W");
    for (wchar_t x : w) printf("%c", static_cast<char>(x));
    printf(" %zu %zu\n", w.find(L"text"), w.rfind(L't'));
  return recorded();
}
'''),
    ('names-from-other-headers', 297342, r'''
#include <atomic>
#include <cstdint>
#include <cstring>
#include <string>
#include <type_traits>
static_assert(std::atomic<uint64_t>::is_always_lock_free);
int cpp_test_entry() {
  char text[100]; auto result = strerror_r(2, text, sizeof text); std::string s = " a\tB"; int n = 0;
  if (std::is_same_v<decltype(result), int> == !result) n = 1;
  for (char c : s) n = n * 10 + !!isspace(static_cast<unsigned char>(c)) + !!std::isupper(c) * 2;
  for (int k : {1, 2, 3}) n = n * 3 + k; return n;
}
'''),
)
INVALID = (
    '#include <string>\nstd::string f(std::string_view v) { return v; }',
    '#include <string>\nvoid f(std::string &s) { s.append(1.5); }',
    '#include <string_view>\nvoid f(std::string_view v) { v[0] = 1; }',
    '#include <string>\nbool f(const std::string &s, const std::wstring &w) { return s == w; }',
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
