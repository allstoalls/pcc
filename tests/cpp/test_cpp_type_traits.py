"""<type_traits>, the compiler's answers behind it, and the functions of <utility> that use them.

C++17 [meta.unary.cat], [meta.unary.prop], [meta.rel], [meta.trans], [meta.logical], [declval],
[utility.exchange], [utility.as.const]. Each table asks one question about many types, and the
reference compiler gives the same answers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)

TYPES = """#include <type_traits>
#include <utility>
enum E { A };
enum class C : unsigned char { X };
struct Empty {};
struct Pod { int a; char b; };
struct Final final { int a; };
union U { int a; float b; };
struct Dtor { int a; ~Dtor() {} };
struct DtorThrow { int a; ~DtorThrow() noexcept(false) {} };
struct HasThrow { DtorThrow a; };
struct NoDtor { int a; ~NoDtor() = delete; };
struct Ctor { int a; Ctor(int); };
struct ExplicitCtor { int a; explicit ExplicitCtor(int) noexcept; };
struct DefThrow { int a; DefThrow() : a(1) {} };
struct NoDef { int a; NoDef() = delete; };
struct Copy { int a; Copy(const Copy &); Copy &operator=(const Copy &); };
struct NoCopy { int a; NoCopy(const NoCopy &) = delete; NoCopy &operator=(const NoCopy &) = delete; };
struct MoveOnly { int a; MoveOnly(MoveOnly &&) noexcept; MoveOnly &operator=(MoveOnly &&) noexcept; };
struct Virtual { virtual int f(); int a; };
struct Abstract { virtual int f() = 0; };
struct Derived : Pod { int c; };
struct HasCopy { Copy c; int d; };
struct HasRef { int &r; };
struct HasConst { const int c; };
struct Init { int a = 3; };
struct Conv { int a; operator int() const; explicit operator bool() const noexcept; };
class Private { int a; Private(); public: Private(int, int); };
class PrivDtor { ~PrivDtor(); public: int a; };
struct FromPod { int a; FromPod(const Pod &) noexcept; };
struct Two { int a; Two(int, const char *) noexcept; };
template<class T> struct Any { int a; Any(T &&) : a(1) {} template<class V> Any(V &&) noexcept : a(2) {} };
"""


def table(trait, true, false):
    """`std::<trait>_v<arguments>` for each list of arguments, separated by `;`."""
    return "".join("static_assert(%sstd::%s_v<%s>);\n" % (sign, trait, arguments.strip())
                   for sign, lists in (("", true), ("!", false)) for arguments in lists.split(";"))


CATEGORIES = (
    table("is_void", "void; const void", "int; void *")
    + table("is_null_pointer", "std::nullptr_t; const std::nullptr_t", "int *; int")
    + table("is_pointer", "int *; int *const; void *; int (*)(char)", "int; int *&; int[3]; std::nullptr_t")
    + table("is_array", "int[3]; int[]; const int[2]; int[2][3]", "int; int *; int (&)[3]")
    + table("is_function", "int(char); void()", "int (*)(char); int; Empty")
    + table("is_lvalue_reference", "int &; const Pod &", "int; int &&")
    + table("is_rvalue_reference", "int &&", "int; int &")
    + table("is_reference", "int &; int &&", "int; int *")
    + table("is_enum", "E; C; const E", "int; Empty")
    + table("is_class", "Empty; const Pod; Any<int>", "U; E; int; Pod &")
    + table("is_union", "U", "Pod; int")
    + table("is_arithmetic", "int; const bool; double; unsigned char", "E; int *; Pod")
    + table("is_fundamental", "void; long double; std::nullptr_t", "int &; C")
    + table("is_compound", "int *; Pod; int(char); E", "int; void")
    + table("is_object", "int; Pod; int[3]; int *", "int &; void; int(char)")
    + table("is_scalar", "int; E; int *; std::nullptr_t", "Pod; U; int[3]; int &; void"))
PROPERTIES = (
    table("is_const", "const int; int *const; const int[2]", "int; const int *; const int &")
    + table("is_volatile", "volatile int", "int; volatile int *")
    + table("is_empty", "Empty; const Empty", "Pod; Virtual; U; int")
    + table("is_final", "Final", "Pod; int")
    + table("is_polymorphic", "Virtual; Abstract", "Derived; int")
    + table("is_abstract", "Abstract", "Virtual; Pod; int")
    + table("is_aggregate", "Pod; Derived; Init; U; int[2]; HasRef", "Ctor; Private; Virtual; int; Conv &")
    + table("is_trivial", "int; Pod; Derived; Pod[2]; U; E", "Ctor; Dtor; Copy; Virtual; Init; int &; void")
    + table("is_trivially_copyable", "int; Pod; Ctor; Init; Derived; int[3]; HasConst; const Pod",
            "Copy; HasCopy; Dtor; Virtual; MoveOnly; int &; void")
    + table("is_standard_layout", "int; Pod; Dtor; Empty", "Virtual; Derived"))
CONSTRUCTIONS = (
    table("is_default_constructible", "int; Pod; DefThrow; Init; int[2]; Empty",
          "NoDef; Ctor; HasRef; HasConst; Private; Abstract; NoDtor; PrivDtor; int[]; int &; void; int(char)")
    + table("is_nothrow_default_constructible", "int; Pod; Init", "DefThrow; HasThrow; DtorThrow")
    + table("is_trivially_default_constructible", "int; Pod; Pod[2]", "Init; DefThrow; Dtor; Virtual")
    + table("is_copy_constructible", "int; Pod; Copy; HasCopy; HasRef; Any<int>; int &; Dtor",
            "NoCopy; MoveOnly; Abstract; NoDtor; int[2]; int &&; void")
    + table("is_nothrow_copy_constructible", "Pod; Virtual; Any<int>", "Copy; HasCopy; HasThrow")
    + table("is_trivially_copy_constructible", "Pod; HasConst; Any<int>", "Copy; Dtor; Virtual")
    + table("is_move_constructible", "MoveOnly; Copy; int &&; Pod", "NoCopy; NoDtor; void")
    + table("is_nothrow_move_constructible", "MoveOnly; Pod", "Copy; DtorThrow")
    + table("is_trivially_move_constructible", "Pod; Any<int>", "MoveOnly; Copy")
    + table("is_constructible", "int, double; int *, std::nullptr_t; bool, std::nullptr_t; Ctor, int; ExplicitCtor, int; int, Conv; bool, Conv;"
            " Two, int, const char *; Two, char, char *; Private, int, int; FromPod, Derived; const Pod &, Derived &;"
            " Any<int>, double; int &&, int; const int &, double; const char *, const char (&)[4]; Pod, Derived",
            "int *, int; int, C; E, int; int &, int; int &&, int &; char *, Conv; Two, int; Two, int, int; Private;"
            " int, int, int; Pod, FromPod; Ctor, int, int; const char (&)[4], const char (&)[5]; Abstract, Abstract")
    + table("is_nothrow_constructible", "ExplicitCtor, int; Two, int, const char *; bool, Conv", "Ctor, int; int, Conv")
    + table("is_trivially_constructible", "int, double; Pod, const Pod &", "Ctor, int; int, Conv; Copy, const Copy &"))
OTHER_OPERATIONS = (
    table("is_assignable", "int &, double; Pod &, Pod; Copy &, const Copy &; int &, Conv; const Pod *&, Pod *; MoveOnly &, MoveOnly",
          "int, int; const int &, int; NoCopy &, NoCopy; HasConst &, HasConst; E &, int; Pod &, FromPod; MoveOnly &, MoveOnly &")
    + table("is_copy_assignable", "int; Pod; Copy; Any<int>", "NoCopy; MoveOnly; HasRef; HasConst; int[2]; const int; void")
    + table("is_nothrow_copy_assignable", "Pod", "Copy; HasCopy")
    + table("is_trivially_copy_assignable", "Pod; U; int", "Copy; Virtual")
    + table("is_move_assignable", "MoveOnly; Pod", "HasRef; NoCopy")
    + table("is_nothrow_move_assignable", "MoveOnly", "Copy")
    + table("is_trivially_move_assignable", "Pod", "MoveOnly")
    + table("is_destructible", "int; Dtor; int &; Pod[2]; Abstract", "NoDtor; PrivDtor; void; int[]; int(char)")
    + table("is_nothrow_destructible", "Dtor; int", "DtorThrow; HasThrow; NoDtor")
    + table("is_trivially_destructible", "Pod; int; Virtual", "Dtor; HasThrow; NoDtor")
    + table("is_convertible", "int, double; int, Ctor; Conv, int; Derived *, Pod *; Derived &, Pod &; int *, const void *;"
            " int[3], int *; void, void; int, Any<int>; Pod *, bool; int(char), int (*)(char); Conv, bool",
            "int, ExplicitCtor; Pod *, Derived *; const int *, int *; int, E; void, int; int, void; int, int[1];"
            " std::nullptr_t, bool; int (*)(char), void *; NoCopy &, NoCopy; Abstract, Abstract"))
TRANSFORMS = """template<class T, class U> constexpr bool same = std::is_same<T, U>::value;
static_assert(same<std::add_const_t<int>, const int> && same<std::add_volatile_t<int>, volatile int>);
static_assert(same<std::add_cv_t<int>, const volatile int> && same<std::add_const_t<int *>, int *const>);
static_assert(same<std::add_lvalue_reference_t<int>, int &> && same<std::add_lvalue_reference_t<int &&>, int &>);
static_assert(same<std::add_rvalue_reference_t<int>, int &&> && same<std::add_rvalue_reference_t<int &>, int &>);
static_assert(same<std::add_lvalue_reference_t<void>, void> && same<std::add_rvalue_reference_t<const void>, const void>);
static_assert(same<std::add_pointer_t<int &>, int *> && same<std::add_pointer_t<void>, void *>);
static_assert(same<std::remove_pointer_t<int *const>, int> && same<std::remove_pointer_t<const int *>, const int>);
static_assert(same<std::remove_extent_t<int[2][3]>, int[3]> && same<std::remove_extent_t<int[]>, int>);
static_assert(same<std::remove_all_extents_t<int[2][3]>, int> && same<std::remove_all_extents_t<Pod>, Pod>);
static_assert(same<std::decay_t<const int &>, int> && same<std::decay_t<const char (&)[5]>, const char *>);
static_assert(same<std::decay_t<int(char)>, int (*)(char)> && same<std::decay_t<Pod &&>, Pod>);
static_assert(same<std::underlying_type_t<C>, unsigned char> && same<std::underlying_type<C>::type, unsigned char>);
static_assert(std::rank_v<int> == 0 && std::rank_v<int[2][3]> == 2 && std::rank_v<int[][3]> == 2);
static_assert(std::extent_v<int[2][3]> == 2 && std::extent_v<int[2][3], 1> == 3 && std::extent_v<int[]> == 0);
static_assert(std::extent_v<int> == 0 && std::alignment_of_v<double> == alignof(double));
static_assert(std::bool_constant<true>::value && std::negation_v<std::is_enum<int>>);
static_assert(std::conjunction_v<> && !std::disjunction_v<> && std::conjunction_v<std::is_enum<E>, std::is_enum<C>>);
static_assert(!std::conjunction_v<std::is_enum<int>, int> && std::disjunction_v<std::is_enum<int>, std::is_enum<E>, int>);
static_assert(same<std::conjunction<std::is_enum<E>, std::rank<int[1]>>::type, std::integral_constant<unsigned long, 1>>);
"""
UTILITY = """template<class T, class = void> struct has_begin : std::false_type {};
template<class T> struct has_begin<T, std::void_t<decltype(std::declval<const T &>().begin())>> : std::true_type {};
struct Range { int *begin() const; };
struct Late { int *begin(); };
struct Overloaded { int f(); double f() const; };
static_assert(has_begin<Range>::value && !has_begin<Late>::value && !has_begin<int>::value);
static_assert(std::is_same_v<decltype(std::declval<int>()), int &&> && noexcept(std::declval<int>()));
struct Owner {
    int *p;
    Owner(int *q) : p(q) {}
    Owner(Owner &&other) noexcept : p(std::exchange(other.p, nullptr)) {}
};
int utility() {
    int value = 40, count = 1;
    Owner first(&value), second(std::move(first));
    Overloaded o;
    static_assert(std::is_same_v<decltype(std::as_const(o).f()), double> && std::is_same_v<decltype(o.f()), int>);
    int old = std::exchange(count, 5.0);
    return first.p == nullptr && *second.p == 40 && old == 1 && count == 5;
}
"""
IN_TEMPLATES = """template<class T, class U> constexpr int kind() {
    if constexpr (!std::is_constructible_v<T, U>) return 0;
    else if constexpr (std::is_trivially_constructible_v<T, U>) return 1;
    else return std::is_nothrow_constructible<T, U>::value ? 2 : 3;
}
template<class T> struct Holder {
    static constexpr bool direct = __is_trivially_destructible(T) && __is_assignable(T &, const T &);
    std::enable_if_t<std::is_enum_v<T>, int> only = 7;
};
template<class T, class... Args> struct Made { static constexpr int value = __is_constructible(T, Args...) + 2 * sizeof...(Args); };
static_assert(Holder<E>::direct && Made<Two, int, const char *>::value == 5 && Made<Two>::value == 0);
"""


def program(declarations, result="42"):
    return TYPES + declarations + "int cpp_test_entry() { return " + result + "; }\n"


PROGRAMS = {
    "categories": program(CATEGORIES), "properties": program(PROPERTIES),
    "constructions": program(CONSTRUCTIONS), "other-operations": program(OTHER_OPERATIONS),
    "transforms": program(TRANSFORMS), "utility": program(UTILITY, "utility() ? 42 : 1"),
    "in-templates": program(IN_TEMPLATES + "Holder<E> holder;\n", "holder.only * 6 + kind<Pod, int>() + kind<int, char>() * 10"
                            " + kind<ExplicitCtor, int>() * 100 + kind<Ctor, int>() * 1000 - 3210"),
}


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_owned_program(name, tmp_path, monkeypatch):
    source = preprocess_cpp(PROGRAMS[name], target_triple=TARGET, source_name=name + ".cpp")
    assert run_owned_cpp([(name + ".cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_reference_result(name, tmp_path):
    assert run_reference_cpp([(name + ".cpp", PROGRAMS[name])], tmp_path) == 42


def parse(source, target=TARGET):
    parser = CppParser(target)
    parser.parse(preprocess_cpp(source, target_triple=target, source_name="traits.cpp"))
    return parser


@pytest.mark.parametrize("target", ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"))
def test_answers_do_not_depend_on_the_target(target):
    parse(TYPES + CATEGORIES + PROPERTIES + CONSTRUCTIONS + OTHER_OPERATIONS, target)


def test_deleted_functions_follow_the_standard():
    """[class]/6: the destructor is not deleted, nor is every copy operation, nor every default constructor.

    Some compilers count these classes as trivial.
    """
    parse(TYPES + "static_assert(!__is_trivially_copyable(NoDtor) && !__is_trivially_copyable(NoCopy));\n"
          "static_assert(!__is_trivial(NoDef) && !__is_trivial(HasRef) && !__is_trivial(HasConst));\n"
          "static_assert(__is_trivially_copyable(NoDef) && __is_trivially_copyable(HasConst));\n")


ERRORS = {
    "incomplete-class": ("struct Later; bool b = std::is_constructible_v<Later>;", "cpp.incomplete-class"),
    "incomplete-destruction": ("struct Later; bool b = std::is_destructible_v<Later>;", "cpp.incomplete-class"),
    "no-types": ("bool b = __is_constructible();", None),
    "too-many-types": ("bool b = __is_enum(int, int);", "cpp.template-argument-count"),
    "too-few-types": ("bool b = __is_assignable(int);", "cpp.template-argument-count"),
    "underlying-type-of-int": ("std::underlying_type_t<int> v;", "cpp.invalid-underlying-type"),
    "as-const-of-an-rvalue": ("int f(); int g() { return std::as_const(f()); }", "cpp.use-of-deleted-function"),
    "base-is-no-class": ("template<class T> struct D : std::remove_const<T>::type {}; D<int> d;", "cpp.invalid-base"),
}


@pytest.mark.parametrize("name", ERRORS)
def test_errors(name):
    source, code = ERRORS[name]
    with pytest.raises(CppDiagnostic) as caught:
        parse(TYPES + source)
    assert code is None or caught.value.code == code, caught.value


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", ERRORS)
def test_reference_rejects(name, tmp_path):
    rejected, message = reference_rejects([(name + ".cpp", TYPES + ERRORS[name][0])], tmp_path)
    assert rejected, message


@pytest.mark.parametrize("source", (
    "std::common_type_t<int, long> v;", "std::invoke_result_t<int(int), int> v;",
    "bool b = std::is_member_pointer_v<int Pod::*>;", "auto s = std::make_index_sequence<3>();",
))
def test_parts_without_an_implementation_are_diagnosed(source):
    with pytest.raises(CppDiagnostic):
        parse(TYPES + source)
