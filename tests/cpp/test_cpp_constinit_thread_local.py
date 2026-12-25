"""[dcl.constinit], [basic.stc.thread], [class.copy.elision]."""

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.sizeof_execution import execute_row_pair
from tests.cpp.test_cpp_owned_execution import owned_only


STATE = """
struct State {
  bool first:1;
  bool second:1;
  bool third:1 = true;
  bool fourth:1 = false;
  constexpr State(bool x, bool y) : second(x), first(y) {}
};
"""
RECORD = STATE + """
namespace {
  constinit thread_local State flags = State(false, true);
}
State &current() { return flags; }
int cpp_test_entry() {
  State &s=current();
  if (!s.first || s.second || !s.third || s.fourth) return 1;
  s.second=true;
  return current().first && current().second ? 42 : 2;
}
"""
NUMBERS = """
namespace {
  constinit thread_local int count = 2 * 20;
  thread_local constinit bool on = 1;
}
int cpp_test_entry() { count+=on; return count+on; }
"""
ARGS = """
struct Pair {
  int a;
  int b;
  constexpr Pair(int x, int y) : a(y), b(x) {}
};
namespace { constinit thread_local Pair pair = Pair(4, 6*7); }
int cpp_test_entry() { return pair.b == 4 ? pair.a : 0; }
"""


@pytest.mark.parametrize("source", (RECORD, NUMBERS, ARGS))
def test_constant_initialization_uses_tls_storage(owned_only, source):
    units = (("storage.cpp", source),)
    artifact = compile_host_cpp(units)
    assert artifact == compile_host_cpp(units)
    assert "thread_local" in artifact.ir[0]
    assert "llvm.global_ctors" not in artifact.ir[0]


@pytest.mark.integration
@pytest.mark.parametrize("source", (RECORD, NUMBERS, ARGS))
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_native_thread_storage_matches_cpp20(tmp_path, monkeypatch, source):
    execute_row_pair(tmp_path, monkeypatch, (("storage.cpp", source),), reference_standard="c++20")


@pytest.mark.parametrize("prefix,definition", (
    ("int load();", "constinit thread_local int x=load();"),
    ("int load();", "constinit thread_local State x=State(load(),true);"),
    ("struct T{T(bool n):flag(n){}bool flag;};", "constinit thread_local T t=T(true);"),
    ("class T{constexpr T(int n):i(n){}int i;};", "constinit thread_local T t=T(42);"),
    ("", "constinit thread_local State x=State(true);"),
    ("", "constinit thread_local State x=State(0,1);extern State x;"),
    ("", "constinit thread_local int x=1;constinit thread_local int x=2;"),
    ("", "constinit thread_local int x=1;constinit thread_local int y=x;"),
    ("int load();", "thread_local int x=load();"),
    ("int load();", "thread_local int x[2]={1,load()};"),
    ("int load();", "thread_local State x=State(load(),true);"),
    ("struct T{T();int i;};", "thread_local T x;"),
    ("struct T{~T();int i;};", "thread_local T x;"),
    ("", "thread_local int &x=*new int;"),
    ("", "thread_local static thread_local int x;"),
))
def test_unproved_initializers_never_turn_into_zero_or_dynamic_storage(prefix, definition):
    with pytest.raises(CppDiagnostic):
        CppParser().parse(STATE + prefix + " namespace { " + definition + " }")


@pytest.mark.parametrize("source,code", (
    ("inline thread_local int x;", "cpp.unsupported.thread-local-objects"),
    ("extern int x;thread_local int x;", "cpp.invalid-storage-specifier"),
    ("extern thread_local int x;int x;", "cpp.invalid-storage-specifier"),
    ("thread_local int x;thread_local int x;", "cpp.redefinition"),
    ("thread_local int f();", "cpp.invalid-storage-specifier"),
))
def test_external_declarations_agree(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser().parse(source)
    assert error.value.code == code


def test_thread_object_address_cannot_be_static_initialization():
    tree = CppParser().parse(
        "namespace {constinit thread_local int n=5;} int *ptr=&n;")
    tls, declaration, initializer = tree.ext
    assert declaration.name == "ptr" and declaration.init.expr.value == "0"
    assignment, = initializer.body.block_items
    assert assignment.rvalue.op == "&" and assignment.rvalue.expr.name == tls.name
