"""Read-only scalar properties. See https://learn.microsoft.com/cpp/cpp/property-cpp."""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp import darwin_execution as darwin
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, UNAVAILABLE
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only


DECL = """
struct Link {
    int number;
    Link *following;
    __declspec(property(get=value)) int item;
    int value() const { return number + 1; }
    Link *read_next() { return following; }
    __declspec(property(get=read_next)) Link *next;
};
"""
PROGRAM = DECL + """
struct Pair { int number; Link *following; };
static_assert(sizeof(Link) == sizeof(Pair), "no property storage");
int calls = 0;
Link *once(Link *p) { ++calls; return p; }
int cpp_test_entry() {
    Link tail{19, nullptr}, head{20, &tail};
    const Link &first = head;
    Link *p = once(&head)->next;
    if (p != &tail || p->next) return 0;
    return calls + p->item + first.item;
}
"""


def units(target):
    return (("unit.cpp", preprocess_cpp(PROGRAM, target_triple=target, source_name="unit.cpp")),)


def test_linux_artifacts(owned_only):
    source = units("x86_64-unknown-linux-gnu")
    assert compile_host_cpp(source) == compile_host_cpp(source)


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_source_group(legacy="cpp-darwin-native", name="cpp-darwin-owned")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_native(tmp_path, monkeypatch):
    assert darwin.run_owned_cpp(units(darwin.TARGET), tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference(tmp_path, monkeypatch):
    monkeypatch.setattr(darwin, "STANDARD_OPTIONS", (*darwin.STANDARD_OPTIONS, "-fms-extensions"))
    assert darwin.run_reference_cpp((("unit.cpp", PROGRAM),), tmp_path) == 42


@pytest.mark.parametrize("body", ["p->item = 3;", "int *q = &p->item;", "p->absent;"])
def test_read_only(body):
    with pytest.raises(CppDiagnostic):
        CppParser(darwin.TARGET).parse(DECL + "void f(Link *p) {" + body + "}")
