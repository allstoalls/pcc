"""std::ranges without views: access, borrowed ranges, subrange and the algorithms.

N4861 [range.access], [range.range], [range.dangling], [range.subrange],
[range.iter.ops], [algorithm.syn], [func.identity], [range.cmp], [iterator.range].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('access-and-projections', 234098386, r'''
#include <algorithm>
#include <array>
#include <functional>
#include <ranges>
#include <string>
#include <string_view>
#include <vector>
''' + RECORDER + r'''

// A pointer to a member function can be a projection.
struct Item {
    int key;
    char tag;
    int score() const { return key * 10 + tag % 10; }
};
struct ByKey { int operator()(const Item &i) const { return i.key; } };

// A range whose end has another type.
struct Text { const char *p; };
struct Nul {};
bool operator==(const char *p, Nul) { return *p == 0; }
namespace lib {
struct View {
    const int *p; int n;
};
constexpr const int *begin(const View &v) { return v.p; }
constexpr const int *end(const View &v) { return v.p + v.n; }
struct Wrap {
    const char *p;
    const char *begin() const { return p; }
    Nul end() const { return Nul(); }
};
template<class T> struct Ref {
    const T *p; unsigned long n;
    constexpr const T *begin() const { return p; }
    constexpr const T *end() const { return p + n; }
};
}
namespace std::ranges {
template<class T> inline constexpr bool enable_borrowed_range<lib::Ref<T>> = true;
}

template<class C> void show(const char *name, const C &c) {
    printf("%s:", name);
    for (auto i = c.begin(); i != c.end(); ++i) printf(" %d", int(*i));
    printf("\n");
}
struct Counter { int n; int operator()() { return ++n; } };
bool even(int n) { return n % 2 == 0; }

static_assert(std::ranges::enable_borrowed_range<lib::Ref<int>>);
static_assert(!std::ranges::enable_borrowed_range<std::vector<int>>);
static_assert(std::is_same_v<std::ranges::borrowed_iterator_t<std::vector<int>>, std::ranges::dangling>);
static_assert(std::is_same_v<std::ranges::borrowed_iterator_t<std::vector<int> &>, std::vector<int>::iterator>);
static_assert(std::is_same_v<std::ranges::borrowed_iterator_t<lib::Ref<int>>, const int *>);
static_assert(std::is_same_v<std::ranges::range_value_t<std::string>, char>);
static_assert(std::is_same_v<std::ranges::range_reference_t<const std::vector<long>>, const long &>);
static_assert(std::is_same_v<std::ranges::range_difference_t<int[4]>, std::ptrdiff_t>);
static_assert(std::is_same_v<std::ranges::sentinel_t<lib::Wrap>, Nul>);
static_assert(std::is_same_v<std::iter_value_t<const int *>, int>);

void access() {
    int a[5] = {5, 3, 1, 4, 2};
    std::vector<int> v(a, a + 5);
    const std::string s = "hello";
    lib::View w{a + 1, 3};
    printf("%d %d %c %d\n", *std::ranges::begin(a), *std::ranges::begin(v), *std::ranges::begin(s), *std::ranges::begin(w));
    printf("%d %d %d %d\n", int(std::ranges::size(a)), int(std::ranges::size(v)), int(std::ranges::size(s)), int(std::ranges::size(w)));
    printf("%d %d %d %d\n", std::ranges::empty(a), std::ranges::empty(v), std::ranges::empty(s), std::ranges::empty(w));
    printf("%d %d %s %d\n", *std::ranges::data(a), *std::ranges::data(v), std::ranges::data(s), *std::ranges::data(w));
    printf("%d %d\n", int(std::ranges::ssize(v)), *std::ranges::cbegin(v));
    printf("%d %c %d\n", *std::ranges::rbegin(a), *std::ranges::rbegin(s), *std::ranges::rbegin(w));
    printf("%d %d\n", int(std::ranges::distance(a)), int(std::ranges::distance(lib::Wrap{"count"})));
    const int *p = std::ranges::next(a + 0, 2);
    printf("%d %d %d\n", *p, *std::ranges::prev(p), int(std::ranges::next(p, 9, a + 5) - a));
    const char *t = "abcdef";
    printf("%d\n", int(std::ranges::advance(t, 9, Nul())));
}
void searching() {
    std::vector<int> v = {4, 8, 15, 16, 23, 42};
    printf("%d %d\n", int(std::ranges::find(v, 16) - v.begin()), int(std::ranges::find(v, 17) == v.end()));
    printf("%d\n", int(*std::ranges::find_if(v, [](int n) { return n % 2; })));
    printf("%d\n", int(*std::ranges::find_if_not(v.begin(), v.end(), even)));
    printf("%d %d %d\n", std::ranges::any_of(v, even), std::ranges::all_of(v, even), std::ranges::none_of(v, even));
    printf("%d %d\n", int(std::ranges::count(v, 4)), int(std::ranges::count_if(v, even)));
    lib::Wrap w{"find the z here"};
    printf("%s\n", std::ranges::find(w.begin(), w.end(), 'z'));
    printf("%d\n", int(std::ranges::count(w, 'e')));
    std::array<Item, 3> items = {Item{3, 'a'}, Item{1, 'b'}, Item{2, 'c'}};
    printf("%c\n", std::ranges::find(items, 1, ByKey())->tag);
    int sum = 0;
    auto r = std::ranges::for_each(items, [&sum](int k) { sum += k; }, ByKey());
    printf("%d %d\n", sum, int(r.in == items.end()));
    int x[] = {1, 2, 3, 1, 2, 3}, y[] = {2, 3};
    printf("%d %d %d\n", int(std::ranges::search(x, y).begin() - x), int(std::ranges::find_end(x, y).begin() - x), int(std::ranges::find_first_of(x, y) - x));
    printf("%d %d\n", int(std::ranges::adjacent_find(x) - x), int(std::ranges::search_n(x, 1, 3).begin() - x));
    printf("%d %d\n", std::ranges::equal(x, y), std::ranges::equal(y, y));
    auto m = std::ranges::mismatch(x, y);
    printf("%d %d\n", int(m.in1 - x), int(m.in2 - y));
    printf("%d %d\n", std::ranges::lexicographical_compare(x, y), std::ranges::lexicographical_compare(y, x));
    printf("%d\n", std::ranges::is_permutation(v, v));
}
void writing() {
    std::string s = "Hello World";
    std::string out;
    std::ranges::transform(s, std::back_inserter(out), [](unsigned char c) { return char(c >= 'A' && c <= 'Z' ? c + 32 : c); });
    printf("%s\n", out.c_str());
    auto r = std::ranges::transform(s, s.begin(), [](char c) { return char(c == ' ' ? '_' : c); });
    printf("%s %d %d\n", s.c_str(), int(r.in == s.end()), int(r.out == s.end()));
    std::vector<int> v = {3, 1, 2}, w;
    std::ranges::copy(v, std::back_inserter(w));
    std::ranges::copy_if(v, std::back_inserter(w), even);
    show("copy", w);
    int sums[3];
    std::ranges::transform(v, v, sums, [](int a, int b) { return a * b; });
    printf("%d %d %d\n", sums[0], sums[1], sums[2]);
    std::ranges::fill(sums, 7);
    std::ranges::generate(v, Counter{4});
    show("generate", v);
    std::ranges::replace(w, 2, 9);
    std::ranges::replace_if(w, even, 0);
    show("replace", w);
    auto gone = std::ranges::remove(w, 9);
    printf("%d %d\n", int(gone.begin() - w.begin()), int(gone.size()));
    std::ranges::reverse(v);
    std::ranges::rotate(v, v.begin() + 1);
    show("rotate", v);
    std::ranges::swap_ranges(v, sums);
    show("swap", v);
    char buffer[8] = {};
    auto c = std::ranges::copy(lib::Wrap{"xyz"}, buffer);
    printf("%s %d\n", buffer, int(c.out - buffer));
}
void ordering() {
    std::vector<int> v = {5, 3, 9, 1, 7, 3};
    std::ranges::sort(v);
    show("sort", v);
    std::ranges::sort(v, std::ranges::greater());
    show("greater", v);
    std::ranges::sort(v, {}, [](int n) { return n % 5; });
    printf("%d %d\n", std::ranges::is_sorted(v), std::ranges::is_sorted(v, {}, [](int n) { return n % 5; }));
    std::vector<Item> items = {Item{2, 'a'}, Item{1, 'b'}, Item{2, 'c'}, Item{1, 'd'}};
    std::ranges::stable_sort(items, std::ranges::less(), ByKey());
    for (const Item &i : items) printf("%d%c ", i.key, i.tag);
    printf("\n");
    std::ranges::sort(v);
    printf("%d %d %d\n", int(std::ranges::lower_bound(v, 3) - v.begin()), int(std::ranges::upper_bound(v, 3) - v.begin()), int(std::ranges::equal_range(v, 3).size()));
    printf("%d %d %d\n", std::ranges::binary_search(v, 7), std::ranges::binary_search(v, 8), int(std::ranges::lower_bound(items, 2, {}, ByKey()) - items.begin()));
    auto cut = std::ranges::unique(v);
    printf("%d\n", int(cut.begin() - v.begin()));
    printf("%d %d\n", *std::ranges::min_element(v), *std::ranges::max_element(v));
    printf("%d %d %d\n", std::ranges::max(3, 8), std::ranges::min({4, 2, 6}), std::ranges::max(v));
    auto both = std::ranges::minmax(v);
    printf("%d %d %d\n", both.min, both.max, std::ranges::clamp(12, 1, 9));
    int a[] = {1, 3, 5}, b[] = {1, 2, 5, 8}, o[8] = {};
    auto e = std::ranges::merge(a, b, o);
    for (int *p = o; p != e.out; ++p) printf("%d ", *p);
    printf("\n");
    auto u = std::ranges::set_union(a, b, o);
    auto i = std::ranges::set_intersection(a, b, o + 7);
    printf("%d %d\n", int(u.out - o), int(i.out - o));
}
int cpp_test_entry() {
    access();
    searching();
    writing();
    ordering();
  return recorded();
}
'''),
    ('algorithms-and-subranges', 2037681804, r'''
#include <algorithm>
#include <ranges>
#include <vector>
''' + RECORDER + r'''

struct P { int a, b; };
struct A { int operator()(const P &p) const { return p.a; } };
struct Seven { int operator()() const { return 7; } };
struct Above { int limit; bool operator()(int n) const { return n > limit; } };
namespace r = std::ranges;

template<class I> void show(const char *name, I first, I last) {
    printf("%s:", name);
    for (; first != last; ++first) printf(" %d", int(*first));
    printf("\n");
}
template<class C> void show(const char *name, const C &c) { show(name, r::begin(c), r::end(c)); }

void sorting() {
    std::vector<int> v = {9, 2, 7, 4, 5, 6, 3, 8, 1, 0};
    auto end = r::partial_sort(v, v.begin() + 3);
    printf("%d %d %d %d\n", v[0], v[1], v[2], int(end - v.begin()));
    r::nth_element(v, v.begin() + 5, r::greater());
    printf("%d\n", v[5]);
    std::vector<int> best(4);
    auto copied = r::partial_sort_copy(v, best, r::greater());
    show("best", best);
    printf("%d %d\n", int(copied.in == v.end()), int(copied.out == best.end()));
    r::make_heap(v);
    printf("%d %d\n", r::is_heap(v), int(r::is_heap_until(v, r::less()) - v.begin()));
    r::pop_heap(v);
    int top = v.back();
    v.pop_back();
    v.push_back(20);
    r::push_heap(v);
    printf("%d %d\n", top, v[0]);
    r::sort_heap(v);
    show("heap", v);
    int halves[] = {1, 5, 9, 2, 3, 8};
    r::inplace_merge(halves, halves + 3);
    show("inplace", halves);
    printf("%d %d\n", int(r::is_sorted_until(halves) - halves), r::is_sorted(halves, r::greater()));
    P points[] = {{3, 1}, {1, 2}, {3, 3}, {0, 4}, {1, 5}};
    auto ends = r::minmax_element(points, {}, A());
    printf("%d %d\n", ends.min->b, ends.max->b);
    printf("%d %d %d\n", r::max(points, {}, A()).b, r::min(points, {}, A()).b, r::minmax(points, {}, A()).max.b);
}
void partitioning() {
    int v[] = {1, 8, 3, 9, 4, 7};
    auto high = r::stable_partition(v, Above{5});
    show("stable", v);
    printf("%d %d %d\n", int(high.begin() - v), int(high.size()), r::is_partitioned(v, Above{5}));
    printf("%d\n", int(r::partition_point(v, Above{5}) - v));
    int yes[6], no[6];
    auto split = r::partition_copy(v, yes, no, Above{3});
    show("yes", yes, split.out1);
    show("no", no, split.out2);
    auto low = r::partition(v, Above{3});
    printf("%d %d\n", int(low.size()), low.front() <= 3 && low.back() <= 3);
}
void copying() {
    int v[8] = {1, 1, 2, 3, 3, 3, 0, 0}, o[8] = {};
    auto e = r::unique_copy(v, v + 6, o);
    show("unique", o, e.out);
    r::copy_backward(v, v + 6, v + 8);
    show("backward", v);
    r::move(v, o);
    r::move_backward(o, o + 7, o + 8);
    show("moved", o);
    show("reversed", o, r::reverse_copy(v, o).out);
    show("rotated", o, r::rotate_copy(v, v + 3, o).out);
    show("replaced", o, r::replace_copy(v, o, 3, 6).out);
    show("replaced if", o, r::replace_copy_if(v, o, Above{1}, 5).out);
    show("removed", o, r::remove_copy(v, o, 1).out);
    show("removed if", o, r::remove_copy_if(v, o, Above{2}).out);
    show("n", o, r::copy_n(v + 2, 3, o).out);
    show("filled", o, r::fill_n(o, 2, 4));
    show("generated", o, r::generate_n(o, 3, Seven()));
    int sum = 0;
    auto each = r::for_each_n(v, 4, [&sum](int n) { sum += n; });
    printf("%d %d\n", sum, int(each.in - v));
    auto rest = r::remove_if(v, Above{2});
    show("kept", v, rest.begin());
}
void sets() {
    int a[] = {1, 2, 2, 4, 6}, b[] = {2, 3, 4, 4}, o[16];
    auto u = r::set_union(a, b, o);
    show("union", o, u.out);
    auto i = r::set_intersection(a, b, o);
    show("intersection", o, i.out);
    printf("%d %d\n", int(i.in1 == a + 5), int(i.in2 == b + 4));
    show("difference", o, r::set_difference(a, b, o).out);
    show("symmetric", o, r::set_symmetric_difference(a, b, o).out);
    show("merge", o, r::merge(a, b, o, r::less()).out);
    int c[] = {2, 4};
    printf("%d %d\n", r::includes(a, c), r::includes(c, a));
    int p[] = {1, 2, 3};
    int count = 1;
    while (r::next_permutation(p).found) ++count;
    printf("%d %d %d\n", count, p[0], p[2]);
    printf("%d\n", int(r::prev_permutation(p).found));
    show("previous", p);
    int q[] = {3, 1, 2}, w[] = {3, 1, 1};
    printf("%d %d\n", r::is_permutation(p, q), r::is_permutation(p, w));
}
void slices() {
    int v[] = {4, 5, 6, 7, 8};
    r::subrange<int *> all(v, v + 5);
    printf("%zu %d %d %d %d\n", all.size(), all.empty(), all.front(), all.back(), all[2]);
    auto tail = all.next(2);
    show("tail", tail);
    printf("%d %d\n", int(tail.prev().size()), int(bool(all)));
    r::sort(all, r::greater());
    show("sorted", v);
    printf("%d\n", int(*r::find(r::subrange<int *>(v + 1, v + 4), 5)));
    static_assert(r::enable_borrowed_range<r::subrange<int *>>);
    static_assert(sizeof(r::subrange<int *>) == 2 * sizeof(int *));
    printf("%d %d\n", r::equal(all, v), r::lexicographical_compare(tail, all));
}
int cpp_test_entry() {
    sorting();
    partitioning();
    copying();
    sets();
    slices();
  return recorded();
}
'''),
    ('projections-to-members', 875123, r'''
#include <algorithm>
struct P { int a, b; };
int cpp_test_entry() {
  P p[3] = {{2, 7}, {1, 8}, {3, 5}};
  std::ranges::sort(p, {}, &P::a);
  int r = p[0].b * 100 + p[1].b * 10 + p[2].b;
  std::ranges::sort(p, std::ranges::greater{}, &P::b);
  return r * 1000 + p[0].a * 100 + p[1].a * 10 + p[2].a;
}
'''),
    ('iterators-and-function-objects', 285330932, r'''
#include <iterator>
#include <string>
#include <vector>
#include <initializer_list>
#include <functional>
''' + RECORDER + r'''

// A container with the operations that the insert iterators use.
template<class T> struct Line {
    using value_type = T;
    using iterator = T *;
    T items[16];
    int used = 0;
    iterator begin() { return items; }
    iterator end() { return items + used; }
    iterator insert(iterator at, const T &v) {
        for (T *p = end(); p != at; --p) *p = p[-1];
        *at = v;
        ++used;
        return at;
    }
    iterator insert(iterator at, T &&v) { const T &c = v; return insert(at, c); }
    void push_front(const T &v) { insert(begin(), v); }
    void push_front(T &&v) { insert(begin(), v); }
};
template<class L> void show(L &line) {
    for (auto i = std::begin(line); i != std::end(line); ++i) printf("%d ", *i);
    printf("\n");
}
int total(std::initializer_list<int> list) {
    int sum = 0;
    for (auto i = std::rbegin(list); i != std::rend(list); ++i) sum = sum * 10 + *i;
    return sum + int(std::empty(list)) + *std::data(list);
}
int cpp_test_entry() {
    Line<int> line;
    int source[] = {1, 2, 3};
    auto front = std::front_inserter(line);
    for (int v : source) *front++ = v;
    show(line);
    auto inside = std::inserter(line, line.begin() + 1);
    for (int v : source) { *inside = v * 10; ++inside; }
    show(line);
    for (auto i = std::rbegin(source); i != std::rend(source); ++i) printf("%d ", *i);
    printf("%d\n", total({4, 5, 6}));
    const int fixed[] = {7, 8};
    printf("%d %d %zu\n", *std::crbegin(fixed), *std::cbegin(fixed), std::size(fixed));
#if __cplusplus >= 202002L
    std::vector<int> v = {1, 2, 3, 4};
    printf("%d %d\n", int(std::ssize(v)), int(std::ssize(source)));
    static_assert(std::is_same_v<decltype(std::ssize(v)), std::ptrdiff_t>);
    std::identity same;
    int n = 5;
    same(n) = 6;
    printf("%d %d\n", n, same(7));
    printf("%d %d %d\n", std::ranges::less()(1, 2), std::ranges::greater_equal()(1, 2), std::ranges::equal_to()(2, 2.0));
    static_assert(std::is_same_v<decltype(same(7)), int &&>);
#endif
  return recorded();
}
'''),
)
INVALID = (
    '#include <ranges>\n#include <vector>\nint main() { return *std::ranges::begin(std::vector<int>{1}); }',
    '#include <algorithm>\nint main() { return *std::ranges::find(5, 5); }',
    '#include <algorithm>\nint main() { int a[3] = {}; std::ranges::sort(a, 4); }',
    '#include <algorithm>\nint main() { const int a[3] = {}; std::ranges::sort(a); }',
    '#include <algorithm>\n#include <vector>\nint main() { return *std::ranges::max_element(std::vector<int>{1, 2}); }',
)
GAPS = (
    ('#include <ranges>\nint main() { int n = 0; for (int x : std::views::iota(1, 3)) n += x; return n; }', 'cpp.not-a-namespace'),
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))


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


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
