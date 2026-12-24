"""Explicit specializations of deleted and noexcept function templates, and deleted ones.

N4659 [temp.expl.spec]/12, [except.spec]/4, [dcl.fct.def.delete].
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
    ('deleted-primary-template', 1627250770, r'''
#include <optional>
#include <string>
''' + RECORDER + r'''
template<class T> std::optional<T> parse(const char *) = delete;
template<class T> std::optional<T> parse(const std::string &) = delete;
template<> [[nodiscard]] std::optional<long> parse<long>(const char *s);
template<> [[nodiscard]] std::optional<long> parse<long>(const std::string &s);
template<> std::optional<double> parse<double>(const char *s) { return s[0] ? std::optional<double>(1.5) : std::nullopt; }
template<> std::optional<long> parse<long>(const char *s) { return s[0] - '0'; }
template<> std::optional<long> parse<long>(const std::string &s) { return parse<long>(s.c_str()); }
template<class T> int quiet(T) noexcept { return 1; }
template<> int quiet(long n) noexcept { return n > 1 ? 5 : 2; }
template<class T> int loud(T) { return 3; }
template<> int loud(long n) { if (n > 1) throw 7; return 4; }
template<class T> int some(T) { return 6; }
template<> int some(char) = delete;
int cpp_test_entry() {
    printf("%ld %ld %g %d\n", *parse<long>("7"), *parse<long>(std::string("8")), *parse<double>("x"), parse<double>("").has_value());
    printf("%d %d %d %d\n", noexcept(quiet(1)), noexcept(quiet(1L)), noexcept(loud(1)), noexcept(loud(1L)));
    try { loud(2L); } catch (int n) { printf("%d %d %d %d\n", n, quiet(1L), loud(1L), some(1)); }
  return recorded();
}
'''),
)
INVALID = (
    'template<class T> int f(T) = delete; int g() { return f(1); }',
    'template<class T> int f(T); template<> int f(int) = delete; int g() { return f(1); }',
    'template<class T> int f(T) = delete; template<> int f(int); int g() { return f(1L); }',
    'template<class T> int f(T) noexcept; template<> int f(int);',
    'template<class T> int f(T); template<> int f(int) noexcept;',
    'template<class T> int f(T); template<> int f(int); template<> int f(int) = delete;',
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
