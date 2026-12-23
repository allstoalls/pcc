"""The noexcept operator, and exception specifications of templates that depend on their parameters.

C++17 [expr.unary.noexcept], [except.spec]. The operand is not evaluated. The answer counts
every function that it calls, also constructors, conversions and the destructor of its value.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)

COMMON = """#include <utility>
static int calls;
int may(int x = 0) { calls++; return x; }
int safe(int x) noexcept { return x; }
int refused() noexcept(false) { return 1; }
struct Copy {
    int a;
    Copy(int x) : a(x) {}
    Copy(const Copy &o) : a(o.a) {}
    Copy(Copy &&o) noexcept : a(o.a) {}
    ~Copy() {}
    int m() noexcept { return a; }
    int t() { return a; }
};
struct Ends { int a; Ends() noexcept : a(1) {} ~Ends() noexcept(false) {} };
struct Wrapped {
    int a;
    explicit operator bool() const noexcept { return a != 0; }
    operator long() const { return a; }
    bool operator==(const Wrapped &o) const { return a == o.a; }
    bool operator<(const Wrapped &o) const noexcept { return a < o.a; }
};
"""
PROGRAMS = {
    "functions": """static_assert(noexcept(safe(1)) && !noexcept(may()) && noexcept(1 + 2) && !noexcept(refused()));
static_assert(!noexcept(safe(may())) && !noexcept(throw 1) && noexcept(sizeof(may())));
int (*pointer)(int) = safe;
static_assert(!noexcept(pointer(1)) && noexcept(pointer));
int cpp_test_entry() { bool b = noexcept(may(3)); return !b && noexcept(safe(2)) && calls == 0 ? 42 : 1; }
""",
    "classes": """static_assert(!noexcept(Copy(1)) && noexcept(Copy(std::declval<Copy>())) && !noexcept(Copy(std::declval<const Copy &>())));
static_assert(noexcept(std::declval<Copy &>().m()) && !noexcept(std::declval<Copy &>().t()));
static_assert(!noexcept(Ends()) && noexcept(Wrapped()) && !noexcept(Copy(1).m()));
static_assert(noexcept(bool(std::declval<const Wrapped &>())) && !noexcept(long(std::declval<const Wrapped &>())));
static_assert(!noexcept(std::declval<Wrapped>() == std::declval<Wrapped>()));
static_assert(noexcept(std::declval<Wrapped>() < std::declval<Wrapped>()));
struct Base { virtual int f() noexcept { return 1; } virtual int g() { return 2; } virtual ~Base() {} };
struct Derived : Base { int f() noexcept override { return 3; } int g() noexcept override { return 4; } };
static_assert(noexcept(std::declval<Base &>().f()) && !noexcept(std::declval<Base &>().g()));
static_assert(noexcept(std::declval<Derived &>().g()) && noexcept(std::declval<Base &>().~Base()));
int cpp_test_entry() { Derived d; Base &b = d; return b.f() * 10 + b.g() * 3; }
""",
    "conditions-of-templates": """template<class T> int by_size(T) noexcept(sizeof(T) == 4) { return sizeof(T); }
template<class T> int by_call(T t) noexcept(noexcept(safe(t))) { return safe(t); }
template<class T> int by_operand(T &&t) noexcept(noexcept(Copy(static_cast<T &&>(t)))) { return Copy(static_cast<T &&>(t)).a; }
template<class T> int declared(T) noexcept(std::is_enum_v<T>);
enum E { A };
static_assert(noexcept(by_size(1)) && !noexcept(by_size('c')) && noexcept(by_call(1)));
static_assert(noexcept(by_operand(std::declval<Copy>())) && !noexcept(by_operand(std::declval<Copy &>())));
static_assert(noexcept(declared(A)) && !noexcept(declared(1)));
struct Made {
    int a;
    template<class T> Made(T x) noexcept(sizeof(T) < 8) : a((int)x) {}
    template<class T> int get(T x) const noexcept(std::is_same_v<T, int>) { return a + (int)x; }
};
static_assert(noexcept(Made(1)) && !noexcept(Made(1L)) && std::is_nothrow_constructible_v<Made, char>);
static_assert(noexcept(std::declval<Made>().get(1)) && !noexcept(std::declval<Made>().get('c')));
template<class T> struct Box {
    T v;
    bool less(const Box &o) const noexcept(noexcept(std::declval<const T &>() < std::declval<const T &>())) { return v < o.v; }
    int swap(T &o) noexcept(std::is_nothrow_move_constructible_v<T>) { return sizeof(o); }
};
struct Loud { int a; bool operator<(const Loud &o) const { return a < o.a; } };
static_assert(noexcept(std::declval<Box<Wrapped> &>().less(std::declval<Box<Wrapped> &>())));
static_assert(!noexcept(std::declval<Box<Loud> &>().less(std::declval<Box<Loud> &>())));
static_assert(noexcept(std::declval<Box<Copy> &>().swap(std::declval<Copy &>())));
template<class T> constexpr bool quiet = noexcept(T(std::declval<T>()));
template<class T> int chosen(T x) { if constexpr (noexcept(safe(x))) return 7; else return 1; }
struct Later {
    int f() noexcept(noexcept(g()) && noexcept(value.m()) && sizeof(Later) == 4) { return g() + this->g(); }
    int t() noexcept(noexcept(value.t())) { return 1; }
    int g() noexcept { return 1; }
    Copy value;
};
int g();
static_assert(noexcept(std::declval<Later &>().f()) && !noexcept(std::declval<Later &>().t()));
template<class T> struct Same {
    int f() const noexcept(noexcept(g()) && size == 4) { return 1; }
    int g() const noexcept(std::is_class_v<T>) { return size; }
    static constexpr int size = sizeof(T);
};
static_assert(noexcept(std::declval<Same<Loud> &>().f()) && !noexcept(std::declval<Same<int> &>().f()));
int cpp_test_entry() {
    Box<Loud> one{{1}}, two{{2}};
    Copy c(5);
    if (!quiet<int> || !quiet<Copy> || quiet<Ends>) return 1;
    return by_size('c') + by_call(3) + by_operand(c) + one.less(two) + Made(20).get(5L) + chosen(1);
}
""",
}


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_owned_program(name, tmp_path, monkeypatch):
    source = preprocess_cpp(COMMON + PROGRAMS[name], target_triple=TARGET, source_name=name + ".cpp")
    assert run_owned_cpp([(name + ".cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_reference_result(name, tmp_path):
    assert run_reference_cpp([(name + ".cpp", COMMON + PROGRAMS[name])], tmp_path) == 42


def parse(source):
    parser = CppParser(TARGET)
    parser.parse(preprocess_cpp(source, target_triple=TARGET, source_name="noexcept.cpp"))
    return parser


ERRORS = {
    "unknown-name": ("bool b = noexcept(none());", "cpp.undeclared"),
    "not-a-constant": ("template<class T> int f(T x) noexcept(may()) { return 1; } int g = f(1);", None),
    "narrowing": ("template<class T> int f(T x) noexcept(sizeof(T)) { return 1; } int g = f(1);", "cpp.narrowing-conversion"),
    "itself": ("struct S { int f() noexcept(noexcept(g())); int g() noexcept(noexcept(f())); };",
               "cpp.recursive-exception-specification"),
    "bad-operand-of-a-member": ("struct S { int f() noexcept(noexcept(none())); };", "cpp.undeclared"),
    "bad-operand-of-a-template": ("template<class T> int f(T x) noexcept(noexcept(x.none())) { return 1; } int g = f(1);",
                                  "cpp.invalid-member-access"),
}


@pytest.mark.parametrize("name", ERRORS)
def test_errors(name):
    source, code = ERRORS[name]
    with pytest.raises(CppDiagnostic) as caught:
        parse(COMMON + source)
    assert code is None or caught.value.code == code, caught.value


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", ERRORS)
def test_reference_rejects(name, tmp_path):
    rejected, message = reference_rejects([(name + ".cpp", COMMON + ERRORS[name][0])], tmp_path)
    assert rejected, message


def test_a_condition_is_bound_only_where_it_is_needed():
    """[except.spec]/13: a candidate that is not selected needs no answer."""
    parse("template<class T> int f(T *x) noexcept(noexcept(x->none())); int f(int); int g = f(1);")
    parse("template<class T> struct S { T v; int f() noexcept(noexcept(v.none())) { return 1; } }; S<int> s;")


def test_unevaluated_new_expressions_are_diagnosed():
    with pytest.raises(CppDiagnostic) as caught:
        parse("bool b = noexcept(new int);")
    assert caught.value.code == "cpp.unsupported.allocation"
