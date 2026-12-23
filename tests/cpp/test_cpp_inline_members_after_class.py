"""Inline members that are defined after their class ([class.mfct]/1, [dcl.inline]).

`inline` can stand in the class, at the definition or at both. Every unit that
uses such a member defines it as a weak symbol. The other units define nothing.
"""
import pytest

from pcc.backend.elf_x86_64 import parse_relocatable
from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

CLASS = """
extern int live;
struct A {
  int x;
  inline A(int v);
  inline ~A();
  inline operator int() const;
  static inline int two();
  inline int twice() const;
  int plain();
};
inline A::A(int v) : x(v) { ++live; }
inline A::~A() { --live; }
inline A::operator int() const { return x; }
inline int A::two() { return 2; }
int A::twice() const { return 2 * x; }
inline int A::plain() { return A(x + 1).twice(); }
namespace n { struct B { inline B(); int v; }; inline B::B() : v(3) {} }
"""
UNITS = (
    ("other.cpp", CLASS + "int other() { A a(1); return a + a.plain() + A::two() + n::B().v; }"),
    ("entry.cpp", CLASS + """
int live = 0;
int other();
int cpp_test_entry() {
  int result;
  { A a(5); result = a + a.plain() + A::two() + n::B().v; }
  return result + other() + live + 10;
}
"""),
)
MEMBERS = {"_ZN1AC1Ei", "_ZN1AD1Ev", "_ZNK1AcviEv", "_ZN1A3twoEv", "_ZNK1A5twiceEv", "_ZN1A5plainEv", "_ZN1n1BC1Ev"}


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_two_units_define_the_same_members(tmp_path, monkeypatch):
    assert run_owned_cpp(UNITS, tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_result(tmp_path):
    assert run_reference_cpp(UNITS, tmp_path) == 42


def test_only_a_unit_that_uses_them_has_weak_definitions(owned_only):
    first, second = compile_host_cpp((("unused.cpp", CLASS), UNITS[1], UNITS[0])).objects[:2]
    def bindings(item):
        return {symbol.name: symbol.binding for symbol in parse_relocatable(item).symbols
                if symbol.section_index and symbol.name in MEMBERS}
    assert bindings(first) == {}
    assert bindings(second) == dict.fromkeys(MEMBERS, 2)


@pytest.mark.parametrize("source,code", (
    ("struct V { virtual int f(); }; inline int V::f() { return 1; }", "cpp.unsupported.inline-declarations"),
    ("struct V { virtual ~V(); }; inline V::~V() {}", "cpp.unsupported.inline-declarations"),
    ("struct V { virtual inline int f(); };", None),
    ("struct S { constexpr int f() const; };", "cpp.unsupported.inline-member-declarations"),
    ("struct S { inline int f(); }; inline int S::f() { return 1; } inline int S::f() { return 1; }", None),
))
def test_remaining_boundaries_are_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(source)
    assert code in (None, error.value.code)
