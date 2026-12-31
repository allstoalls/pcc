"""std::unordered_set and std::unordered_map from the owned headers.

N4659 [unord.set], [unord.map], [unord.req]. Both share one table
(`__pcc_hash_table.h`). The programs do not depend on the order of iteration,
which differs between libraries. The reference compiles them against its own
headers. `contains` and the lookup by keys of other types need C++20.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY as LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = [
    ('set-of-integers', 657997, '''
#include <unordered_set>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
int cpp_test_entry() {
  std::unordered_set<int> s;
  int added = 0, sum = 0;
  for (int i = 0; i < 1000; i++) if (s.insert(i * 7 % 501).second) added++;
  for (int x : s) sum += x;
  note(added); note((int)s.size()); note(sum); note((int)s.count(3)); note((int)s.count(777));
  std::unordered_set<int>::iterator it = s.find(5);
  note(*it);
  s.erase(it);
  note((int)s.erase(6)); note((int)s.erase(6)); note((int)s.size());
  std::unordered_set<int> c(s), d;
  d = c;
  c.clear();
  note((int)c.size()); note(c.begin() == c.end()); note((int)d.size()); note(d == s); note(d != c);
  c.insert(d.begin(), d.end());
  c.insert({1000, 1001, 1000});
  note((int)c.size()); note((int)d.size()); note(s.insert(7).second); note(*s.insert(7).first);
  s.reserve(5000);
  note(s.bucket_count() >= 5000); note((int)s.size()); note((int)s.count(400));
  for (std::unordered_set<int>::const_iterator at = s.cbegin(); at != s.cend();) if (*at % 2) at = s.erase(at); else at++;
  note((int)s.size());
  return trace;
}
'''),
    ('set-of-pointers-with-closures', 632911, '''
#include <algorithm>
#include <unordered_set>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
typedef unsigned char Bool;
static size_t hash_value(const int *p, Bool seven) { return seven ? *p % 7 : *p; }
static Bool same_value(const int *a, const int *b, Bool seven) { return seven ? *a % 7 == *b % 7 : *a == *b; }
template <class T, size_t H(const T *, Bool), Bool E(const T *, const T *, Bool)>
static int distinct(T *p, long n, Bool flag) {
  auto hash = [flag](const T *v) -> size_t { return H(v, flag); };
  auto equal = [flag](const T *l, const T *r) -> bool { return E(l, r, flag); };
  std::unordered_set<T *, decltype(hash), decltype(equal)> set(std::min(n, (long)1024), hash, equal);
  for (long i = 0; i < n; i++, p++) set.insert(p);
  int total = (int)set.size() * 1000;
  auto it = set.begin();
  for (; it != set.end(); it++) total += **it;
  return total;
}
int cpp_test_entry() {
  int a[50];
  for (int i = 0; i < 50; i++) a[i] = i % 20;
  note(distinct<int, hash_value, same_value>(a, 50, 0));
  note(distinct<int, hash_value, same_value>(a, 50, 1));
  return trace;
}
'''),
    ('map-of-integers', 671139, '''
#include <stdexcept>
#include <unordered_map>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
int cpp_test_entry() {
  std::unordered_map<int, int> m = {{1, 10}, {2, 20}, {1, 99}};
  m[3] = 30;
  m[2]++;
  int sum = 0;
  for (auto &p : m) sum += p.first * p.second;
  const std::unordered_map<int, int> &c = m;
  note((int)m.size()); note(sum); note(m[1]); note(m[7]); note((int)m.size());
  note(m.find(4) == m.end()); note(c.find(4) == c.end()); note(c.find(3)->second); note(c.at(2));
  try { c.at(55); } catch (const std::out_of_range &) { note(5); }
  m.at(2) = 6;
  std::unordered_map<int, int>::const_iterator at = m.find(2);
  note(at->second); note(at == m.find(2)); note(m.insert({2, 0}).second); note(m.insert({9, 8}).first->second);
  note((int)m.erase(1)); note((int)m.count(1)); note((int)m.size());
  std::unordered_map<int, int> copy(m);
  note(copy == m);
  copy[9]++;
  note(copy != m);
  return trace;
}
'''),
    ('map-of-functions-as-a-namespace-object', 518253, '''
#include <functional>
#include <unordered_map>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct Object { int k; };
struct Array;
typedef std::function<Object *(Array *, unsigned char)> Function;
enum Type { byte_type, short_type, int_type = 2, long_type = 2, double_type = 5 };
template <class T> static Object *unique(Array *, unsigned char extra) {
  static Object result;
  result.k = (int)sizeof(T) + extra;
  return &result;
}
std::unordered_map<int, Function> functions = {
  {byte_type, unique<char>}, {short_type, unique<short>}, {int_type, unique<int>}, {long_type, unique<double>},
  {double_type, unique<double>},
};
int cpp_test_entry() {
  for (int i = 0; i < 6; i++) {
    if (functions.find(i) == functions.end()) { note(90); continue; }
    note(functions[i](nullptr, 1)->k);
  }
  auto last = functions[double_type];
  note(last(nullptr, 0)->k); note((int)functions.size());
  return trace;
}
'''),
    ('elements-are-destroyed-once', 873010, '''
#include <unordered_map>
#include <utility>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct V {
  static int live;
  int k;
  V() : k(0) { live++; }
  V(int x) : k(x) { live++; }
  V(const V &other) : k(other.k) { live++; }
  ~V() { live--; }
  V &operator=(const V &other) { k = other.k; return *this; }
};
int V::live;
int cpp_test_entry() {
  {
    std::unordered_map<long, V> m;
    for (long i = 0; i < 300; i++) m[i * i] = V((int)i);
    std::unordered_map<long, V> c(m);
    note(V::live);
    m.clear();
    note(V::live); note((int)c.size()); note(c[81].k);
    c = m;
    note(V::live);
    m[4] = V(4);
    std::swap(m, c);
    note((int)m.size()); note((int)c.size());
    std::unordered_map<long, V> d(std::move(c));
    note(d[4].k); note(V::live);
  }
  note(V::live);
  return trace;
}
'''),
    ('values-with-a-hash-of-two-parts', 232691, '''
#include <algorithm>
#include <functional>
#include <stdexcept>
#include <unordered_map>
#include <unordered_set>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct Pair { double re, im; };
struct Array { char *data; long size; int type; };
struct Result { long n; double values[8]; };
union Bits { double value; unsigned long long bits; };
typedef unsigned char Bool;
struct Guard { static int depth; Guard() { depth++; } ~Guard() { depth--; } };
int Guard::depth;
const long INITIAL = 1024;
static Result result;
static double re(Pair z) { return z.re; }
static double im(Pair z) { return z.im; }
template <typename T> size_t hash_integer(const T *value, Bool) { return (size_t)*value; }
template <typename T> Bool equal_integer(const T *a, const T *b, Bool) { return *a == *b; }
template <typename S, typename T, S (*real)(T), S (*imag)(T)> size_t hash_complex(const T *value, Bool equal_nan) {
  S a = real(*value), b = imag(*value);
  if (equal_nan && (a != a || b != b)) return 0;
  Bits x{a == 0 ? S(0) : a}, y{b == 0 ? S(0) : b};
  size_t h = 17;
  for (const Bits &part : {x, y}) h = h * 31 + part.bits;
  return h;
}
template <typename S, typename T, S (*real)(T), S (*imag)(T)> Bool equal_complex(const T *l, const T *r, Bool equal_nan) {
  bool a = real(*l) != real(*l) || imag(*l) != imag(*l), b = real(*r) != real(*r) || imag(*r) != imag(*r);
  if (a || b) return equal_nan && a && b;
  return real(*l) == real(*r) && imag(*l) == imag(*r);
}
template <typename T> void copy_value(char *data, const T *value) { std::copy_n(value, 1, (T *)data); }
template <typename T, size_t H(const T *, Bool), Bool E(const T *, const T *, Bool), void C(char *, const T *)>
static Result *unique(Array *self, Bool equal_nan) {
  Guard guard{};
  auto hash = [equal_nan](const T *v) -> size_t { return H(v, equal_nan); };
  auto equal = [equal_nan](const T *l, const T *r) -> bool { return E(l, r, equal_nan); };
  std::unordered_set<T *, decltype(hash), decltype(equal)> set(std::min(self->size, INITIAL), hash, equal);
  if (self->size > 100) throw std::runtime_error("too long");
  char *data = self->data;
  for (long i = 0; i < self->size; i++, data += sizeof(T)) set.insert((T *)data);
  result.n = set.size();
  if (sizeof(T) == sizeof(int)) {
    char *out = (char *)result.values;
    for (auto it = set.begin(); it != set.end(); it++, out += sizeof(T)) C(out, *it);
  }
  return &result;
}
typedef std::function<Result *(Array *, Bool)> Function;
std::unordered_map<int, Function> functions = {
  {1, unique<int, hash_integer<int>, equal_integer<int>, copy_value<int>>},
  {3, unique<Pair, hash_complex<double, Pair, re, im>, equal_complex<double, Pair, re, im>, copy_value<Pair>>},
};
static Result *run(Array *array, bool equal_nan) {
  try {
    if (functions.find(array->type) == functions.end()) return nullptr;
    return functions[array->type](array, equal_nan);
  } catch (const std::bad_alloc &) {
    note(1);
    return nullptr;
  } catch (const std::exception &error) {
    note(error.what()[0]);
    return nullptr;
  }
}
int cpp_test_entry() {
  int v[101];
  for (int i = 0; i < 101; i++) v[i] = i * 37 % 9;
  Array a = {(char *)v, 100, 1};
  Result *r = run(&a, false);
  int sum = 0;
  for (int i = 0; i < r->n; i++) sum += ((int *)r->values)[i];
  note((int)r->n); note(sum); note(Guard::depth);
  a.type = 9;
  note(run(&a, false) == nullptr);
  a.type = 1;
  a.size = 101;
  note(run(&a, false) == nullptr); note(Guard::depth);
  double zero = 0, nan = zero / zero;
  double z[12] = {1, 2, 1, 2, nan, 1, 2, nan, 0.0, -0.0, -0.0, 0.0};
  Array c = {(char *)z, 6, 3};
  note((int)run(&c, true)->n); note((int)run(&c, false)->n);
  return trace;
}
'''),
    ('transparent-hash-lookup', 1111112, r'''
#include <unordered_map>
#include <unordered_set>
#include <string>
#include <string_view>
#include <functional>
struct H { using is_transparent = void; size_t operator()(std::string_view v) const noexcept {
  return std::hash<std::string_view>{}(v); } }; int cpp_test_entry() {
  std::unordered_map<std::string, int, H, std::equal_to<>> m; m["one"] = 1; m["two"] = 2;
  std::string_view k = "two"; auto it = m.find(k); const auto &c = m;
  std::unordered_set<std::string, H, std::equal_to<>> s{"a", "b"}; auto r = m.equal_range(k);
  return it->second + m.count(k) * 10 + (c.find(std::string_view("x")) == c.end()) * 100 + s.count("a") * 1000 + s.contains(std::string_view("b")) * 10000 + (r.first != r.second) * 100000 + m.contains("one") * 1000000; }
'''),
    ('hash-equal-range', 9151, r'''
#include <unordered_map>
#include <unordered_set>
int cpp_test_entry() { std::unordered_map<int, int> m{{1, 2}, {3, 4}}; const auto &c = m; int r = 0;
  for (auto p = m.equal_range(3); p.first != p.second; ++p.first) { p.first->second += 5; r += p.first->second; }
  auto q = c.equal_range(7); std::unordered_set<long> s{4, 5}; auto t = s.equal_range(5);
  return r * 1000 + (q.first == q.second) * 100 + (*t.first) * 10 + s.contains(4) + m.contains(9) * 4; }
'''),
    ('hash-keys-of-two-types', 11402, r'''
#include <unordered_map>
#include <string>
#include <functional>
struct Key { int a, b; }; struct H { using is_transparent = void; size_t operator()(const Key &k) const {
  return k.a * 31u + k.b; } size_t operator()(int v) const { return v * 31u; } }; struct E {
  using is_transparent = void; bool operator()(const Key &x, const Key &y) const { return x.a == y.a && x.b == y.b;
  } bool operator()(const Key &x, int y) const { return x.a == y && !x.b; }
  bool operator()(int x, const Key &y) const { return (*this)(y, x); } };
int cpp_test_entry() { std::unordered_map<Key, int, H, E> m; for (int i = 0; i < 40; i++) m[Key{i, i & 1}] = i * 3;
  int r = 0; for (int i = 0; i < 40; i++) { auto it = m.find(i); if (it != m.end()) r += it->second; }
  return r * 10 + m.contains(Key{5, 1}) * 2 + m.contains(5); }
'''),
    ('map-emplace', 216144, r'''
#include <unordered_map>
#include <string>
#include <memory>
int cpp_test_entry() { std::unordered_map<std::string, std::unique_ptr<int>> m;
  auto [a, ok] = m.emplace(std::string("x"), std::make_unique<int>(4));
  auto [b, again] = m.emplace("x", std::make_unique<int>(9)); auto c = m.try_emplace("y", new int(6));
  auto d = m.try_emplace("y", nullptr);
  return *a->second + *b->second * 10 + ok * 100 + again * 200 + *c.first->second * 1000 + c.second * 10000 + d.second * 20000 + m.size() * 100000; }
'''),
    ('hash-moves', 1225038453, r'''
#include <unordered_map>
#include <unordered_set>
#include <string>
#include <memory>
int copies; struct K { int v; K(int v) : v(v) {} K(const K &o) : v(o.v) { copies++; } K(K &&o) noexcept : v(o.v) {
  o.v = -1; } bool operator==(const K &o) const { return v == o.v; } }; struct H {
  size_t operator()(const K &k) const { return k.v; } };
int cpp_test_entry() { std::unordered_map<K, std::string, H> m; K a(1); m.emplace(std::move(a), "one");
  m[K(2)] = "two"; m.insert({K(3), "three"}); m.insert(std::make_pair(4, "four")); m.insert_or_assign(K(2), "deux");
  m.insert_or_assign(K(5), "cinq"); int n = copies; std::unordered_set<K, H> s;
  for (int i = 0; i < 20; i++) s.emplace(i % 7); s.insert(K(30)); auto r = s.insert(K(3));
  std::unordered_map<int, std::unique_ptr<int>> u;
  for (int i = 0; i < 50; i++) u.emplace(i, std::make_unique<int>(i)); u.try_emplace(3, new int(9)); int t = 0;
  for (auto &e : u) t += *e.second;
  std::unordered_map<int, std::string> w{{1, "a"}, {2, "b"}}, x(w.begin(), w.end()); w.insert(x.begin(), x.end());
  w.emplace_hint(w.end(), 3, "c");
  return (n == copies) + a.v * -2 + m.size() * 10 + m[K(2)].size() * 100 + s.size() * 1000 + r.second * 100000 + t * 1000000 + w.size() * 10000; }
'''),
    ('unordered-constructors', 25028719, r'''
#include <unordered_map>
#include <unordered_set>
#include <memory>
#include <string>
#include <vector>
struct H { int m = 7; std::size_t operator()(int v) const { return v % m; } }; struct E {
  bool operator()(int a, int b) const { return a % 10 == b % 10; } }; template<class M> int f(const M &m) {
  return m.size() * 10 + m.hash_function().m; } int cpp_test_entry() {
  using A = std::allocator<std::pair<const int, long>>;
  std::unordered_map<int, long, H, E, A> m(8, H{3}), n({{1, 2}, {11, 3}, {4, 5}}, 4, H{5}, E(), A());
  std::vector<std::pair<int, long>> v{{1, 1}, {2, 2}, {21, 9}};
  std::unordered_map<int, long, H, E> r(v.begin(), v.end(), 16, H{4}); m = n;
  std::unordered_set<int, H, E> s{1, 11, 12, 13}, t(v.size()), u({5, 15}, 1, H{2});
  std::unordered_set<int> w(std::allocator<int>{});
  static_assert(std::is_same_v<decltype(m)::allocator_type, A> && std::is_same_v<decltype(m), decltype(r)>);
  auto a = m.get_allocator(); long *p = std::allocator_traits<A>::rebind_alloc<long>(a).allocate(1); *p = 5;
  long k = *p; std::allocator<long>().deallocate(p, 1); std::swap(s, u);
  return f(m) * 1000000 + f(r) * 1000 + f(s) + f(u) * 100 + (m == n) + (n != r) + w.size() + t.size() + k; }
'''),
    ('multi-containers', 351222, r'''
#include <iterator>
#include <string>
#include <typeinfo>
#include <unordered_map>
#include <unordered_set>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
struct Bad {
  size_t operator()(int v) const { return v % 3; }
};
template <class C>
static bool grouped(const C &c) {
  int groups = 0;
  std::unordered_set<int> seen;
  for (auto it = c.begin(); it != c.end();) {
    auto r = c.equal_range(*it);
    if (r.first != it || !seen.insert(*it).second) return false;
    it = r.second;
    groups++;
  }
  return groups == (int)seen.size();
}
struct Text {
  typedef void is_transparent;
  size_t operator()(const std::string &s) const { return s.size(); }
  size_t operator()(const char *s) const {
    size_t n = 0;
    while (s[n]) n++;
    return n;
  }
};
struct Same {
  typedef void is_transparent;
  bool operator()(const std::string &a, const std::string &b) const { return a == b; }
  bool operator()(const std::string &a, const char *b) const { return a == b; }
  bool operator()(const char *a, const std::string &b) const { return b == a; }
};
int cpp_test_entry() {
  std::unordered_multiset<int, Bad> s;
  for (int i = 0; i < 300; i++) s.insert(i * 7 % 23);
  note((int)s.size());
  note((int)s.count(3));
  note((int)s.count(99));
  note(grouped(s));
  note(*s.find(4));
  note(s.find(77) == s.end());
  auto r = s.equal_range(5);
  note((int)std::distance(r.first, r.second));
  note(*r.first);
  s.erase(s.find(5));
  note((int)s.count(5));
  note((int)s.erase(6));
  note((int)s.erase(6));
  note((int)s.size());
  note(grouped(s));
  std::unordered_multiset<int, Bad> c(s), d{1, 2, 1, 3, 1}, e = {3, 1, 1, 2, 1}, f = {3, 1, 2, 2, 1};
  note(c == s);
  note(d == e);
  note(d != f);
  note(d == f);
  d = {9, 9, 8};
  note((int)d.count(9));
  d.swap(e);
  note((int)d.size());
  swap(d, e);
  note((int)d.size());
  c.insert(d.begin(), d.end());
  note((int)c.count(9));
  note(*c.insert(c.begin(), 9));
  note(*c.emplace_hint(c.end(), 12));
  note((int)c.count(12));
  c.rehash(1000);
  note(grouped(c));
  note((int)c.count(9));
  auto all = c.equal_range(9);
  auto after = c.erase(all.first, all.second);
  note((int)c.count(9));
  note(after == all.second);
  c.clear();
  note(c.empty());
  std::unordered_multimap<int, std::string> m;
  for (int i = 0; i < 60; i++) m.emplace(i % 7, std::string(i % 5, 'a'));
  m.insert({3, "zz"});
  m.insert(std::make_pair(4, "yy"));
  std::pair<const int, std::string> one(5, "x");
  m.insert(one);
  note((int)m.size());
  note((int)m.count(3));
  int total = 0;
  for (auto q = m.equal_range(4); q.first != q.second; ++q.first) total += (int)q.first->second.size();
  note(total);
  std::unordered_multimap<int, std::string> n(m.begin(), m.end()), o(std::move(m));
  note(n == o);
  note((int)m.size());
  note((int)o.erase(2));
  note(n != o);
  o.find(0)->second = "changed";
  note(o.find(0)->second == "changed");
  const auto &k = o;
  note((int)std::distance(k.equal_range(0).first, k.equal_range(0).second));
  note(k.find(70) == k.end());
  std::unordered_map<int, int> u = {{1, 2}, {3, 4}};
  u = {{5, 6}, {7, 8}, {9, 1}};
  note((int)u.size());
  note(u.erase(u.begin(), u.end()) == u.end());
  std::unordered_set<int> w{1, 2, 3};
  w = {4};
  note((int)w.size());
  std::unordered_multiset<std::string, Text, Same> t{"ab", "cd", "ab"};
  note((int)t.count("ab"));
  note(typeid(std::iterator_traits<decltype(t.begin())>::iterator_category) == typeid(std::forward_iterator_tag));
#if __cplusplus >= 202002L
  const char *key = "ab";
  note((int)t.count(key));
  note(t.contains(key));
  note(*t.find(key) == "ab");
  auto tr = t.equal_range(key);
  note((int)std::distance(tr.first, tr.second));
  note((int)erase_if(s, [](int v) { return v % 2 == 0; }));
  note((int)std::erase_if(n, [](const auto &p) { return p.first > 3; }));
  std::unordered_map<int, int> x{{1, 1}, {2, 2}};
  note((int)std::erase_if(x, [](const auto &p) { return p.second == 2; }));
  note((int)std::erase_if(w, [](int) { return true; }));
#endif
  return trace;
}
'''),
]
INVALID = [
    ('#include <unordered_map>\nint main(){const std::unordered_map<int,int> m;return m[1];}', 'cpp.no-viable-overload'),
    ('#include <unordered_set>\nint main(){std::unordered_set<int> s;*s.begin()=1;return 0;}', 'cpp.const-assignment'),
    ('#include <unordered_map>\nint main(){std::unordered_map<int,int> m;std::unordered_map<int,int>::iterator i=m.cbegin();return 0;}', 'cpp.no-viable-overload'),
]
# Valid C++17 that stays diagnosed.
GAPS = [
    ('#include <unordered_map>\nint main(){std::unordered_map<int,int> m;m.extract(1);return 0;}', 'cpp.no-member'),
]


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++20'])),)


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


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected is not valid, message
