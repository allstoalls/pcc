"""C++17 <system_error> compared with a reference implementation: categories, codes, conditions and the exception.

N4659 [syserr].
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
    ('categories-codes-and-exceptions', 1203497160, r'''
#include <system_error>
#include <unordered_map>
''' + RECORDER + r'''
enum class Parse { ok, bad = 3, worse };
template <> struct std::is_error_code_enum<Parse> : std::true_type {};
struct ParseCategory : std::error_category {
  const char *name() const noexcept override { return "parse"; }
  std::string message(int v) const override { return v == 3 ? "bad input" : "worse"; }
  std::error_condition default_error_condition(int v) const noexcept override { return v == 3 ? std::errc::invalid_argument : std::error_condition(v, *this); }
};
const ParseCategory parse_category;
std::error_code make_error_code(Parse p) { return {static_cast<int>(p), parse_category}; }
int cpp_test_entry() {
  std::error_code none, code = Parse::bad, sys(ENOENT, std::system_category());
  printf("%d %s %d %s\n", bool(none), none.category().name(), code.value(), code.message().c_str());
  printf("%d %d %d\n", code == std::errc::invalid_argument, sys == std::errc::no_such_file_or_directory, sys == std::errc::io_error);
  printf("%d %d\n", code == std::make_error_code(std::errc::invalid_argument), code != Parse::bad);
  code = Parse::worse; printf("%s %d\n", code.message().c_str(), code.default_error_condition().value()); code.clear(); printf("%d\n", code.value());
  std::error_condition cond = std::errc::timed_out; printf("%d %s\n", cond.value() == ETIMEDOUT, cond.category().name());
  try { throw std::system_error(sys, "open"); } catch (const std::exception &e) { printf("%s\n", e.what()); }
  try { throw std::system_error(EINVAL, std::generic_category()); } catch (const std::system_error &e) { printf("%s %d\n", e.what(), e.code().value() == EINVAL); }
  std::unordered_map<std::error_code, int> seen; seen[sys] = 4; printf("%d %d\n", seen[std::error_code(ENOENT, std::system_category())], sys < none);
  static_assert(std::is_error_condition_enum_v<std::errc> && !std::is_error_code_enum_v<int> && std::is_base_of<std::runtime_error, std::system_error>::value);
  return recorded();
}
'''),
)
INVALID = (
    '#include <system_error>\nstd::error_category c;',
    '#include <system_error>\nstd::error_code c = 5;',
    '#include <system_error>\nstd::error_code c = std::errc::io_error;',
    '#include <system_error>\nstd::error_condition c(std::error_code{});',
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


# The unchanged program needs strerror, not supplied by the static Linux
# artifact-only fixture. Keep its real Darwin and reference execution tests.
LINUX = tuple(row for row in PROGRAMS if row[0] not in ('categories-codes-and-exceptions',))


# An empty target-specific subset is not a test case; PROGRAMS still owns
# the native Darwin and reference obligations.
if LINUX:
    @pytest.mark.parametrize('name,expected,source', LINUX, ids=[row[0] for row in LINUX])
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
