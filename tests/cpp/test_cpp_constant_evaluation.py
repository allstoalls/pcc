"""Constant expressions that run statements and construct objects, N4659 [expr.const], [basic.start.static].

A constexpr function can loop, assign and call by reference, and a constexpr
constructor can have a body. What it computes is a constant wherever the
language requires one, and the initializer of a static object. The expected
values come from the reference compiler.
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
    ('constexpr-calls', 1165149763, r'''
''' + RECORDER + r'''
constexpr int sum(int n) {
  int total = 0;
  for (int i = 1; i <= n; i++) {
    if (i % 3 == 0) continue;
    if (i > 100) break;
    total += i;
  }
  return total;
}
constexpr unsigned long gcd(unsigned long a, unsigned long b) {
  while (b != 0) {
    unsigned long rest = a % b;
    a = b;
    b = rest;
  }
  return a;
}
constexpr int digits(int value) {
  int count = 0;
  do {
    value /= 10;
    ++count;
  } while (value);
  return count;
}
constexpr int days(int month) {
  int result = 0;
  switch (month) {
  case 2: result = 28; break;
  case 4: case 6: case 9: case 11: result = 30; break;
  default: result = 31;
  }
  return result;
}
constexpr bool sorted() {
  int values[] = {5, 3, 9, 1, 7};
  for (int i = 0; i < 5; i++)
    for (int j = i + 1; j < 5; j++)
      if (values[j] < values[i]) {
        int kept = values[i];
        values[i] = values[j];
        values[j] = kept;
      }
  for (int i = 1; i < 5; i++)
    if (values[i - 1] > values[i]) return false;
  return values[0] == 1 && values[4] == 9;
}
constexpr int length(const char *text) {
  const char *end = text;
  while (*end) ++end;
  return end - text;
}
constexpr void twice(int &value) { value *= 2; }
constexpr int changed(int value) {
  twice(value);
  int *pointer = &value;
  *pointer += 1;
  return value;
}
constexpr double root(double x) {
  double guess = x;
  for (int i = 0; i < 30; i++) guess = (guess + x / guess) / 2;
  return guess;
}
constexpr long fibonacci(int n) { return n < 2 ? n : fibonacci(n - 1) + fibonacci(n - 2); }
constexpr int nested(int n) { return n == 0 ? 0 : nested(n - 1) + 1; }
static_assert(sum(10) == 37 && sum(1000) == 3367, "");
static_assert(gcd(84, 36) == 12 && digits(12345) == 5 && digits(0) == 1, "");
static_assert(days(2) + days(4) + days(12) == 89 && sorted(), "");
static_assert(length("constant") == 8 && changed(4) == 9, "");
static_assert(root(2.0) > 1.41421356 && root(2.0) < 1.41421357, "");
static_assert(fibonacci(15) == 610 && nested(400) == 400, "");
int bound[sum(4)];
template <int N> struct Sized { char bytes[N]; };
template <int N, int M = sum(N)> struct Default { char bytes[M]; };
enum Named { first = sum(4), second = gcd(12, 18), third };
template <int N> int chosen() {
  if constexpr (sum(N) > 5) return 1;
  else return 2;
}
void quiet() noexcept(sum(1) == 1);
void loud() noexcept(sum(1) == 2);
struct alignas(gcd(48, 16)) Aligned { char byte; };
int cpp_test_entry() {
  printf("%d %d %d\n", (int)(sizeof(bound) / sizeof(int)), (int)sizeof(Sized<days(2)>), (int)sizeof(Default<5>));
  printf("%d %d %d %d %d\n", first, second, third, chosen<4>(), chosen<2>());
  printf("%d %d %d\n", noexcept(quiet()), noexcept(loud()), (int)alignof(Aligned));
  switch (third) {
  case sum(5): printf("sum\n"); break;
  case gcd(12, 18) + 1: printf("gcd\n"); break;
  }
  int local[digits(1234)];
  printf("%d\n", (int)(sizeof(local) / sizeof(int)));
  return recorded();
}
'''),
    ('constant-class-objects', 518144166, r'''
''' + RECORDER + r'''
struct Totals {
  int count, sum;
  constexpr Totals(int n) : count(n), sum(0) { while (n--) sum += n; }
  constexpr int mean() const { return sum / count; }
  constexpr Totals &add(int value) { count++; sum += value; return *this; }
};
constexpr Totals four(4);
static_assert(four.sum == 6 && four.mean() == 1, "");
static_assert(Totals(3).add(9).sum == 12, "");
struct Plain { int first, second; };
constexpr Plain filled(int n) {
  Plain result{n, 0};
  while (n--) result.second += 2;
  return result;
}
constexpr Plain plain = filled(3);
static_assert(plain.second == 6 && filled(4).second == 8, "");
struct Name { const char *text; constexpr Name(const char *from) : text(from + 1) {} };
struct Mark { char mark; long wide; constexpr Mark() : mark('x'), wide(2) {} };
int storage[3];
struct Derived : Name, Mark {
  int values[2];
  int *slot;
  constexpr Derived(int x, int *to) : Name("hey"), values{x, x * 2}, slot(to) {}
};
constexpr Derived derived(4, storage + 2);
static_assert(derived.text[0] == 'e' && derived.mark == 'x' && derived.values[1] == 8, "");
static_assert(derived.slot == &storage[2], "");
struct Either {
  union { int whole; double real; const char *text; };
  int kind;
  constexpr Either(int x) : whole(x), kind(0) {}
  constexpr Either(double x) : real(x), kind(1) {}
  constexpr Either(const char *x) : text(x), kind(2) {}
};
constexpr Either whole(1), real(2.5), text("xyz");
static_assert(whole.whole == 1 && real.real == 2.5 && text.text[1] == 'y', "");
constexpr int doubled(int x) { return x * 2; }
struct Applied { int (*function)(int); int value; constexpr Applied(int (*f)(int), int x) : function(f), value(f(x)) {} };
constexpr Applied applied(doubled, 4);
static_assert(applied.value == 8 && applied.function(3) == 6, "");
struct Self { const Self *self; int value; constexpr Self(int x) : self(this), value(x) {} };
constexpr Self self(3);
static_assert(self.self == &self && self.self->value == 3, "");
template <int N> struct Table { int values[N]; constexpr Table() : values() { for (int i = 0; i < N; i++) values[i] = i * i; } };
template <int N> constexpr Table<N> table = Table<N>();
template <int N> struct Holder { static constexpr Table<N> held{}; };
static_assert(table<4>.values[3] == 9 && Holder<5>::held.values[4] == 16, "");
int cpp_test_entry() {
  constexpr Totals local(5);
  static constexpr Totals kept(6);
  static_assert(local.sum == 10 && kept.sum == 15, "");
  int sized[local.sum];
  storage[2] = 6;
  printf("%d %d %d\n", four.count, plain.first, (int)sizeof(sized));
  printf("%s %c %ld %d %d\n", derived.text, derived.mark, derived.wide, derived.values[1], *derived.slot);
  printf("%d %d %s\n", whole.whole, (int)(real.real * 2), text.text);
  printf("%d %d %d\n", applied.function(applied.value), self.self->value, self.self == &self);
  printf("%d %d %d\n", table<4>.values[2], Holder<5>::held.values[3], kept.sum);
  return recorded();
}
'''),
    ('constant-initialization-before-code', 2038004007, r'''
''' + RECORDER + r'''
int order = 0;
int next() { return ++order; }
struct Counter {
  int value, sum;
  constexpr Counter(int n) : value(n), sum(0) { while (n--) sum += n; }
  Counter(const Counter &other) : value(other.value + 100), sum(other.sum) {}
  ~Counter() { printf("end %d\n", value); }
};
struct Early { int seen; Early(); };
extern Counter later;
Early early;
Counter later(4);
Early::Early() : seen(later.sum) {}
const Counter fixed(3);
Counter dynamic(next());
struct Zero { int left; int right; constexpr Zero(int x) : left(x), right(0) {} Zero(const Zero &); };
Zero moved(next() + 5), still(7);
int cells[3] = {4, 5, 6};
int *inner = cells + 1;
int place = 2;
int *outer = &cells[place];
int cpp_test_entry() {
  printf("%d %d %d\n", *inner, *outer, (int)(outer - inner));
  printf("%d %d %d\n", early.seen, later.value, fixed.sum);
  later.value++;
  printf("%d %d %d %d\n", later.value, dynamic.value, moved.left, still.left);
  Counter copy = fixed;
  printf("%d\n", copy.value);
  return recorded();
}
'''),
    ('temporary-objects', 2141614459, r'''
#include <algorithm>
#include <array>
#include <initializer_list>
#include <string_view>
''' + RECORDER + r'''
template <class T> constexpr const T &larger(const T &a, const T &b) { return a < b ? b : a; }
static_assert(larger(1, 2) == 2 && larger(sizeof(int), sizeof(char)) == sizeof(int), "");
static_assert(std::max(3, 2) == 3 && std::min({4, 3, 5}) == 3, "");
constexpr int total(std::initializer_list<int> list) {
  int sum = 0;
  for (int value : list) sum += value;
  return sum;
}
static_assert(total({1, 2, 3}) == 6 && total({}) == 0, "");
constexpr std::array<int, 4> squares() {
  std::array<int, 4> result{};
  for (int i = 0; i < 4; i++) result[i] = i * i;
  return result;
}
constexpr auto table = squares();
static_assert(table[3] == 9 && table.back() == 9 && squares()[2] == 4 && table.size() == 4, "");
constexpr std::string_view greeting = "hello world";
static_assert(greeting.size() == 11 && greeting.find('w') == 6 && greeting.substr(0, 5) == "hello", "");
constexpr int power_of(int x, int n) { int r = 1; while (n--) r *= x; return r; }
constexpr int cube = power_of(larger(2, 3), 3);
int slots[4] = {1, 2, 3, 4};
constexpr const int *slot(int i) { const int *p = slots; while (i--) p++; return p; }
constexpr const int *second = slot(2);
static_assert(second == &slots[2] && slot(3) - slot(1) == 2 && slot(1) < slot(3), "");
constexpr const char *skip(const char *text) { while (*text != ' ') text++; return text + 1; }
constexpr const char *word = skip("one two");
int largest[larger(3, 4)];
int cpp_test_entry() {
  constexpr int power = [](int n) { int r = 1; while (n--) r *= 2; return r; }(5);
  auto add = [](int a, int b) { return a + b; };
  static_assert(add(2, 3) == 5, "");
  constexpr auto square = [](int a) { return a * a; };
  static_assert(square(3) == 9, "");
  int sum = 0;
  for (int value : table) sum += value;
  printf("%d %d %d %d\n", cube, power, sum, (int)(sizeof(largest) / sizeof(int)));
  printf("%d %s\n", square(power), word);
  printf("%d %d\n", *second, (int)(second - slots));
  printf("%.*s\n", (int)greeting.size(), greeting.data());
  return recorded();
}
'''),
    ('former-boundaries', 2052444638, r'''
#include <atomic>
''' + RECORDER + r'''
int made = 3;
int next() { return ++made; }
std::atomic<int> counter(next());
std::atomic<int> constant(7);
int plain;
int *writable = const_cast<int *>(&plain);
int twice(int x) { return x * 2; }
static int (*function)(int) = (0, twice);
struct Changed { constexpr Changed(int n) : value(n + 1) { if (n) ++value; } int value; };
constexpr Changed changed(1), unchanged(0);
static_assert(changed.value == 3 && unchanged.value == 1, "");
struct Base { int n; constexpr Base(int k) : n(k) {} };
struct Inheriting : Base { using Base::Base; };
constexpr Inheriting inherited(5);
static_assert(inherited.n == 5, "");
template <class T> constexpr int sum(T a, const int &c) { return a + c; }
namespace { thread_local int each = 4; }
int *mine = &each;
struct Record { int *p; int n; };
Record record = {&each, 2};
int cpp_test_entry() {
  int sized[sum(3, 4)];
  static thread_local int inner = 8;
  static int *address = &inner;
  *writable = 5;
  printf("%d %d %d %d %d\n", counter.load(), constant.load(), made, plain, function(21));
  printf("%d %d %d\n", int(sizeof sized / sizeof *sized), changed.value, inherited.n);
  each = 6;
  printf("%d %d %d %d\n", *mine, *record.p + record.n, *address, address == &inner);
  return recorded();
}
'''),
)
INVALID = (
    'constexpr int f(int n) { int r = 0; while (n--) r += n; return r; } static_assert(f(3) == 4, "");',
    'constexpr int f(int i) { int a[2] = {1, 2}; return a[i]; } static_assert(f(2) == 0, "");',
    'constexpr int f(int i) { while (i > 0) i *= 2; return i; } static_assert(f(1) == 0, "");',
    'constexpr const int *f() { int a = 1; return &a; } static_assert(*f() == 1, "");',
    'int g; constexpr int f(int i) { if (i) return g; return 0; } static_assert(f(1) == 0, "");',
    'int g; constexpr int f(int i) { if (i) g = i; return 0; } static_assert(f(1) == 0, "");',
    'int h(); constexpr int f(int i) { i++; return i > 1 ? h() : 0; } static_assert(f(1) == 0, "");',
    'constexpr int f(int i) { i++; if (i > 1) throw 1; return 0; } static_assert(f(1) == 0, "");',
    'constexpr int f(const int *p) { p++; return *p; } static_assert(f(nullptr) == 0, "");',
    'union U { int i; float f; }; constexpr float f(int i) { U u{i}; i++; return u.f; } static_assert(f(1) == 0, "");',
    'struct C { static constexpr int f(int n) { n++; return n; } static_assert(f(1) == 2, ""); };',
    'int g; struct K { int v; constexpr K(int k) : v(k) { if (k) v += g; } }; constexpr K k(4);',
    'int h(); struct K { int v; }; constexpr K k = {h()};',
    'int g; constexpr int f(int n) { n++; return n; } int a[f(g)];',
)
GAPS = (
    ('constexpr int f(int n) { while (true) n ^= 1; return n; } constexpr int a = 1; static_assert(f(a) == a, "");', 'cpp.unsupported.static-assert'),
    ('struct K { int v; K(int k) : v(k) {} }; inline const K k(3); int f() { return k.v; }', 'cpp.unsupported.inline-variables'),
    ('struct S { int a, b; }; S s; static_assert(&s.a < &s.b, "");', 'cpp.unsupported.static-assert'),
    ('struct K { int v; constexpr K(int k) : v(k) { v++; } }; constexpr K k[] = {K(1), K(3)};', 'cpp.unsupported.class-array-lifetime'),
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


@pytest.mark.parametrize('source,code', zip(INVALID, (
    'cpp.static-assertion-failed',
    'cpp.nonconstant-static-assert',
    'cpp.nonconstant-static-assert',
    'cpp.nonconstant-static-assert',
    'cpp.nonconstant-static-assert',
    'cpp.nonconstant-static-assert',
    'cpp.nonconstant-static-assert',
    'cpp.nonconstant-static-assert',
    'cpp.nonconstant-static-assert',
    'cpp.nonconstant-static-assert',
    'cpp.nonconstant-static-assert',
    'cpp.invalid-constexpr-object',
    'cpp.invalid-constexpr-object',
    'cpp.nonconstant-array-bound',
)))
def test_invalid_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
