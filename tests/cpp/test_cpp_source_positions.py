"""__builtin_FILE, __builtin_LINE, __builtin_COLUMN and __builtin_FUNCTION.

A default argument that uses them gets the position of the call.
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
    ('positions-of-calls', 828751838, r'''
#include <string>
''' + RECORDER + r'''
#line 10 "positions.cpp"
struct Where {
    const char *function; const char *file; unsigned line;
    static constexpr Where current(const char *file = __builtin_FILE(), const char *function = __builtin_FUNCTION(),
                                   unsigned line = __builtin_LINE()) noexcept {
        return {.function = function, .file = file, .line = line};
    }
};
const char *base(const char *file) { const char *name = file; for (; *file; ++file) if (*file == '/') name = file + 1; return name; }
int line(int n = __builtin_LINE()) { return n; }
int indirect(int n = line()) { return n; }
void show(const char *what, Where w = Where::current()) { printf("%s %s %s %u\n", what, w.function, base(w.file), w.line); }
template<class T> int generic(T, int n = __builtin_LINE()) { return n; }
template<class T> void inside(T) { show("template"); printf("%d %s\n", line(), __builtin_FUNCTION()); }
struct Log {
    std::string text; int at;
    Log(const char *t, int n = __builtin_LINE()) : text(t), at(n) { show("constructor"); }
    ~Log() { show("destructor"); }
    int member(int n = __builtin_LINE()) const { return n; }
    int operator()(int a, int n = __builtin_LINE()) const { return a + n; }
};
int global = line();
int cpp_test_entry() {
    show("main");
    show("explicit",
         Where::current());
    printf("%d %d %d %d\n", line(), indirect(), generic('c'), global);
    int there =
        line();
    printf("%d\n", there);
    Log log("text"); printf("%d %d %d\n", log.at, log.member(), log(1000));
    inside(1);
    auto f = [](int n = __builtin_LINE()) { return n; }; printf("%d\n", f());
    static_assert(__builtin_LINE() > 0, ""); printf("%d %zu\n", __builtin_COLUMN() > 1, sizeof(__builtin_LINE()));
#line 100 "other.cpp"
    show("renamed");
    Where w = Where::current(); printf("%u %s\n", w.line, w.file);
  return recorded();
}
'''),
)
INVALID = (
    'int n = __builtin_LINE(1);',
    'int n = __builtin_LINE;',
    'int *p = __builtin_FILE();',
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
