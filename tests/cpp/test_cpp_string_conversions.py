"""Numbers from and to strings, and exceptions that take a std::string.

N4659 [string.conversions], [std.exceptions]; [string.view] with a string as the other operand.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# __errno_location is already provided by the common trapping library.
LIBRARY = TRAPPING_LIBRARY + '.globl strtod\nstrtod:\n  ud2\n.globl strtof\nstrtof:\n  ud2\n.globl strtol\nstrtol:\n  ud2\n.globl strtold\nstrtold:\n  ud2\n.globl strtoll\nstrtoll:\n  ud2\n.globl strtoul\nstrtoul:\n  ud2\n.globl strtoull\nstrtoull:\n  ud2\n.globl wcstod\nwcstod:\n  ud2\n.globl wcstol\nwcstol:\n  ud2\n.globl wcstoul\nwcstoul:\n  ud2\n'
PROGRAMS = (
    ('numbers-views-and-errors', 557139845, r'''
#include <cerrno>
#include <stdexcept>
#include <string>
#include <string_view>
''' + RECORDER + r'''

template<class F> void check(const char *name, F f) {
    try {
        f();
    } catch (const std::invalid_argument &) {
        printf("%s invalid_argument\n", name);
    } catch (const std::out_of_range &) {
        printf("%s out_of_range\n", name);
    }
}

void numbers() {
    std::size_t end = 0;
    printf("%d ", std::stoi("  -42abc", &end)); printf("%zu\n", end);
    printf("%d %d %d\n", std::stoi("ff", nullptr, 16), std::stoi("0x1F", nullptr, 0), std::stoi("0755", nullptr, 0));
    printf("%d %d\n", std::stoi("2147483647"), std::stoi("-2147483648"));
    printf("%ld %lld\n", std::stol("123456789012"), std::stoll("-9223372036854775808"));
    printf("%lu %llu\n", std::stoul("4294967296"), std::stoull("18446744073709551615", &end)); printf("%zu\n", end);
    printf("%.3f %.17g %.5Lf\n", std::stof("1.25e2xyz", &end), std::stod("-0.1"), std::stold("3.5")); printf("%zu\n", end);
    printf("%d %.2f\n", std::stoi(L"77"), std::stod(L"2.5"));
    errno = 5;
    std::stoi("1");
    printf("errno %d\n", errno);
    check("empty", [] { std::stoi(""); });
    check("letters", [] { std::stol("abc"); });
    check("point", [] { std::stod("."); });
    check("int", [] { std::stoi("2147483648"); });
    check("longlong", [] { std::stoll("9223372036854775808"); });
    check("ulonglong", [] { std::stoull("18446744073709551616"); });
    check("float", [] { std::stof("1e60"); });
    check("double", [] { std::stod("1e999"); });
    check("wide", [] { std::stoul(L"x"); });
}

void texts() {
    printf("%s %s %s\n", std::to_string(0).c_str(), std::to_string(-7).c_str(), std::to_string(4000000000u).c_str());
    printf("%s %s\n", std::to_string(-9223372036854775807LL - 1).c_str(), std::to_string(18446744073709551615ULL).c_str());
    printf("%s %s %s\n", std::to_string(1.5f).c_str(), std::to_string(-0.1).c_str(), std::to_string(2.25L).c_str());
    const std::string big = std::to_string(1e100);
    printf("%zu %.20s\n", big.size(), big.c_str());
    printf("%zu %d\n", std::to_wstring(-12.5).size(), std::to_wstring(-125) == L"-125");
}

void views() {
    std::string_view v("  key = value  ");
    v.remove_prefix(v.find_first_not_of(' '));
    v.remove_suffix(v.size() - v.find_last_not_of(' ') - 1);
    const std::string_view key = v.substr(0, v.find(' ')), value = v.substr(v.rfind(' ') + 1);
    printf("[%.*s] [%.*s]\n", int(key.size()), key.data(), int(value.size()), value.data());
    std::string text("key");
    const std::string_view of = text;
    printf("%d%d%d%d%d\n", key == of, key == "key", key != text, text < value, "l" > key);
    printf("%zu %zu %zu\n", v.find("value"), v.find_first_of("=v"), v.find_last_of("ek", 5));
    char out[8] = {};
    printf("%zu %s\n", v.copy(out, 3, 6), out);
    printf("%d %d %d\n", v.compare("key") > 0, v.compare(0, 3, "key"), v.compare(6, 5, "a value", 2) != 0);
    for (auto i = key.rbegin(); i != key.rend(); ++i) printf("%c", *i);
    printf(" %d %d\n", std::string_view().empty(), std::string_view() == "");
    check("substr", [&] { v.substr(100); });
    check("at", [&] { v.at(100); });
    std::string joined(key);
    joined.append(value).insert(3, std::string_view(" is ")).append(value, 1, 2);
    printf("%s %d\n", joined.c_str(), joined.find(value) == 7);
    joined = value;
    printf("%s\n", joined.c_str());
}

void errors() {
    const std::string why("no space: " + std::to_string(3));
    try {
        throw std::runtime_error(why);
    } catch (const std::exception &e) {
        printf("%s\n", e.what());
    }
    try {
        throw std::invalid_argument("bad " + std::string("value"));
    } catch (const std::logic_error &e) {
        std::logic_error copy(e);
        copy = std::out_of_range(std::string("other"));
        printf("%s %s\n", e.what(), copy.what());
    }
}

int cpp_test_entry() {
    numbers();
    texts();
    views();
    errors();
#if __cplusplus >= 202002L
    std::string s("header.txt");
    printf("%d%d%d%d\n", s.starts_with("head"), s.ends_with('t'), s.ends_with(std::string_view(".cpp")), s.starts_with('e'));
    printf("%zu %s\n", std::erase(s, 'e'), s.c_str());
    printf("%zu %s\n", std::erase_if(s, [](char c) { return c < 'e'; }), s.c_str());
    printf("%d\n", std::string_view("abc").starts_with("ab"));
#endif
  return recorded();
}
'''),
)
INVALID = (
    '#include <string>\nint f() { return std::stoi(5); }',
    '#include <string>\nstruct S {}; std::string f(S s) { return std::to_string(s); }',
    '#include <stdexcept>\nvoid f() { std::string s = std::runtime_error("x"); }',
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
