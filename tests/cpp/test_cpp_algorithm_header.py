"""C++17 <algorithm>: every algorithm of [algorithms] without an execution policy.

N4659 [algorithms], and [alg.shift] and lexicographical_compare_three_way from C++20.
The programs give each iterator category to the algorithms that accept it, move
objects that cannot be copied, throw from comparisons, and bound the number of
comparisons.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY + '.globl memcpy\nmemcpy:\n  ud2\n.globl memmove\nmemmove:\n  ud2\n.globl strlen\nstrlen:\n  ud2\n'
PROGRAMS = (
    ('values-in-many-sizes', 786177384, r'''
#include <algorithm>
''' + RECORDER + r'''
template <class It> static void show(const char *name, It f, It l) { printf("%s:", name); for (; f != l; ++f) printf(" %d", (int)*f); printf("\n"); }
struct R { unsigned long long s; R(unsigned long long v) : s(v) {} unsigned next() { s = s * 6364136223846793005ull + 1442695040888963407ull; return (unsigned)(s >> 33); } };
struct Greater { bool operator()(int a, int b) const { return a > b; } };
struct Node { int v; Node *next; };
struct FIt { typedef std::forward_iterator_tag iterator_category; typedef int value_type; typedef std::ptrdiff_t difference_type; typedef int *pointer; typedef int &reference;
  Node *p; FIt() : p(nullptr) {} FIt(Node *q) : p(q) {} int &operator*() const { return p->v; } FIt &operator++() { p = p->next; return *this; } FIt operator++(int) { FIt o = *this; p = p->next; return o; }
  bool operator==(const FIt &o) const { return p == o.p; } bool operator!=(const FIt &o) const { return p != o.p; } };
static Node nodes[64];
static FIt list(const int *a, int n) { for (int i = 0; i < n; ++i) { nodes[i].v = a[i]; nodes[i].next = i + 1 < n ? &nodes[i + 1] : nullptr; } return FIt(n ? nodes : nullptr); }
static bool even(int x) { return x % 2 == 0; }
int cpp_test_entry() {
  R r(42);
  for (int n : {0, 1, 2, 3, 5, 16, 17, 40, 200, 1000}) {
    int a[1000], b[1000];
    for (int i = 0; i < n; ++i) a[i] = b[i] = (int)(r.next() % (n / 2 + 3));
    std::sort(a, a + n); printf("sort %d %d\n", n, std::is_sorted(a, a + n)); show("s", a, a + (n < 40 ? n : 40));
    std::copy(b, b + n, a); std::sort(a, a + n, Greater()); show("g", a, a + (n < 40 ? n : 40));
    std::copy(b, b + n, a); std::stable_sort(a, a + n, [](int x, int y) { return x / 4 < y / 4; }); show("st", a, a + (n < 60 ? n : 60));
    std::copy(b, b + n, a); std::partial_sort(a, a + n / 3, a + n); show("ps", a, a + n / 3);
    std::copy(b, b + n, a); if (n) { std::nth_element(a, a + n / 2, a + n); printf("nth %d\n", a[n / 2]); }
    std::copy(b, b + n, a); std::make_heap(a, a + n); printf("heap %d\n", std::is_heap(a, a + n)); if (n) { std::pop_heap(a, a + n); printf("top %d\n", a[n - 1]); std::push_heap(a, a + n); } std::sort_heap(a, a + n); show("h", a, a + (n < 40 ? n : 40));
    std::copy(b, b + n, a); int *m = std::stable_partition(a, a + n, even); show("sp", a, a + (n < 60 ? n : 60)); printf("%d\n", (int)(m - a));
    std::copy(b, b + n, a); std::rotate(a, a + n / 3, a + n); show("rot", a, a + (n < 40 ? n : 40));
    auto mm = std::minmax_element(b, b + n); printf("mm %d %d %d %d\n", (int)(mm.first - b), (int)(mm.second - b), (int)(std::min_element(b, b + n) - b), (int)(std::max_element(b, b + n) - b));
  }
  int p[] = {1, 2, 2, 3}; do show("perm", p, p + 4); while (std::next_permutation(p, p + 4)); show("p", p, p + 4); std::prev_permutation(p, p + 4); show("q", p, p + 4);
  int x[] = {1, 1, 2, 4, 4, 4, 7, 9}, y[] = {1, 2, 2, 4, 8}, o[20];
  show("merge", o, std::merge(x, x + 8, y, y + 5, o)); show("union", o, std::set_union(x, x + 8, y, y + 5, o)); show("inter", o, std::set_intersection(x, x + 8, y, y + 5, o));
  show("diff", o, std::set_difference(x, x + 8, y, y + 5, o)); show("sym", o, std::set_symmetric_difference(x, x + 8, y, y + 5, o)); printf("%d %d\n", std::includes(x, x + 8, y, y + 1), std::includes(x, x + 8, y, y + 5));
  printf("%d %d %d\n", (int)(std::lower_bound(x, x + 8, 4) - x), (int)(std::upper_bound(x, x + 8, 4) - x), std::binary_search(x, x + 8, 5));
  auto er = std::equal_range(x, x + 8, 4); printf("%d %d\n", (int)(er.first - x), (int)(er.second - x));
  int z[] = {5, 1, 4, 1, 5, 9, 2, 6, 5, 3, 5, 8, 9, 7};
  FIt f = list(z, 14); std::rotate(f, std::next(f, 5), FIt()); show("frot", f, FIt());
  f = list(z, 14); FIt e = std::partition(f, FIt(), even); show("fpart", f, e);
  f = list(z, 14); e = std::remove(f, FIt(), 5); show("frem", f, e); e = std::unique(f, e); show("fu", f, e);
  f = list(z, 14); show("lb", f, std::is_sorted_until(f, FIt())); printf("%d\n", *std::max_element(f, FIt()));
  std::iter_swap(z, z + 1); show("z", z, z + 14); show("rc", o, std::reverse_copy(z, z + 14, o)); std::reverse(z, z + 14); show("r", z, z + 14);
  std::replace(z, z + 14, 5, 50); std::replace_if(z, z + 14, even, 0); show("rep", z, z + 14); std::fill_n(z, 3, 8); std::fill(z + 11, z + 14, 6); show("fill", z, z + 14);
  int k = 0; std::generate(z, z + 14, [&k] { ++k; return k * k; }); show("gen", z, z + 14); std::transform(z, z + 14, z, o, [](int a, int b) { return a + b; }); show("tr", o, o + 14);
  printf("%d %d %d %d\n", std::min({4, 2, 8}), std::max({4, 2, 8}), std::minmax({4, 2, 8}).second, std::clamp(11, 0, 10)); printf("%d %d\n", std::min(3, 4, Greater()), std::max(3, 4, Greater()));
  int w[] = {4, 4, 7}; printf("%d %d %d\n", (int)(std::search(x, x + 8, w, w + 3) - x), (int)(std::find_end(x, x + 8, w, w + 1) - x), (int)(std::search_n(x, x + 8, 3, 4) - x));
  printf("%d %d %d\n", std::is_permutation(p, p + 4, y, y + 4), std::equal(x, x + 2, y, y + 2), std::lexicographical_compare(x, x + 8, y, y + 5));
  printf("%d %d\n", (int)std::count(x, x + 8, 4), (int)std::count_if(x, x + 8, even)); printf("%d\n", (int)(std::adjacent_find(x + 2, x + 8) - x));
  show("sl", x, std::shift_left(x, x + 8, 3)); show("sr", x, x + 8); int *sr = std::shift_right(x, x + 8, 2); show("sr", sr, x + 8);
  show("inpl", (std::inplace_merge(y, y + 3, y + 5), y), y + 5); printf("%d\n", std::for_each_n(x, 3, [](int) {}) == x + 3);
  return recorded();
}
'''),
    ('move-only-objects-and-comparison-counts', 98757622, r'''
#include <algorithm>
#include <new>
#include <string>
''' + RECORDER + r'''
static int live;
struct Item { int key; int *extra; Item(int k = 0) : key(k), extra(new int(k * 3)) { ++live; } Item(Item &&o) noexcept : key(o.key), extra(o.extra) { o.extra = nullptr; o.key = -1; ++live; }
  Item &operator=(Item &&o) noexcept { delete extra; key = o.key; extra = o.extra; o.extra = nullptr; o.key = -1; return *this; } Item(const Item &) = delete; Item &operator=(const Item &) = delete; ~Item() { delete extra; --live; } };
static bool operator<(const Item &a, const Item &b) { return a.key < b.key; }
static void show(const char *n, Item *a, int c) { printf("%s:", n); for (int i = 0; i < c; ++i) printf(" %d/%d", a[i].key, a[i].extra ? *a[i].extra : -7); printf("\n"); }
struct Row { Item *a; Row() : a(static_cast<Item *>(::operator new(50 * sizeof(Item)))) { for (int i = 0; i < 50; ++i) ::new (static_cast<void *>(a + i)) Item(0); } ~Row() { for (int i = 0; i < 50; ++i) a[i].~Item(); ::operator delete(a); } };
struct R { unsigned long long s; unsigned next() { s = s * 6364136223846793005ull + 1442695040888963407ull; return (unsigned)(s >> 33); } };
static long compares;
struct Count { bool operator()(int a, int b) const { ++compares; return a < b; } };
struct Boom { int *left; bool operator()(const Item &a, const Item &b) const { if (--*left == 0) throw 5; return a.key < b.key; } };
struct Gen { typedef unsigned result_type; unsigned s; static constexpr unsigned min() { return 1; } static constexpr unsigned max() { return 6; } unsigned operator()() { s = s * 1103515245 + 12345; return 1 + (s >> 16) % 6; } };
int cpp_test_entry() {
  R r = {7};
  { Row row; Item *a = row.a; for (int i = 0; i < 50; ++i) a[i] = Item(r.next() % 30); 
    std::sort(a, a + 50); show("sort", a, 50);
    for (int i = 0; i < 50; ++i) a[i] = Item(r.next() % 90);
    std::stable_sort(a, a + 50, [](const Item &x, const Item &y) { return x.key / 10 < y.key / 10; }); show("stable", a, 50);
    std::stable_partition(a, a + 50, [](const Item &x) { return x.key % 3 == 0; }); show("part", a, 50);
    std::rotate(a, a + 13, a + 50); show("rot", a, 50); std::partial_sort(a, a + 10, a + 50); show("psort", a, 10); std::nth_element(a, a + 25, a + 50); printf("%d\n", a[25].key);
    std::make_heap(a, a + 50); std::pop_heap(a, a + 50); printf("%d %d\n", a[49].key, a[0].key); std::sort_heap(a, a + 49); show("heap", a, 50);
    std::inplace_merge(a, a + 49, a + 50); show("inp", a, 50); Item *e = std::unique(a, a + 50, [](const Item &x, const Item &y) { return x.key == y.key; }); printf("%d\n", (int)(e - a)); show("u", a, (int)(e - a));
    e = std::remove_if(a, e, [](const Item &x) { return x.key > 40; }); show("rm", a, (int)(e - a));
    int left = 60; try { std::stable_sort(a, a + 50, Boom{&left}); printf("no\n"); } catch (int v) { printf("caught %d\n", v); }
    left = 30; try { std::sort(a, a + 50, Boom{&left}); printf("no\n"); } catch (int v) { printf("caught %d\n", v); }
    printf("live %d\n", live); }
  printf("live %d\n", live);
  std::string t = "hello world"; std::sort(t.begin(), t.end()); printf("%s\n", t.c_str()); std::reverse(t.begin(), t.end()); printf("%s\n", t.c_str());
  static int v[100000];
  for (int n : {1000, 100000}) for (int k = 0; k < 6; ++k) {
    for (int i = 0; i < n; ++i) v[i] = k == 0 ? (int)r.next() : k == 1 ? i : k == 2 ? n - i : k == 3 ? 5 : k == 4 ? (i < n / 2 ? i : n - i) : (i % 2 ? i : -i);
    int lg = 0; for (int m = n; m > 1; m /= 2) ++lg;
    static int w[100000]; std::copy(v, v + n, w);
    compares = 0; std::sort(w, w + n, Count()); bool ok = compares < 6L * n * lg && std::is_sorted(w, w + n);
    std::copy(v, v + n, w); compares = 0; std::stable_sort(w, w + n, Count()); ok = ok && compares <= 4L * n * lg && std::is_sorted(w, w + n);
    std::copy(v, v + n, w); compares = 0; std::nth_element(w, w + n / 3, w + n, Count()); ok = ok && compares < 40L * n; int nth = w[n / 3]; std::sort(w, w + n); ok = ok && w[n / 3] == nth;
    compares = 0; std::make_heap(v, v + n, Count()); ok = ok && compares <= 3L * n; compares = 0; std::minmax_element(v, v + n, Count()); ok = ok && compares <= 3L * n / 2;
    printf("%d %d ok %d\n", n, k, ok); }
  int p[20]; for (int i = 0; i < 20; ++i) p[i] = i; Gen g{9}; std::shuffle(p, p + 20, g); printf("moved %d\n", !std::is_sorted(p, p + 20)); std::sort(p, p + 20); for (int i = 0; i < 20; ++i) if (p[i] != i) printf("bad\n");
  int o[8]; int *oe = std::sample(p, p + 20, o, 8, g); printf("%d %d\n", (int)(oe - o), std::is_sorted(o, o + 8)); printf("%d\n", std::adjacent_find(o, o + 8) == o + 8); oe = std::sample(p, p + 5, o, 8, g); printf("%d\n", (int)(oe - o));
  int hist[6] = {}; for (int k = 0; k < 6000; ++k) { int q[3] = {0, 1, 2}; std::shuffle(q, q + 3, g); ++hist[q[0] * 2 + (q[1] > q[2])]; } bool even = true; for (int h : hist) even = even && h > 850 && h < 1150; printf("even %d\n", even);
  return recorded();
}
'''),
    ('iterator-categories-and-results', 1711208801, r'''
#include <algorithm>
#include <string>
#include <type_traits>
#include <utility>
#include <compare>
''' + RECORDER + r'''
static_assert(std::is_same_v<decltype(std::min(1, 2)), const int &> && std::is_same_v<decltype(std::min({1, 2})), int>);
static_assert(std::is_same_v<decltype(std::minmax(1, 2)), std::pair<const int &, const int &>>);
static_assert(std::is_same_v<decltype(std::count((int *)0, (int *)0, 1)), std::ptrdiff_t>);
template <class It> static void show(const char *name, It f, It l) { printf("%s:", name); for (; f != l; ++f) printf(" %d", (int)*f); printf("\n"); }
// Input and output iterators that count what is done with them.
struct Source { typedef std::input_iterator_tag iterator_category; typedef int value_type; typedef std::ptrdiff_t difference_type; typedef const int *pointer; typedef const int &reference;
  const int *p; int operator*() const { return *p; } Source &operator++() { ++p; return *this; } Source operator++(int) { Source o = *this; ++p; return o; } bool operator==(const Source &o) const { return p == o.p; } bool operator!=(const Source &o) const { return p != o.p; } };
struct Sink { typedef std::output_iterator_tag iterator_category; typedef void value_type; typedef void difference_type; typedef void pointer; typedef void reference;
  int *total; Sink &operator*() { return *this; } Sink &operator++() { return *this; } Sink &operator++(int) { return *this; } Sink &operator=(int v) { *total = *total * 3 + v; return *this; } };
struct Money { int cents; friend bool operator<(const Money &a, const Money &b) { return a.cents < b.cents; } friend bool operator==(const Money &a, const Money &b) { return a.cents == b.cents; } };
int cpp_test_entry() {
  const int a[] = {4, 8, 15, 16, 23, 42}; int t = 0; Source f{a}, l{a + 6}; Sink out{&t}; int o[12];
  std::copy(f, l, out); printf("%d\n", t); std::copy_if(f, l, out, [](int v) { return v & 1; }); printf("%d\n", t); std::merge(f, l, f, l, out); printf("%d\n", t); std::remove_copy(f, l, out, 15); printf("%d\n", t);
  std::unique_copy(f, l, out); std::set_union(f, l, a, a + 3, out); std::replace_copy(f, l, out, 4, 5); std::replace_copy_if(f, l, out, [](int v) { return v > 20; }, 0); printf("%d\n", t);
  std::partition_copy(f, l, out, o, [](int v) { return v % 2 == 0; }); printf("%d %d %d\n", t, o[0], o[1]); show("psc", o, std::partial_sort_copy(f, l, o, o + 4, [](int x, int y) { return x > y; }));
  printf("%d %d %d\n", *std::find(f, l, 15), *std::find_if_not(f, l, [](int v) { return v < 16; }), *std::find_first_of(f, l, a + 3, a + 6)); auto mis = std::mismatch(a, a + 6, a, a + 5); printf("%d %d\n", (int)(mis.first - a), (int)(mis.second - a));
  printf("%d%d%d\n", std::all_of(f, l, [](int v) { return v > 3; }), std::any_of(f, l, [](int v) { return v > 42; }), std::none_of(f, l, [](int v) { return v > 42; })); printf("%d%d\n", std::equal(f, l, a, a + 6), std::equal(f, l, a, a + 5));
  int sum = 0; auto fn = std::for_each(a, a + 6, [&sum](int v) { sum += v; }); fn(100); printf("%d\n", sum); printf("%d\n", (int)(std::is_heap_until(a, a + 6) - a)); printf("%d\n", (int)(std::partition_point(a, a + 6, [](int v) { return v < 16; }) - a));
  const int lo = 1, hi = 9, mid = 5; printf("%d%d%d\n", &std::clamp(mid, lo, hi) == &mid, &std::clamp(hi, lo, mid) == &mid, &std::clamp(lo, mid, hi) == &mid); const int same = 1; printf("%d%d\n", &std::min(lo, same) == &lo, &std::max(lo, same) == &lo);
  Money m[] = {{5}, {3}, {9}, {3}}; std::sort(m, m + 4); printf("%d %d %d\n", m[0].cents, m[3].cents, (int)std::count(m, m + 4, Money{3})); printf("%d\n", std::max({Money{2}, Money{7}, Money{4}}).cents);
  std::string s = "the quick brown fox", w = "brown"; auto at = std::search(s.begin(), s.end(), w.begin(), w.end()); printf("%d %s\n", (int)(at - s.begin()), &*at); std::transform(s.begin(), s.end(), s.begin(), [](char c) { return c >= 'a' && c <= 'z' ? char(c - 32) : c; }); printf("%s\n", s.c_str());
  int x[] = {1, 2, 3}, y[] = {7, 8, 9}; std::swap_ranges(x, x + 3, y); show("x", x, x + 3); show("y", y, y + 3); std::copy_backward(a, a + 5, o + 8); show("cb", o + 3, o + 8); std::rotate_copy(a, a + 2, a + 6, o); show("rc", o, o + 6);
  std::generate_n(o, 5, [&t] { return ++t % 10; }); printf("%d%d\n", o[1] == (o[0] + 1) % 10, o[4] == (o[0] + 4) % 10); int e[1]; std::sort(e, e); std::rotate(e, e, e); std::reverse(e, e); printf("%d%d\n", std::is_sorted(e, e), std::next_permutation(e, e));
#if __cplusplus >= 202002L
  printf("%d%d\n", std::lexicographical_compare_three_way(x, x + 3, y, y + 3) > 0, std::lexicographical_compare_three_way(x, x + 2, x, x + 3) < 0);
#endif
  return recorded();
}
'''),
)
INVALID = (
    '#include <algorithm>\nstruct S {};\nvoid f(S *a, S *b) { std::sort(a, b); }',
    '#include <algorithm>\nint f(const int *a, const int *b) { std::reverse(a, b); return 0; }',
    '#include <algorithm>\nint f(int a, long b) { return std::max(a, b); }',
    '#include <algorithm>\nstruct M { M(M &&); M &operator=(M &&); };\nvoid f(M *a, M *b, M *c) { std::copy(a, b, c); }',
)
# The algorithms that C++20 makes constexpr run in constant expressions.
CONSTANT = (
    '#include <algorithm>\nstatic_assert(std::max(3, 7) == 7);',
    '''#include <algorithm>
constexpr int sorted() { int a[5] = {5, 3, 1, 4, 2}; std::sort(a, a + 5); return a[0] * 10 + a[4]; }
static_assert(sorted() == 15);''',
    '''#include <algorithm>
constexpr int digits[4] = {1, 2, 3, 4};
static_assert(std::is_sorted(digits, digits + 4) && std::find(digits, digits + 4, 3) - digits == 2);
static_assert(*std::lower_bound(digits, digits + 4, 4) == 4 && std::count(digits, digits + 4, 2) == 1);''',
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


@pytest.mark.parametrize('source', CONSTANT)
def test_algorithms_run_in_constant_expressions(source):
    CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', CONSTANT)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_has_the_same_constants(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert not rejected, message
