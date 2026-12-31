"""Regular expressions: <regex>, N4659 [re].

The grammar is the one of ECMAScript with the classes of POSIX, in the "C" locale. The rows compare with the
reference library profiles, except where those libraries differ from ECMAScript (test_the_grammar_of_ecmascript).
"""
import functools
import subprocess

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    'isalnum', 'isalpha', 'isblank', 'iscntrl', 'isdigit', 'isgraph', 'islower', 'isprint', 'ispunct', 'isxdigit',
    'strtol', 'tolower'))
PROGRAMS = (
    ('first-look', 81957207, r'''
#include <regex>
#include <string>
''' + RECORDER + r'''
int cpp_test_entry() {
  const std::string log = "GET /index.html 200\nPOST /form 404\nGET /a?b=c 500\n";
  const std::regex line("(GET|POST) (\\S+) (\\d{3})");
  for (std::sregex_iterator it(log.begin(), log.end(), line), end; it != end; ++it)
    printf("%s %s %d\n", (*it)[1].str().c_str(), (*it)[2].str().c_str(), std::stoi((*it)[3]));
  printf("%s\n", std::regex_replace("PrivateUse1 on PrivateUse1", std::regex("PrivateUse1"), "npu").c_str());
  std::smatch parts;
  const std::string text = "name = value";
  if (std::regex_match(text, parts, std::regex("\\s*(\\w+)\\s*=\\s*(.*)")))
    printf("[%s] [%s]\n", parts.str(1).c_str(), parts.str(2).c_str());
  try {
    std::regex broken("(a");
  } catch (const std::regex_error &error) {
    printf("%d\n", error.code() == std::regex_constants::error_paren);
  }
  return recorded();
}
'''),
    ('patterns', 34044109, r'''
#include <regex>
#include <string>
static unsigned mix(unsigned h, const std::string &s) { for (unsigned char c : s) h = h * 131 + c;
  return h * 131 + 7; }
static unsigned one(const char *p, const char *t, std::regex::flag_type f = std::regex::ECMAScript, std::regex_constants::match_flag_type m = std::regex_constants::match_default) {
  unsigned h = 1;
  try {
    std::regex re(p, f); std::cmatch r;
    h = h * 3 + std::regex_search(t, r, re, m);
      for (auto &g : r) h = mix(h * 3 + g.matched, g.str()) + (g.matched ? unsigned(g.first - t) : 99);
    h = mix(mix(h, r.prefix().str()), r.suffix().str());
    h = h * 3 + std::regex_match(t, r, re, m); for (auto &g : r) h = mix(h * 3 + g.matched, g.str());
    h = mix(h, std::regex_replace(std::string(t), re, "<$&>", m));
  } catch (const std::regex_error &) { h = 5; }
  return h;
}
static const char *const cases[][2] = {
  {"abc", "xabcx"}, {"a|ab", "ab"}, {"(a|ab)(c|bcd)(d*)", "abcd"}, {"a*", "aaa"}, {"a*?", "aaa"}, {"^a+$", "aaa"},
  {"(?=(a+))a*b", "baaabac"}, {"(?=(a+))", "baaabac"}, {"(.*?)a(?!(a+)b)(.*)", "baaabaac"},
};
int cpp_test_entry() { unsigned h = 17, n = 0; for (auto &c : cases) { h = h * 31 + one(c[0], c[1]); n++; }
  return int(h % 1000000) * 100 + int(n); }
'''),
    ('wrong-patterns', 14228581, r'''
#include <regex>
#include <string>
static unsigned mix(unsigned h, const std::string &s) { for (unsigned char c : s) h = h * 131 + c;
  return h * 131 + 7; }
static unsigned one(const char *p, const char *t, std::regex::flag_type f = std::regex::ECMAScript, std::regex_constants::match_flag_type m = std::regex_constants::match_default) {
  unsigned h = 1;
  try {
    std::regex re(p, f); std::cmatch r;
    h = h * 3 + std::regex_search(t, r, re, m);
      for (auto &g : r) h = mix(h * 3 + g.matched, g.str()) + (g.matched ? unsigned(g.first - t) : 99);
    h = mix(mix(h, r.prefix().str()), r.suffix().str());
    h = h * 3 + std::regex_match(t, r, re, m); for (auto &g : r) h = mix(h * 3 + g.matched, g.str());
    h = mix(h, std::regex_replace(std::string(t), re, "<$&>", m));
  } catch (const std::regex_error &) { h = 5; }
  return h;
}
static const char *const cases[][2] = {
  {"\\bfoo\\b", "a foo b"}, {"\\Bo", "foo"}, {"[a-c]+", "xxabcabcd"}, {"[^a-c]+", "abxyzc"},
  {"\\d{2,3}", "1 12 1234"}, {"\\d{2}", "1234"}, {"\\d{2,}?", "12345"}, {"(\\w+)\\s+\\1", "hello hello world"},
  {"([[:alpha:]]+)([[:digit:]]*)", "--ab12"}, {"[[:space:]]", "a b"}, {"a.c", "a\nc abc"}, {"[\\d_]+", "a12_3b"},
  {"[\\D]+", "12ab3"}, {"\\x41\\u0042", "xAB"}, {"a{0}b", "ab"}, {"(ab){2}", "ababab"}, {"(a|b)*c", "ababc"},
  {"x*", "aaa"}, {"$", "abc"}, {"^", "abc"},
  {"[^]", "a"}, {"[a-]+", "a-b"}, {"[-a]+", "b-a"}, {"\\.", "a.b"}, {"a\\|b", "a|b"}, {"(a+)(a+)", "aaaa"},
  {"(a+?)(a+)", "aaaa"}, {"(a{1,2}){2}", "aaaaa"}, {"(a?\?)b", "ab"}, {"a||b", "b"}, {"()", "a"},
  {"[[.hyphen.]]", "a-b"}, {"[[=a=]]", "A a"}, {"\\cJ", "a\nb"}, {"\\0", "a"}, {"[\\b]", "a"},
  {"(?:(?:a{2}){2}){2}", "aaaaaaaaa"}, {"^(?:a?){3}a{3}$", "aaa"}, {"(\\d+)-(\\d+)", "tel 555-1234"},
  {"([^,]*),([^,]*)", "ab,cd,ef"}, {"[A-Z][a-z]+", "the Big one"}, {"(a)|(b)", "b"}, {"(?!a)b|a", "ba"},
  {"\\w+@\\w+\\.com", "me joe@site.com x"}, {"(x)?y", "y"}, {"[[:upper:][:digit:]]+", "ab12CD"},
  {"a+b+?", "aabbb"}, {".*b", "abab"}, {".*?b", "abab"}, {".+", "ab\ncd"}, {"[\\w-]+", "a-b c"},
  {"\\$\\{(\\w+)\\}", "x${name}y"}, {"a**", ""}, {"*a", ""}, {"(a", ""}, {"[a", ""}, {"[b-a]", ""},
  {"a{2,1}", ""}, {"a{x}", ""}, {"a{1", ""}, {"\\", ""}, {"\\q", ""}, {"[[:foo:]]", ""}, {"[[.foo.]]", ""},
  {"\\2(a)", ""}, {"(?<a>b)", ""}, {"\\x4", ""}, {"\\c1", ""}, {"^*", ""}, {"[\\d-x]", "-"}, {"\\_", "_"},
  {"\\8", ""}, {"a{1,2", ""}, {"(?a)", ""}, {"[a-\\d]", ""}, {"+", ""}, {"?", ""}, {"{1}", ""}, {"a|*", ""},
  {"(*)", ""}, {"[z-]", "-"},
};
int cpp_test_entry() { unsigned h = 17, n = 0; for (auto &c : cases) { h = h * 31 + one(c[0], c[1]); n++; }
  return int(h % 1000000) * 100 + int(n); }
'''),
    ('error-codes', 108146, r'''
#include <regex>
#include <string>
static int code(const char *p) { try { std::regex re(p); } catch (const std::regex_error &e) {
    using namespace std::regex_constants;
      const error_type all[] = {error_collate, error_ctype, error_escape, error_backref, error_brack, error_paren, error_brace, error_badbrace, error_range, error_badrepeat};
    for (int i = 0; i < 10; i++) if (e.code() == all[i]) return i + 1; return 99; } return 0; }
int cpp_test_entry() { int h = 0;
  for (const char *p : {"[[.foo.]]", "[[:foo:]]", "\\q", "\\2(a)", "[a", "(a", "a{1", "a{2,1}", "[b-a]", "*a"}) h = (h * 11 + code(p)) % 1000003; return h; }
'''),
    ('flags', 817760440, r'''
#include <regex>
#include <string>
static unsigned mix(unsigned h, const std::string &s) { for (unsigned char c : s) h = h * 131 + c;
  return h * 131 + 7; }
static unsigned one(const char *p, const char *t, std::regex::flag_type f = std::regex::ECMAScript, std::regex_constants::match_flag_type m = std::regex_constants::match_default) {
  unsigned h = 1;
  try {
    std::regex re(p, f); std::cmatch r;
    h = h * 3 + std::regex_search(t, r, re, m);
      for (auto &g : r) h = mix(h * 3 + g.matched, g.str()) + (g.matched ? unsigned(g.first - t) : 99);
    h = mix(mix(h, r.prefix().str()), r.suffix().str());
    h = h * 3 + std::regex_match(t, r, re, m); for (auto &g : r) h = mix(h * 3 + g.matched, g.str());
    h = mix(h, std::regex_replace(std::string(t), re, "<$&>", m));
  } catch (const std::regex_error &) { h = 5; }
  return h;
}
int cpp_test_entry() { using namespace std::regex_constants; unsigned h = 3;
  auto add = [&](const char *p, const char *t, std::regex::flag_type f, match_flag_type m) {
    h = h * 31 + one(p, t, f, m); };
  add("ABC", "xabcx", ECMAScript | icase, match_default); add("[A-C]+", "xabcx", ECMAScript | icase, match_default);
  add("(a)\\1", "aA", ECMAScript | icase, match_default); add("[^a]+", "Abc", ECMAScript | icase, match_default);
  add("(a)(b)", "ab", ECMAScript | nosubs, match_default); add("^a", "aba", ECMAScript, match_not_bol);
    add("a$", "aba", ECMAScript, match_not_eol);
  add("a*", "baa", ECMAScript, match_not_null); add("b", "ab", ECMAScript, match_continuous);
    add("\\ba", "a a", ECMAScript, match_not_bow);
  add("a\\b", "a a", ECMAScript, match_not_eow); add("b", "abcb", ECMAScript | optimize, format_first_only);
    add("b", "abcb", ECMAScript | optimize, format_no_copy);
  std::regex a("(a)(b)"), b("a", icase); h = h * 7 + a.mark_count() + 10 * (b.flags() == icase); a.swap(b);
    a = "(x)"; h = h * 7 + a.mark_count() + b.mark_count() * 10;
  return int(h % 1000000007); }
'''),
    ('iterators', 606423, r'''
#include <regex>
#include <string>
#include <iterator>
int cpp_test_entry() { const std::string s = "one=1, two=22, three=333"; const std::regex re("(\\w+)=(\\d+)");
  int h = 0;
  for (std::sregex_iterator i(s.begin(), s.end(), re), e; i != e; ++i) h = h * 31 + int(i->position()) + int(i->length(2)) * 5 + int((*i)[1].str().size()) + int(i->prefix().length());
  std::string joined;
    for (std::sregex_token_iterator i(s.begin(), s.end(), re, {2, 1}), e; i != e; ++i) joined += i->str() + ";";
  const std::regex comma(",\\s*"); std::string parts;
    for (std::sregex_token_iterator i(s.begin(), s.end(), comma, -1), e; i != e; i++) parts += "<" + i->str() + ">";
  const std::regex empty("x*");
    h = h * 31 + int(std::distance(std::sregex_iterator(s.begin(), s.end(), empty), std::sregex_iterator()));
  return h % 100000 * 10 + (joined == "1;one;22;two;333;three;") + 2 * (parts == "<one=1><two=22><three=333>"); }
'''),
    ('formats', 127, r'''
#include <regex>
#include <string>
#include <iterator>
int cpp_test_entry() { const std::string s = "2024-05-06 and 2025-07-08";
  const std::regex date("(\\d+)-(\\d+)-(\\d+)"); int r = 0;
  r += std::regex_replace(s, date, "$3/$2/$1") == "06/05/2024 and 08/07/2025";
  r += 2 * (std::regex_replace(s, date, "[$`|$&|$']$$$9", std::regex_constants::format_first_only) == "[|2024-05-06| and 2025-07-08]$ and 2025-07-08");
  r += 4 * (std::regex_replace(s, date, "\\2.&", std::regex_constants::format_sed) == "05.2024-05-06 and 07.2025-07-08");
  r += 8 * (std::regex_replace("aXbX", std::regex("X"), std::string("--")) == "a--b--");
  std::smatch m; std::regex_search(s, m, date); r += 16 * (m.format("$1$03") == "202406"); std::string out;
    m.format(std::back_inserter(out), std::string("<$2>")); r += 32 * (out == "<05>");
  r += 64 * (std::regex_replace(s, date, "") == " and "); return r; }
'''),
    ('results', 255, r'''
#include <regex>
#include <string>
int cpp_test_entry() { std::smatch none; int r = none.empty() + 2 * !none.ready();
  const std::string s = "key: value"; std::smatch m;
  if (!std::regex_match(s, m, std::regex("(\\w+):\\s*(\\w+)(!)?"))) return 0;
  r += 4 * (m.size() == 4 && m.str(1) == "key" && m[2] == "value" && !m[3].matched && m[3].str().empty() && !m[9].matched);
  r += 8 * (m[1] < m[2] && m[1].compare("key") == 0 && std::string("a") < m[1] && m[2] != s); std::smatch copy = m;
    r += 16 * (copy == m && copy.position(2) == 5 && copy.length() == 10);
  std::string word = m[2]; r += 32 * (word.size() == 5); int n = 0; for (const auto &g : copy) n += int(g.length());
    r += 64 * (n == 18); return r + 128 * m.ready(); }
'''),
    ('wide-characters', 1024, r'''
#include <regex>
#include <string>
int cpp_test_entry() { const std::wstring s = L"abc \u4e2d\u6587 42"; std::wsmatch m;
  const std::wregex re(L"(\\d+)|[\u4e00-\u9fff]+"); int r = 0;
  if (std::regex_search(s, m, re)) r += int(m.position()) + 10 * int(m.length()) + 100 * m[1].matched;
  return r + 1000 * (std::regex_replace(s, re, L"#") == L"abc # #"); }
'''),
    ('long-text', 15, r'''
#include <regex>
#include <string>
int cpp_test_entry() { std::string s(3000, 'a'); s += "b"; std::smatch m;
  int r = std::regex_match(s, m, std::regex("(?:a|c)*b"));
  r += 2 * (std::regex_search(s, m, std::regex("a*?b$")) && m.length() == 3001);
  r += 4 * !std::regex_search(s, std::regex("c"));
    return r + 8 * (std::regex_replace(s, std::regex("a{10}"), "x").size() == 301); }
'''),
)
INVALID = (
    '#include <regex>\nvoid f(){std::regex r(1);}',
    '#include <regex>\nbool f(const std::regex&a,const std::regex&b){return a==b;}',
    '#include <regex>\nvoid f(const std::regex&r){std::smatch m;std::regex_match(std::string("a"),m,r);}',
)
GAPS = (
    ('#include <regex>\nvoid f(){std::regex r("a",std::regex::extended);}', 'cpp.no-member'),
    ('#include <regex>\nvoid f(const std::regex&r){r.getloc();}', 'cpp.no-member'),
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


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_the_grammar_of_ecmascript(tmp_path, monkeypatch):
    # ECMA-262 21.2.2.5.1: a repeated group that matches nothing stops the loop and leaves no capture.
    # The reference library keeps such a capture, and reports other codes for these wrong patterns.
    source = r'''
#include <regex>
static int found(const char *pattern, const char *text) {
  std::cmatch m; if (!std::regex_search(text, m, std::regex(pattern))) return -1;
  return int(m.length()) * 100 + (m[1].matched ? int(m.position(1)) * 10 + int(m.length(1)) : 99);
}
static bool fails(const char *pattern, std::regex_constants::error_type code) {
  try { std::regex r(pattern); } catch (const std::regex_error &e) { return e.code() == code; }
  return false;
}
int cpp_test_entry() {
  using namespace std::regex_constants;
  return (found("(a*)*", "b") == 99) + 2 * (found("(|a)+", "aaa") == 321) + 4 * (found("(a|)+", "aaa") == 321) +
    8 * fails("[]a]", error_brack) + 16 * fails("a)", error_paren) + 32 * fails("a{", error_brace);
}
'''
    assert run_owned_cpp(units(source), tmp_path, monkeypatch) == 63


# The mixed grammar, error-category, and flag rows have different exact
# results in libstdc++ and the Darwin reference library. The unchanged source
# was independently replayed on GCC 14/libstdc++ and the Linux ARM64 reference
# compiler produced these same four values. Releases of libc++ differ as well:
# in the kind of error for a wrong pattern and, for Apple's version 13000, in
# the matches of an empty alternative. Do not modify the PCC oracle or
# accept either result interchangeably: bind the reference to its own headers.
_REFERENCE_VALUES = {
    'libstdc++': {
        'patterns': 286109,
        'wrong-patterns': 66293181,
        'error-codes': 288567,
        'flags': 844240350,
    },
    'libc++ 200100': {
        'wrong-patterns': 81918681,
        'error-codes': 108047,
    },
    'libc++ 13000': {
        'patterns': 20229409,
        'wrong-patterns': 19645081,
        'error-codes': 108047,
    },
}


@functools.lru_cache(maxsize=None)
def reference_regex_library():
    macros = subprocess.run([REFERENCE, '-std=c++20', '-dM', '-E', '-x', 'c++', '-'],
                            input='#include <regex>\n', capture_output=True, text=True, timeout=60)
    assert macros.returncode == 0, macros.stderr
    names = {line.split()[1]: line.split()[-1] for line in macros.stdout.splitlines()
             if line.startswith('#define ')}
    if '__GLIBCXX__' in names and '_LIBCPP_VERSION' not in names:
        return 'libstdc++'
    if '_LIBCPP_VERSION' in names and '__GLIBCXX__' not in names:
        return 'libc++ ' + names['_LIBCPP_VERSION']
    raise AssertionError("unrecognized C++ regex reference library")


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_matches_its_library_profile(name, expected, source, tmp_path):
    reference_expected = _REFERENCE_VALUES.get(reference_regex_library(), {}).get(name, expected)
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == reference_expected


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


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
