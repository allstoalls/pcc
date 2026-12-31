"""Functions with a class result whose paths do not all end in a `return`.

N4659 [stmt.return]/2, [dcl.attr.noreturn], [expr.throw]: loops, switches, exceptions and functions that do
not return can end a path. A body whose end control can reach traps there.
"""
import pytest

from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('ends', 875039452, r'''
#include <string>
''' + RECORDER + r'''
namespace n { struct Site { const char *f; int line; }; struct Error { std::string what; int line; Error(Site s, std::string w) : what(std::string(s.f) + ":" + w), line(s.line) {} }; }
[[noreturn]] void fail(const char *text) { throw ::n::Error({"fail", 9}, text); }
enum class E { a, b };
std::string name(E e) { switch (e) { case E::a: return "a"; case E::b: return "b"; } }
std::string word(int k) { if (k > 0) return "more"; else if (k == 0) return "none"; if (!(false)) { fail("NYI"); } }
std::string thrown(int k) { if (k) { throw ::n::Error({"thrown", k}, "x"); } else return "fine"; }
std::string loop(int k) { while (true) { if (k > 3) return std::string(k, '*'); ++k; } }
std::string counted(int k) { for (;; ++k) if (k * k > 50) return std::to_string(k); }
std::string tried(int k) { try { return word(k); } catch (const ::n::Error &e) { return e.what; } }
[[noreturn]] std::string never() { throw 5; }
int cpp_test_entry() {
    printf("%s %s %s %s\n", name(E::a).c_str(), name(E::b).c_str(), word(1).c_str(), word(0).c_str());
    printf("%s %s %s\n", loop(2).c_str(), counted(1).c_str(), tried(-1).c_str());
    try { thrown(4); } catch (n::Error e) { printf("%s %d %s\n", e.what.c_str(), e.line, thrown(0).c_str()); }
    try { never(); } catch (int k) { printf("%d\n", k); }
    try { try { throw ::n::Error({"f", 1}, "y"); } catch (...) { true ? throw : (void)0; } } catch (const n::Error &e) { printf("%d\n", e.line); }
  return recorded();
}
'''),
    ('return-after-a-label', 42, r'''
int alive;
struct S { int v; S(int v) : v(v) { ++alive; } S(const S &o) : v(o.v) { ++alive; } ~S() { --alive; } };
S direct() { goto end; end: return S(1); }
S chosen(int n) { if (n < 0) goto low; { S other(n); if (n > 9) goto high; return other; } low: return S(0); high: return S(9); }
int cpp_test_entry() {
  int sum = direct().v + chosen(-1).v + chosen(4).v * 5 + chosen(10).v * 2;
  return alive == 0 ? sum + 3 : 1;
}
'''),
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
