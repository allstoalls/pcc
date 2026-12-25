"""[class.bit], [expr.sizeof], [expr.unary.op] and [dcl.init.ref]."""

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.sizeof_execution import execute_row_pair
from tests.cpp.test_cpp_owned_execution import owned_only
from tests.cpp.owned_execution import compile_host_cpp


FLAGS = """
struct Flags {
  constexpr Flags(bool a, bool b) : a_(a), b_(b) {}
  bool enabled() const { return a_; }
  void enable(bool v) { a_ = v; }
  bool b() const { return b_; }
  bool c() const { return c_; }
private:
  bool a_ : 1 = true;
  bool b_ : 1 = false;
  bool c_ : 1 = true;
};
static_assert(sizeof(Flags) == 1, "flags share one byte");
int cpp_test_entry() {
  Flags s(false, true);
  if (s.enabled() || !s.b() || !s.c()) return 1;
  s.enable(true);
  if (!s.enabled() || !s.b() || !s.c()) return 2;
  s.enable(false);
  return !s.enabled() && s.b() && s.c() ? 42 : 3;
}
"""

CASES = {
    "constructor": FLAGS,
    "beyond-one-byte": """
        struct Bits { bool a:1,b:1,c:1,d:1,e:1,f:1,g:1,h:1,i:1,j:1; };
        static_assert(sizeof(Bits)==2, "ten bits");
        int cpp_test_entry() {
          Bits s;
          s.a=true; s.b=false; s.c=true; s.d=false; s.e=true; s.f=false;
          s.g=true; s.h=true; s.i=true; s.j=true;
          s.h=false; s.j=false;
          unsigned char *bytes=reinterpret_cast<unsigned char *>(&s);
          if (bytes[0]!=85 || (bytes[1]&3)!=1) return 2;
          return s.a && !s.b && s.g && !s.h && s.i && !s.j ? 42 : 1;
        }
    """,
    "ordinary-fields": """
        struct Mixed { int prefix; bool a:1; bool b:1; char c; bool d:1; int suffix; };
        static_assert(sizeof(Mixed)==12, "natural alignment");
        int cpp_test_entry() {
          Mixed s;
          s.prefix=20; s.suffix=22; s.c=7;
          s.a=2; s.b=false; s.d=true;
          if (!s.a || s.b || !s.d || s.c!=7) return 1;
          return s.prefix+s.suffix;
        }
    """,
}


@pytest.mark.parametrize("name", CASES)
def test_bit_field_storage_and_uses_are_deterministic(owned_only, name):
    units = ((name + ".cpp", CASES[name]),)
    assert compile_host_cpp(units) == compile_host_cpp(units)


@pytest.mark.integration
@pytest.mark.parametrize("name", CASES)
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_bit_field_execution_against_reference(tmp_path, monkeypatch, name):
    # Default member initializers on bit-fields are a C++20 extension.
    standard = "c++20" if name == "constructor" else "c++17"
    execute_row_pair(tmp_path, monkeypatch, ((name + ".cpp", CASES[name]),),
                     reference_standard=standard)


@pytest.mark.parametrize("body", (
    "return sizeof(s.flag);",
    "return sizeof(Flags::flag);",
    "bool *p = &(s.flag); return 0;",
    "bool &r = s.flag; return 0;",
    "return sizeof(s.flag = true);",
    "return sizeof((s.flag, s.flag));",
    "return sizeof((s.other ? s.other : s.flag));",
))
def test_bit_fields_never_acquire_an_ordinary_address(body):
    with pytest.raises(CppDiagnostic) as error:
        CppParser().parse("struct Flags { bool flag:1; bool other; };"
                          "int test(Flags &s) {" + body + "}")
    assert error.value.code in ("cpp.invalid-sizeof", "cpp.invalid-reference-binding",
                                "cpp.not-lvalue", "cpp.unsupported.classes",
                                "cpp.unsupported.reference-temporaries")


@pytest.mark.parametrize("decl,code", (
    ("bool a:0;", "cpp.invalid-bit-field"), ("bool a:2;", "cpp.unsupported.classes")))
def test_other_widths_stay_diagnosed(decl, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser().parse("struct S {" + decl + "};")
    assert error.value.code == code


@pytest.mark.parametrize("source", (
    "struct S { bool a:1+0; };",
    "struct S { bool a:1; }; void test(S &s) { s.a |= true; }",
    "struct S { bool a:1; }; int test(S &s) { const bool &r = s.a; return r; }",
))
def test_former_gaps_are_admitted(source):
    CppParser().parse(source)
