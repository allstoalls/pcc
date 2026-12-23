"""Constexpr variable templates with external linkage that are bound for each specialization.

C++17 [temp]/1, [temp.variadic], [temp.param]/9, [dcl.constexpr]/9, and CWG2387 for the linkage
of a template without `inline`. An object exists only where an address needs one, and every
unit that needs it names the same object.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)

TRAITS = """namespace t {
template<class T, class U> struct same { static constexpr bool value = false; };
template<class T> struct same<T, T> { static constexpr bool value = true; };
template<class T, class... A> struct none { static constexpr bool value = true; };
template<class T, class B, class... A> struct none<T, B, A...> {
    static constexpr bool value = !same<T, B>::value && none<T, A...>::value;
};
template<class T, class... A> inline constexpr bool absent_v = none<T, A...>::value;
template<int A, int... V> constexpr int count_v = sizeof...(V) * 10 + A;
template<class T, int N = sizeof(T)> constexpr T wide_v = T(N) * 3;
template<class T> constexpr float ratio_v = 1.5f;
enum class Mode : unsigned char { OFF, ON = 7 };
template<class T> constexpr Mode mode_v = sizeof(T) > 2 ? Mode::ON : Mode::OFF;
}
"""
PROGRAMS = {
    "values": (("values.cpp", TRAITS + """int cpp_test_entry() {
    if (!t::absent_v<int, char, long> || t::absent_v<int, char, int> || !t::absent_v<int>) return 1;
    if (t::count_v<3> != 3 || t::count_v<3, 9, 9> != 23) return 2;
    if (t::wide_v<int> != 12 || t::wide_v<short, 5> != 15) return 3;
    if (t::ratio_v<int> * 4 != 6.0f || t::mode_v<int> != t::Mode::ON || t::mode_v<char> != t::Mode::OFF) return 4;
    static_assert(t::absent_v<int, long> && sizeof(t::wide_v<long>) == 8);
    int sized[t::count_v<2, 0>];
    return sizeof(sized) == 48 ? 42 : 5;
}
"""),),
    "uses-in-templates": (("uses.cpp", TRAITS + """template<class T> struct User {
    static constexpr bool v = t::absent_v<T, int, char>;
    int a[t::count_v<3, 1, 2>];
    int get() { return t::absent_v<T, long> ? 1 : 2; }
};
template<class T> int take(T x) { return t::absent_v<T, short, long> + t::wide_v<T> + x; }
template<class T> inline constexpr bool again_v = !t::absent_v<T, int>;
template<class T> struct Derived : t::same<T, long> { static constexpr int k = again_v<T> ? 5 : 6; };
int cpp_test_entry() {
    if (User<int>::v || !User<long>::v || sizeof(User<int>) != 92) return 1;
    if (User<int>().get() != 1 || User<long>().get() != 2) return 2;
    if (take(3) != 16 || take(3L) != 27) return 3;
    if (Derived<int>::k != 5 || Derived<long>::k != 6 || !Derived<long>::value) return 4;
    return 42;
}
"""),),
    "one-object-in-two-units": (("left.cpp", TRAITS + """const int *there();
int cpp_test_entry() {
    const bool &named = t::absent_v<int, long>;
    if (!named || *there() != 15 || there() != &t::count_v<5, 1>) return 1;
    return &t::wide_v<int> != &t::wide_v<int, 5> && *&t::wide_v<int> == 12 ? 42 : 2;
}
"""), ("right.cpp", TRAITS + "const int *there() { return &t::count_v<5, 1>; }\n")),
}
SYMBOLS = """template<class T, class... A> inline constexpr int n = sizeof...(A);
namespace a { namespace b {
template<int... V> inline constexpr long s = sizeof...(V);
template<class T, T V> constexpr T c = V;
} }
template<class T> struct W { T t; };
const int *p[] = {&n<int>, &n<W<int>, W<int>, int *>, &a::b::c<int, 4>};
const long *q = &a::b::s<1, -2>;
"""


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_owned_program(name, tmp_path, monkeypatch):
    assert run_owned_cpp(list(PROGRAMS[name]), tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_reference_result(name, tmp_path):
    assert run_reference_cpp(list(PROGRAMS[name]), tmp_path) == 42


def test_symbols_of_the_objects():
    tree = CppParser(TARGET).parse(SYMBOLS)
    names = {node.name for node in tree.ext if getattr(node, "definition_linkage", "") == "external_odr_data"}
    assert names == {"_Z1nIiJEE", "_Z1nI1WIiEJS1_PiEE", "_ZN1a1b1cIiLi4EEE", "_ZN1a1b1sIJLi1ELin2EEEE"}


def test_a_value_needs_no_object():
    tree = CppParser(TARGET).parse("template<class... A> constexpr int n = sizeof...(A); int f() { return n<int> + n<>; }")
    assert not any(getattr(node, "definition_linkage", "") for node in tree.ext)


ERRORS = {
    "pack-not-expanded": ("template<class... A> constexpr int n = sizeof(A); int f() { return n<int>; }",
                          "cpp.invalid-pack"),
    "too-few-arguments": ("template<class T, class... A> constexpr int n = 1; int f() { return n<>; }",
                          "cpp.template-argument-count"),
    "wrong-kind": ("template<int... V> constexpr int n = 1; int f() { return n<int>; }", "cpp.template-argument-kind"),
    "write": ("template<class T, int N = 1> constexpr int n = N; int f() { return n<int> = 2; }", "cpp.const-assignment"),
    "redefinition": ("template<class T, int N> constexpr int n = N; template<class T, int N> constexpr int n = N;",
                     "cpp.redeclaration"),
    "not-constant": ("int g(); template<class... A> constexpr int n = g(); int f() { return n<int>; }",
                     "cpp.unsupported.dynamic-initialization"),
}


@pytest.mark.parametrize("name", ERRORS)
def test_errors(name):
    text, code = ERRORS[name]
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(text)
    assert error.value.code == code


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", ERRORS)
def test_reference_rejects(name, tmp_path):
    rejected, message = reference_rejects([("rejected.cpp", ERRORS[name][0])], tmp_path)
    assert rejected, message
