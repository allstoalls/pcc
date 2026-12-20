"""N4659 [support.exception], [std.exceptions], [expr.ass] and [except.ctor].

These programs exercise normal lifetime and virtual what() calls. They do
not assume support for throwing or catching an exception.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TARGET as ELF_TARGET, compile_host_cpp

MESSAGES = """
#include <exception>
#include <stdexcept>
#include <cstring>
bool check(const std::exception &e, const char *s) { return strcmp(e.what(), s) == 0; }
int cpp_test_entry() {
    std::runtime_error a("old");
    {
        char text[] = "Failed to load string";
        std::runtime_error b(text);
        text[0] = 'x';
        std::runtime_error c(b);
        if (!check(b, "Failed to load string") || !check(c, b.what())) return 1;
        std::runtime_error &result = (a = c);
        if (&result != &a) return 2;
    }
    a = a;
    if (!check(a, "Failed to load string")) return 3;
    std::invalid_argument invalid("bad axis number");
    std::invalid_argument other("");
    other = invalid;
    std::logic_error logic(other);
    if (!check(logic, "bad axis number")) return 4;
    std::domain_error d("d");
    std::out_of_range r("r");
    std::length_error l("l");
    std::range_error x("x");
    std::overflow_error y("y");
    std::underflow_error z("z");
    if (!check(d,"d") || !check(r,"r") || !check(l,"l")) return 5;
    return check(x,"x") && check(y,"y") && check(z,"z") ? 42 : 6;
}
"""

ORDER = """
struct Value {
    int n;
    Value &operator=(const Value &v) { n = v.n; return *this; }
};
int trace = 0;
Value &right(Value &v) { trace = trace*10 + 1; return v; }
Value &left(Value &v, Value &source) {
    trace = trace*10 + 2;
    source.n = 42;
    return v;
}
int cpp_test_entry() {
    Value a{0}, b{1};
    Value &result = (left(a,b) = right(b));
    if (&result != &a || trace != 12) return 1;
    return result.n;
}
"""

TYPE_ERRORS = """
#include <typeinfo>
#include <typeinfo>
#include <cstring>
const std::type_info *identity(const std::type_info &value) { return &value; }
bool same_message(const std::exception &a, const std::exception &b) {
    const char *text = a.what();
    return text && *text && strcmp(text, b.what()) == 0;
}
int cpp_test_entry() {
    std::bad_cast a;
    std::bad_cast b(a);
    std::bad_typeid c;
    std::bad_typeid d(c);
    if (!same_message(a, b) || !same_message(c, d)) return 1;
    if (&(a = b) != &a || &(c = d) != &c) return 2;
    a = a;
    d = d;
    return same_message(a, b) && same_message(c, d) ? 42 : 3;
}
"""

ALLOCATION_ERRORS = """
#include <new>
#include <new>
#include <exception>
#include <cstring>
bool same(const std::exception &a, const std::exception &b) {
    const char *text = a.what();
    return text && *text && strcmp(text, b.what()) == 0;
}
const std::bad_alloc &base(const std::bad_array_new_length &item) { return item; }
int cpp_test_entry() {
    std::bad_alloc plain;
    std::bad_alloc copy(plain);
    std::bad_array_new_length array;
    std::bad_array_new_length other(array);
    copy = array;
    if (!same(plain, copy) || !same(base(array), other)) return 1;
    if (&(copy = plain) != &copy || &(other = array) != &other) return 2;
    copy = copy;
    other = other;
    return same(plain, copy) && same(base(other), array) ? 42 : 3;
}
"""

PROGRAMS = {
    "messages": MESSAGES, "order": ORDER, "type_errors": TYPE_ERRORS,
    "allocation_errors": ALLOCATION_ERRORS,
}


def test_allocation_errors_link_without_an_allocator():
    source = """
    #include <new>
    #include <typeinfo>
    int cpp_test_entry() {
        std::bad_array_new_length a;
        std::bad_array_new_length b(a);
        std::bad_alloc c;
        c = b;
        const std::exception &e = b;
        return *e.what() && *c.what() ? 42 : 0;
    }
    """
    unit = ("errors.cpp", preprocess_cpp(source, target_triple=ELF_TARGET))
    assert compile_host_cpp((unit,)).executable.startswith(b"\x7fELF")


def test_assignment_from_private_base_keeps_access_check():
    source = """
    struct Base { Base& operator=(const Base& other) { return *this; } };
    class Child : private Base {};
    void f(Base& a, const Child& b) { a = b; }
    """
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(source)
    assert error.value.code == "cpp.inaccessible-base"


def test_type_info_has_no_invented_layout():
    source = "#include <typeinfo>\nstd::type_info instance;"
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(preprocess_cpp(source, target_triple=TARGET))
    assert error.value.code == "cpp.incomplete-class"


@pytest.mark.parametrize("name", PROGRAMS)
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_owned_execution(name, tmp_path, monkeypatch):
    source = preprocess_cpp(PROGRAMS[name], target_triple=TARGET, source_name="error.cpp")
    assert run_owned_cpp([("error.cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.integration
@pytest.mark.parametrize("name", PROGRAMS)
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_execution(name, tmp_path):
    assert run_reference_cpp([("error.cpp", PROGRAMS[name])], tmp_path) == 42


OWNER = """
int source();
int run(int) noexcept;
int run(double);
struct Member { Member() {} ~Member() {} };
struct Owner { Member m; int n; Owner() { BODY } ~Owner() {} };
"""


def test_nonthrowing_invocation_with_closed_arguments():
    CppParser(TARGET).parse(OWNER.replace("BODY", "n = run(1);"))


@pytest.mark.parametrize("body", [
    "n = run(source());",
    "n = run(1.0);",
    "n = 0; __atomic_fetch_add(&n, source(), 5);",
])
def test_constructor_cannot_hide_unknown_call_effects(body):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(OWNER.replace("BODY", body))
    assert error.value.code == "cpp.unsupported.destructor-subobjects"


def test_throw_still_requires_unwinding():
    source = '#include <stdexcept>\nvoid f(){throw std::runtime_error("bad");}'
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(preprocess_cpp(source, target_triple=TARGET))
    assert error.value.code == "cpp.unsupported.exceptions"
