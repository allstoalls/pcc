"""Partial specializations with an argument from which nothing is deduced.

C++17 [temp.deduct.type]/5, [temp.deduct]/8, [temp.class.spec.match] and, for an
alias template that ignores its arguments, [temp.alias] with CWG issue 1558.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)

PRELUDE = """
template<bool B, class T = void> struct enable_if {};
template<class T> struct enable_if<true, T> { typedef T type; };
template<bool B, class T = void> using enable_if_t = typename enable_if<B, T>::type;
template<class T> struct is_int { static constexpr bool value = false; };
template<> struct is_int<int> { static constexpr bool value = true; };
template<class T> inline constexpr bool is_int_v = is_int<T>::value;
template<class...> using void_t = void;
template<class T, class = void> struct D { static constexpr int v = 0; };
struct Both { typedef int a; typedef int b; static int f(); };
struct One { typedef int a; int b; };
enum class Color { a };
"""
CONSTRUCTED = """
template<class...> struct MakeVoid { typedef void type; };
template<class... T> using Void = typename MakeVoid<T...>::type;
template<class T> T &&declval();
template<class T> struct D<T, Void<decltype(typename T::Call(declval<T *>()))>> { static constexpr int v = 1; };
template<class T> struct D<T, Void<decltype(typename T::Call())>> { static constexpr int v = 2; };
struct Owner { int *p; Owner() : p(nullptr) {} Owner(int *q) : p(q) {} Owner(const Owner &o) : p(o.p) {} ~Owner() {} };
struct Virtual { virtual ~Virtual() {} int k; };
struct Private { class Call { Owner x; bool b = false; }; };
struct Table { class Call { Virtual x; }; };
struct Taking { class Call { Owner x; public: explicit Call(const Taking *) {} }; };
struct Hidden { class Call { Owner x; Call(Hidden *) {} public: Call() = default; }; };
struct Number { class Call { public: Owner x; Call(int) {} }; };
struct Optional { class Call { public: Owner x; Call(Optional *, int = 3) {} Call() = delete; }; };
"""
CASES = {
    "typename-member": (
        "template<class T> struct D<T, typename enable_if<is_int<T>::value>::type> { static constexpr int v = 1; };",
        "D<int>::v == 1 && D<char>::v == 0"),
    "alias-with-expression": (
        "template<class T> struct D<T, enable_if_t<is_int_v<T>>> { static constexpr int v = 1; };"
        "template<class T> struct D<T, enable_if_t<sizeof(T) == 1>> { static constexpr int v = 2; };",
        "D<int>::v == 1 && D<char>::v == 2 && D<long long>::v == 0"),
    "member-types": (
        "template<class T> struct D<T, void_t<typename T::a, typename T::b>> { static constexpr int v = 1; };",
        "D<Both>::v == 1 && D<One>::v == 0 && D<int>::v == 0 && D<Color>::v == 0"),
    "expression": (
        "template<class T> struct D<T, void_t<decltype(T::f())>> { static constexpr int v = 1; };",
        "D<Both>::v == 1 && D<One>::v == 0 && D<int>::v == 0"),
    "operand-types": (
        "template<class T> struct D<T, void_t<decltype(T() + 1)>> { static constexpr int v = 1; };",
        "D<int>::v == 1 && D<double>::v == 1 && D<Both>::v == 0"),
    "deduced-pointer": (
        "template<class T> struct D<T *, void_t<typename T::a>> { static constexpr int v = 1; };",
        "D<Both *>::v == 1 && D<Both>::v == 0 && D<int *>::v == 0"),
    "beside-a-deduced-pattern": (
        "template<class T> struct D<T, void_t<typename T::a>> { static constexpr int v = 1; };"
        "template<class T> struct D<T *, void> { static constexpr int v = 2; };",
        "D<Both *>::v == 2 && D<Both>::v == 1 && D<int>::v == 0"),
    "formed-type-is-compared": (
        "template<class T> struct D<T, typename T::a> { static constexpr int v = 1; };",
        "D<Both>::v == 0 && D<Both, int>::v == 1 && D<Both, char>::v == 0 && D<int, int>::v == 0"),
    # The constructor of the class value is selected, although nothing evaluates the call.
    "constructor-calls": (CONSTRUCTED,
        "D<Private>::v == 2 && D<Table>::v == 2 && D<Taking>::v == 1 && D<Hidden>::v == 2 && D<Number>::v == 0"
        " && D<Optional>::v == 1"),
}
PROGRAMS = {name: PRELUDE + text + "int cpp_test_entry() { return " + check + " ? 42 : 1; }"
            for name, (text, check) in CASES.items()}


@pytest.mark.parametrize("name", CASES)
def test_selection_is_a_constant(name):
    text, check = CASES[name]
    CppParser(TARGET).parse(PRELUDE + text + "static_assert(" + check + ", \"\");")


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_owned_program(tmp_path, monkeypatch):
    assert run_owned_cpp([("select.cpp", PROGRAMS["member-types"])], tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", CASES)
def test_reference_result(name, tmp_path):
    assert run_reference_cpp([("select.cpp", PROGRAMS[name])], tmp_path) == 42


ERRORS = {
    "not-deducible": ("template<class T> struct D<typename enable_if<true, T>::type, void> {};",
                      "cpp.unsupported.class-templates"),
    "duplicate": ("template<class T> struct D<T, typename T::a> {}; template<class U> struct D<U, typename U::a> {};",
                  "cpp.redeclaration"),
    "error-inside-an-instantiation": (
        "template<class T> struct Bad { typedef typename T::missing type; };"
        "template<class T> struct D<T, void_t<typename Bad<T>::type>> {}; D<int> d;", None),
    "two-matches": (
        "template<class T> struct D<T, void_t<typename T::a>> {}; template<class T> struct D<T, void_t<typename T::b>> {};"
        "D<Both> d;", "cpp.unsupported.class-templates"),
}


@pytest.mark.parametrize("name", ERRORS)
def test_errors_are_not_taken_for_a_mismatch(name):
    text, code = ERRORS[name]
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(PRELUDE + text)
    assert code in (None, error.value.code)


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", ERRORS)
def test_reference_rejects_the_same_sources(name, tmp_path):
    rejected, message = reference_rejects([("error.cpp", PRELUDE + ERRORS[name][0])], tmp_path)
    assert rejected, message
