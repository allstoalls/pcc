"""Attributes that change no meaning: C++17 [dcl.attr], C++20 [dcl.attr.likelihood]."""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)

PROGRAM = """
struct [[deprecated("old, (really)")]] Old { int v [[maybe_unused]]; [[nodiscard]] int get() const { return v; } };
enum class [[nodiscard]] Kind { a [[deprecated]], b };
template<class T> [[nodiscard]] [[maybe_unused]] constexpr T twice(T v) { return v + v; }
[[gnu::noinline, gnu::cold]] int fall(int n) {
  switch (n) { case 1: n += 1; [[gnu::fallthrough]]; case 2: n += 2; [[clang::fallthrough]]; default: n -= 4; }
  return n;
}
constexpr auto labeled asm("some.name") = 7;
constexpr int row[2] __asm__("a" "b") __attribute__((unused)) = {1, 2};
[[nodiscard]] inline int pick([[maybe_unused]] int unused, int n) {
  if (n > 3) [[unlikely]] { return 1; } else [[likely]] n += 0;
  switch (n) { case 1: n += 1; [[fallthrough]]; case 2: n += 10; break; [[unlikely]] default: n = 0; }
  [[maybe_unused]] int local = 3; int sub[3] = {1, 2, 3}; int at = sub[sub[0]];
  return n + at;
}
[[nodiscard, noreturn]] int stop();
int cpp_test_entry() {
  Old o{4};
  constexpr int inner asm("inner") = -9;
  return pick(0, 1) + twice(12) + o.get() + (Kind::b == Kind::a ? 9 : 0) + fall(1) + labeled + row[1] + inner;
}
"""


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_hints_leave_the_program_unchanged(tmp_path, monkeypatch):
    assert run_owned_cpp([("hints.cpp", PROGRAM)], tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_result(tmp_path):
    assert run_reference_cpp([("hints.cpp", PROGRAM)], tmp_path) == 42


def test_an_attribute_beside_a_hint_keeps_its_meaning():
    parser = CppParser(TARGET)
    parser.parse("[[nodiscard, noreturn]] int stop(); [[nodiscard]] int go(); [[gnu::cold, gnu::noreturn]] int end();")
    assert parser.scope.lookup("stop").overloads[0].noreturn
    assert parser.scope.lookup("end").overloads[0].noreturn
    assert not parser.scope.lookup("go").overloads[0].noreturn


@pytest.mark.parametrize("source", (
    "struct [[gnu::packed]] S { char c; int n; };",
    "struct E {}; struct S { [[no_unique_address]] E e; int n; };",
    "struct [[nodiscard, gnu::packed]] S { char c; int n; };",
    'static int x asm("y") = 1;',
    'extern int x asm("y");',
    'inline constexpr int x asm("y") = 1;',
))
def test_attributes_that_change_a_layout_or_a_symbol_are_diagnosed(source):
    with pytest.raises(CppDiagnostic):
        CppParser(TARGET).parse(source)
