"""C++20 `<=>`, the categories of <compare> and the operators that they rewrite.

N4861 [expr.spaceship], [over.match.oper]/3.4, [cmp]. Every program is compiled as
C++20. GAPS are valid C++20 that is not implemented. INVALID must be rejected by
both compilers. The last test is about C++17, which has none of this.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

HEADER = '''#include <compare>
int digit(std::partial_ordering o) { return o < 0 ? 1 : o > 0 ? 3 : o == 0 ? 2 : 4; }
'''
PROGRAMS = (
    ('built-in-operands', 1231421, HEADER + '''
enum class E { a, b };
int calls;
int f(int v) { calls++; return v; }
int cpp_test_entry() {
    double nan = __builtin_nan(""); int list[2] = {0, 0}; const int &r = list[1];
    int total = digit(E::a <=> E::b) * 1000000 + digit(2u <=> 2u) * 100000 + digit('b' <=> 'a') * 10000;
    total += digit(1.0 <=> 2.0) * 1000 + digit(nan <=> 1.0) * 100 + digit(r <=> 0) * 10 + digit(&list[0] <=> list + 1);
    return calls + total + (digit(f(3) <=> f(2)) == 3 ? calls - 2 : 100);
}
'''),
    ('categories', 33554431, HEADER + '''
#include <type_traits>
static_assert(std::is_same_v<decltype(1 <=> 2), std::strong_ordering>);
static_assert(std::is_same_v<decltype(1.0 <=> 2), std::partial_ordering>);
static_assert(std::is_same_v<std::compare_three_way_result_t<int, long>, std::strong_ordering>);
static_assert(std::is_same_v<std::common_comparison_category_t<std::strong_ordering, std::partial_ordering>,
                             std::partial_ordering>);
static_assert(std::is_same_v<std::common_comparison_category_t<std::weak_ordering, std::strong_ordering>,
                             std::weak_ordering>);
static_assert(std::is_same_v<std::common_comparison_category_t<>, std::strong_ordering>);
static_assert(std::is_void_v<std::common_comparison_category_t<int>>);
int cpp_test_entry() {
    std::strong_ordering s = std::strong_ordering::less; std::weak_ordering w = s; std::partial_ordering p = w, u = p;
    u = std::partial_ordering::unordered;
    const bool holds[] = {
        s < 0, s <= 0, s != 0, 0 > s, 0 >= s, 0 != s, w < 0, 0 > w, p < 0, p <= 0, 0 != p, !(u < 0), !(u <= 0), !(u > 0),
        !(u >= 0), !(u == 0), u != 0, s == std::strong_ordering::less, w == s, p == w, std::is_lt(s), std::is_lteq(p),
        std::is_neq(u), !std::is_eq(u), !std::is_gteq(w)};
    int bits = 0;
    for (unsigned n = 0; n < sizeof(holds); n++) bits |= holds[n] << n;
    s = 5 <=> 5;
    return s == std::strong_ordering::equal && s == std::strong_ordering::equivalent && sizeof(s) == 1 ? bits : 0;
}
'''),
    ('rewritten-operators', 305512635, HEADER + '''
struct V { int x; double d; };
std::strong_ordering operator<=>(const V &a, const V &b) { return a.x <=> b.x; }
bool operator==(const V &a, const V &b) { return a.x == b.x; }
struct W {
    int x;
    std::weak_ordering operator<=>(const W &o) const { return x / 10 <=> o.x / 10; }
    std::strong_ordering operator<=>(int v) const { return x <=> v; }
    bool operator==(int v) const { return x == v; }
};
struct F {
    int v;
    friend std::strong_ordering operator<=>(const F &a, const F &b) { return a.v <=> b.v; }
    friend bool operator==(const F &, const F &) = delete;
};
int cpp_test_entry() {
    V a{1, 0}, b{2, 0}; W c{12}, d{17}; F e{1}, f{1};
    int v = (a < b) + (a <= b) * 2 + (a > b) * 4 + (a >= b) * 8 + (a == b) * 16 + (a != b) * 32;
    int w = (c < d) + (c <= d) * 2 + ((c <=> d) == 0) * 4 + (c == 12) * 8 + (12 == c) * 16 + (c != 13) * 32 + (13 != c) * 64;
    int x = (5 < c) + (12 <= c) * 2 + (13 > c) * 4 + (c > 12) * 8 + digit(20 <=> c) * 16;
    int y = (e <= f) + (e >= f) * 2 + (e < f) * 4 + (e > f) * 8;
    return v + w * 100 + x * 100000 + y * 100000000;
}
'''),
    ('templates', 111211, HEADER + '''
template <class T> struct P { T *p; T *get() const { return p; } };
template <class T, class U> std::strong_ordering operator<=>(const P<T> &a, const P<U> &b) noexcept {
    return a.get() <=> b.get();
}
template <class T, class U> bool operator==(const P<T> &a, const P<U> &b) noexcept { return a.get() == b.get(); }
template <class T> bool operator==(const P<T> &a, decltype(nullptr)) noexcept { return a.get() == nullptr; }
template <class T, class U = T> struct Order {
    bool operator()(const T &a, const U &b) const { return (a <=> b) < 0; }
};
template <class T> int less(T a, T b) { return (a <=> b) < 0; }
int cpp_test_entry() {
    int v[2] = {0, 0}; P<int> p{v}, q{v + 1}; P<const int> r{v};
    return (p < q) + (p > q) * 5 + (p == r) * 10 + (p != r) * 5 + ((p != nullptr) + (nullptr != p)) * 100
         + (nullptr == p) * 5 + (p >= r) * 1000 + less(1, 2) * 10000 + less(2.0, 1.0) * 5
         + Order<int>()(1, 2) * 100000;
}
'''),
    ('results', 21131, HEADER + '''
std::strong_ordering ordered(int a) { if (a) return std::strong_ordering::less; return std::strong_ordering::equal; }
std::partial_ordering widened(int a) { return a ? std::strong_ordering::less : std::strong_ordering::greater; }
int taken(std::partial_ordering o) { return digit(o); }
struct Kept { std::weak_ordering o; Kept(std::strong_ordering s) : o(s) {} };
int cpp_test_entry() {
    auto o = 1 <=> 2; Kept kept(3 <=> 3); std::partial_ordering p = o; p = ordered(1);
    return digit(o) + digit(widened(0)) * 10 + taken(ordered(1)) * 100 + digit(p) * 1000 + digit(kept.o) * 10000;
}
'''),
    # A C++20 `!=` and the reversed operands need no `<=>`.
    ('without-the-header', 1111, '''
struct S { int v; bool operator==(const S &o) const { return v == o.v; } bool operator==(int o) const { return v == o; } };
struct T { int v; bool operator==(int o) const { return v == o; } bool operator!=(int o) const { return v == o; } };
int cpp_test_entry() { S a{1}, b{2}; T t{3}; return (a != b) + (1 == a) * 10 + (2 != a) * 100 + (t != 3) * 1000; }
'''),
)
INVALID = (
    ('int f(){return (1<=>2)<0;}', 'cpp.missing-comparison-category'),
    (HEADER + 'int f(){return (1<=>2)==1;}', 'cpp.no-viable-overload'),
    (HEADER + 'int f(){return (1<=>2)<1;}', 'cpp.no-viable-overload'),
    (HEADER + 'int f(int n){return (1<=>2)<n;}', 'cpp.no-viable-overload'),
    (HEADER + 'bool f(){return 1<=>2<=>3==0;}', None),
    (HEADER + 'bool f(int a){return (a<=>2u)<0;}', 'cpp.narrowing-conversion'),
    (HEADER + 'bool f(bool a){return (a<=>1)<0;}', 'cpp.invalid-operands'),
    (HEADER + 'bool f(int*p){return (p<=>nullptr)<0;}', 'cpp.invalid-operands'),
    (HEADER + 'enum E{a};bool f(){return (a<=>1.0)<0;}', 'cpp.invalid-operands'),
    (HEADER + 'struct S{int v;};bool f(S a){return (a<=>a)<0;}', 'cpp.no-viable-overload'),
    (HEADER + 'struct S{int v;std::strong_ordering operator<=>(const S&)const;};bool f(S a){return a==a;}',
     'cpp.no-viable-overload'),
    (HEADER + 'std::strong_ordering f(){return std::partial_ordering::less;}', None),
    (HEADER + 'void f(){std::strong_ordering o;}', 'cpp.no-viable-overload'),
    # A declared operator!= stops the reversed form of the operator== beside it.
    ('struct T{int v;bool operator==(int o)const;bool operator!=(int o)const;};bool f(T t){return 1==t;}',
     'cpp.no-viable-overload'),
)
GAPS = (
    (HEADER + 'static_assert((1<=>2)<0);', 'cpp.unsupported.static-assert'),
    (HEADER + 'struct S{int v;auto operator<=>(const S&)const=default;};', 'cpp.unsupported.syntax'),
    ('struct S{int v;bool operator==(const S&)const=default;};', 'cpp.unsupported.syntax'),
    (HEADER + 'std::partial_ordering f(int a){return a?std::strong_ordering::less:std::partial_ordering::unordered;}',
     'cpp.unsupported.class-conversions'),
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(linux) == compile_host_cpp(linux)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, expected, source, tmp_path, monkeypatch):
    assert run_owned_cpp(units(source), tmp_path, monkeypatch) == expected


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, expected, source, tmp_path):
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_comparisons_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    if code is not None:
        assert caught.value.code == code


@pytest.mark.parametrize('source', [row[0] for row in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_comparisons_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code


def test_cpp17_has_no_three_way_comparison():
    assert 'ordering' not in units('#include <compare>', standard='c++17')[0][1]
    # `<=>` is `<=` and `>` there, and one operator of a pair does not implement the other.
    for source, code in (('bool f(int a,int b){return a<=>b;}', 'cpp.unsupported.syntax'),
                         ('struct S{int v;bool operator==(int o)const;};bool f(S s){return s!=1;}',
                          'cpp.no-viable-overload')):
        with pytest.raises(CppDiagnostic) as caught:
            CppParser('arm64-apple-darwin').parse(units(source, standard='c++17')[0][1])
        assert caught.value.code == code
