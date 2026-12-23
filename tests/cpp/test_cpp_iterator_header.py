"""The owned <iterator>, and the constructor of a vector from a range.

C++17 [iterator.synopsis], [iterator.traits], [iterator.operations], [predef.iterators],
[iterator.range], [iterator.container], [sequence.reqmts]/13, [specialized.addressof] and
the conversion `typename X<T>::type(value)` of [expr.type.conv]/1.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)

PROGRAMS = {
    "traits": """#include <iterator>
struct Node { int v; Node *up; Node *down; };
struct Walk {
    typedef int value_type;
    typedef long difference_type;
    typedef int *pointer;
    typedef int &reference;
    typedef std::bidirectional_iterator_tag iterator_category;
    Node *n;
    int &operator*() const { return n->v; }
    Walk &operator++() { n = n->up; return *this; }
    Walk &operator--() { n = n->down; return *this; }
    bool operator!=(const Walk &o) const { return n != o.n; }
};
struct Old : std::iterator<std::input_iterator_tag, char> {};
template<class T, class = void> struct is_iterator { static constexpr bool value = false; };
template<class T> struct is_iterator<T, std::void_t<typename std::iterator_traits<T>::value_type>> {
    static constexpr bool value = true;
};
static_assert(std::is_same<std::iterator_traits<int *>::value_type, int>::value, "pointer");
static_assert(std::is_same<std::iterator_traits<const int *>::value_type, int>::value, "const pointer");
static_assert(std::is_same<std::iterator_traits<const int *>::reference, const int &>::value, "const reference");
static_assert(std::is_same<std::iterator_traits<Walk>::difference_type, long>::value, "class");
static_assert(std::is_base_of<std::input_iterator_tag, std::iterator_traits<Walk>::iterator_category>::value, "tag");
static_assert(std::is_same<std::iterator_traits<Old>::pointer, char *>::value, "iterator");
static_assert(is_iterator<Walk>::value && is_iterator<int *>::value && !is_iterator<int>::value, "no members");
int cpp_test_entry() { return 42; }
""",
    "operations": """#include <iterator>
struct Node { int v; Node *up; Node *down; };
struct Walk {
    typedef int value_type;
    typedef long difference_type;
    typedef int *pointer;
    typedef int &reference;
    typedef std::bidirectional_iterator_tag iterator_category;
    Node *n;
    int &operator*() const { return n->v; }
    Walk &operator++() { n = n->up; return *this; }
    Walk &operator--() { n = n->down; return *this; }
    bool operator!=(const Walk &o) const { return n != o.n; }
};
int cpp_test_entry() {
    int a[5] = {1, 2, 3, 4, 5};
    int *p = a;
    std::advance(p, 3);
    p = std::prev(p);
    if (*std::next(p, 2) != 5 || std::distance(a, p) != 2) return 1;
    Node x[3];
    for (int i = 0; i < 3; ++i) {
        x[i].v = i;
        x[i].up = i < 2 ? &x[i + 1] : nullptr;
        x[i].down = i ? &x[i - 1] : nullptr;
    }
    Walk b{&x[0]}, e{nullptr};
    if (std::distance(b, e) != 3 || *std::next(b, 2) != 2 || *std::prev(std::next(b, 2)) != 1) return 2;
    return 42;
}
""",
    "reverse": """#include <iterator>
int cpp_test_entry() {
    int a[4] = {1, 2, 3, 4}, n = 0;
    std::reverse_iterator<int *> b(a + 4), e(a);
    for (std::reverse_iterator<int *> i = b; i != e; ++i) n = n * 10 + *i;
    if (n != 4321 || e - b != 4 || b[1] != 3 || *(b + 2) != 2 || !(b < e) || *b++ != 4 || *b != 3) return 1;
    return std::make_reverse_iterator(a + 2).base() == a + 2 ? 42 : 2;
}
""",
    "insert": """#include <iterator>
#include <vector>
int cpp_test_entry() {
    std::vector<int> v;
    auto it = std::back_inserter(v);
    *it++ = 40;
    *it = 2;
    return v.size() == 2 ? v[0] + v[1] : 1;
}
""",
    "move": """#include <iterator>
struct M { int v; int moved; };
struct Q { int v; int moved; Q(int n) : v(n), moved(0) {} Q(Q &&o) : v(o.v), moved(0) { o.moved = 1; } };
int cpp_test_entry() {
    M a[2] = {{40, 0}, {2, 0}}; int n = 0; std::move_iterator<M *> e = std::make_move_iterator(a + 2);
    for (std::move_iterator<M *> i(a); i != e; ++i) { M t(*i); n += t.v; }
    Q q(7); std::move_iterator<Q *> one(&q); Q r(*one);
    return q.moved == 1 && r.v == 7 && one->v == 7 && e - std::make_move_iterator(a) == 2 ? n : 1;
}
""",
    "range-access": """#include <iterator>
#include <string>
#include <vector>
int cpp_test_entry() {
    int a[3] = {40, 1, 1}, n = 0;
    std::vector<int> v(a, a + 3);
    const std::vector<int> &c = v;
    for (auto p = std::begin(a); p != std::end(a); ++p) n += *p;
    for (auto p = std::begin(c); p != std::end(c); ++p) n -= *p;
    for (auto p = std::cbegin(v); p != std::cend(v); ++p) n += *p;
    *std::begin(v) = 7;
    std::string s("abc");
    if (n != 42 || v[0] != 7 || std::size(a) != 3 || std::size(s) != 3) return 1;
    return !std::empty(s) && std::data(s)[1] == 'b' && std::data(a) == a && !std::empty(a) ? 42 : 2;
}
""",
    "vector-from-a-range": """#include <iterator>
#include <vector>
struct Count { typedef int value_type; typedef int difference_type; typedef const int *pointer; typedef int reference;
               typedef std::input_iterator_tag iterator_category; int n;
               int operator*() const { return n; } Count &operator++() { ++n; return *this; } bool operator!=(const Count &o) const { return n != o.n; } };
int cpp_test_entry() {
    int a[3] = {40, 1, 1}; std::vector<int> v(a, a + 3), w(v.begin(), v.end()), x(2, 7), y(Count{1}, Count{4}); std::vector<long> z(a, a + 2);
    std::vector<int> u = std::vector<int>(v.begin(), v.end());
    return v.size() == 3 && w[0] == 40 && x.size() == 2 && x[1] == 7 && y.size() == 3 && y[2] == 3 && z[0] == 40 && u.size() == 3 ? 42 : 1;
}
""",
    "typename-conversions-and-addressof": """#include <iterator>
#include <memory>
struct Tag { int n; Tag() : n(3) {} Tag(int k) : n(k) {} };
template<class T> struct Types { typedef Tag tag; typedef long number; typedef T *pointer; };
template<class T> constexpr int made(T) { return typename Types<T>::tag().n + typename Types<T>::tag(4).n + (int)typename Types<T>::number(2.5); }
template<class T> T *null() { return typename Types<T>::pointer(); }
template<class T, class = typename std::iterator_traits<T>::iterator_category> constexpr int iterates(int) { return 1; }
template<class T> constexpr int iterates(long) { return 0; }
struct Odd { int v; };
int cpp_test_entry() {
    Odd odd = {5}; int x = 1; const int y = 2;
    if (made(1) != 9 || null<int>() != nullptr) return 1;
    if (iterates<int *>(0) != 1 || iterates<int>(0) != 0) return 2;
    if (std::addressof(odd) != &odd || std::addressof(odd)->v != 5 || std::addressof(x) != &x || *std::addressof(y) != 2) return 3;
    return 42;
}
""",
}
HEADERS = ("iterator", "memory", "utility", "vector")


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_owned_program(name, tmp_path, monkeypatch):
    assert run_owned_cpp([("iterator.cpp", preprocess_cpp(PROGRAMS[name], target_triple=TARGET))], tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAMS)
def test_reference_result(name, tmp_path):
    assert run_reference_cpp([("iterator.cpp", PROGRAMS[name])], tmp_path) == 42


@pytest.mark.parametrize("target", ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "arm64-apple-darwin",
                                    "x86_64-pc-windows-msvc"))
def test_headers_compile_for_each_target(target):
    source = "".join("#include <" + header + ">\n" for header in HEADERS)
    CppParser(target).parse(preprocess_cpp(source, target_triple=target))


ERRORS = {
    "stream-iterators": ("#include <iterator>\nstd::istream_iterator<int> i;", "cpp.not-a-type"),
    "address-of-a-value": ("#include <memory>\nconst int *p = std::addressof(3);", "cpp.use-of-deleted-function"),
    "vector-from-a-class-that-is-no-iterator": (
        "#include <vector>\nstruct S {}; int f() { S s; std::vector<int> v(s, s); return 0; }", "cpp.no-viable-overload"),
}


@pytest.mark.parametrize("name", ERRORS)
def test_errors(name):
    text, code = ERRORS[name]
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(preprocess_cpp(text, target_triple=TARGET))
    assert error.value.code == code


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
@pytest.mark.parametrize("name", [name for name in ERRORS if name != "stream-iterators"])
def test_reference_rejects_the_same_sources(name, tmp_path):
    rejected, message = reference_rejects([("error.cpp", ERRORS[name][0])], tmp_path)
    assert rejected, message
