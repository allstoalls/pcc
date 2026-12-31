"""Conversions to classes and the choice of constructors.

N4659 [dcl.init]/17, [over.match.copy], [class.copy.elision]/3, [stmt.ranged], [dcl.fct.default].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are only linked, not run: their library functions trap.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'strcpy', 'strlen'))

PROGRAMS = (
    ('lists-of-pairs', 32610656, r'''
#include <map>
#include <unordered_map>
#include <vector>
struct K {
  std::map<int, int> m;
  std::map<int, int> n{{5, 6}};
  K() : m{{1, 2}} {}
  K(int) : m({{1, 2}}) {}
};
int g(const std::map<int, int> &m) { return m.begin()->second; }
std::map<char, int> named{{'a', 7}};
std::map<int, int> made() { return {{1, 8}}; }
struct P {
  int a, b;
  P(int x, int y) : a(x), b(y) {}
};
struct M {
  int how;
  M(std::initializer_list<P> l) : how(1 + l.size() * 10) {}
  M(const M &) : how(2) {}
  template <class T>
  M(T, T) : how(3) {}
};
struct N {
  int how;
  N(const N &o) : how(o.how + 100) {}
  N(int a, int b) : how(a * 10 + b) {}
};
int cpp_test_entry() {
  K k, l(1);
  std::map<int, int> *p = new std::map<int, int>{{1, 3}};
  const std::map<int, int> c{{1, 2}};
  std::unordered_map<char, int> u{{'x', 4}};
  M a{{1, 2}}, b({1, 2}), d{1, 2}, e{{1, 2}, {3, 4}};
  N n{1, 2}, o({3, 4});
  long r = k.m[1] + k.n[5] * 10 + l.m[1] * 100 + (*p)[1] * 1000 + c.at(1) * 10000 + u['x'] * 100000;
  delete p;
  r = r * 100 + g({{1, 9}}) + named['a'] + made()[1] + std::map<int, int>{{1, 2}}.size();
  return int(r % 1000003) * 100 + a.how + b.how * 3 + d.how * 5 + e.how * 7 + n.how * 11 + o.how * 13;
}
'''),
    ('arrays-to-views', 366280651, r'''
#include <cstddef>
#include <cstdint>
#include <type_traits>
#include <array>
#include <utility>
constexpr size_t dynamic_extent = size_t(-1);
template <typename T, size_t N = dynamic_extent>
class Span;
template <typename C, typename T>
using EnableIfContainer = std::enable_if_t<std::is_convertible_v<decltype(std::declval<C>().data()), T *> &&
                                           std::is_integral_v<decltype(std::declval<C>().size())>>;
template <typename T, size_t N>
class Span {
 public:
  template <typename U = T, typename = std::enable_if_t<N == 0 || N == dynamic_extent, U>>
  constexpr Span() : data_(nullptr), size_(0) {}
  constexpr Span(T *ptr, size_t len) : data_(ptr), size_(len) {}
  template <size_t NA, typename = std::enable_if_t<N == NA || N == dynamic_extent>>
  constexpr Span(T (&array)[NA]) : data_(array), size_(NA) {}
  template <size_t NA, typename U, typename = EnableIfContainer<std::array<U, NA>, T>,
            typename = std::enable_if_t<N == NA || N == dynamic_extent>>
  constexpr Span(std::array<U, NA> &array) : data_(array.data()), size_(NA) {}
  template <size_t NA, typename U, typename = std::enable_if_t<std::is_convertible_v<U (*)[], T (*)[]>>,
            typename = std::enable_if_t<N == dynamic_extent || N == NA>>
  constexpr Span(Span<U, NA> other) : data_(other.data()), size_(other.size()) {}
  constexpr T *data() const { return data_; }
  constexpr size_t size() const { return size_; }
  constexpr T &operator[](size_t i) const { return data_[i]; }
  constexpr Span<T> first(size_t len) const { return Span<T>(data(), len); }

 private:
  T *data_;
  size_t size_;
};
template <typename T>
Span(T *, size_t) -> Span<T>;
template <typename T, size_t size>
Span(T (&array)[size]) -> Span<T, size>;
static int sum(Span<const uint8_t> v) {
  int r = 0;
  for (size_t i = 0; i < v.size(); i++) r += v[i];
  return r;
}
static int words(int *ret, Span<const unsigned long> w) {
  *ret = int(w.size());
  return int(w[0]);
}
static const uint8_t table[] = {1, 2, 3};
static const uint8_t grid[2][2] = {{1, 2}, {3, 4}};
static int same(uint8_t seed[3]) { return seed[0]; }
int cpp_test_entry() {
  static const unsigned long k[] = {7, 8, 9, 10};
  uint8_t seed[4] = {1, 2, 3, 4};
  int n = 0;
  int r = words(&n, k) + n * 10;
  r += sum(table) * 100 + sum(seed) * 1000 + same(seed);
  r += sum(grid[1]) * 10000;
  auto part = Span(seed).first(2);
  r += int(part.size()) * 100000;
  Span<const uint8_t> bytes;
  switch (r & 1) {
    case 0:
      bytes = table;
      break;
    default:
      bytes = seed;
  }
  r += sum(bytes) * 1000000;
  Span<const uint8_t> kept(table);
  r += sum(Span(table)) * 10000000;
  r += sum(part) * 100000000;
  return r + int(kept.size());
}
'''),
    ('string-arrays', 52341247, r'''
#include <cstddef>
#include <type_traits>
template <class T>
struct View {
  template <size_t NA, typename = std::enable_if_t<NA != 0>>
  constexpr View(T (&array)[NA]) : data(array), size(NA) {}
  constexpr View(T *p, size_t n) : data(p), size(n) {}
  T *data;
  size_t size;
};
struct Fixed {
  Fixed(const int (&v)[3]) : n(v[0]) {}
  int n;
};
struct Cb {
  template <class R>
  Cb(R (&f)(int)) : n(f(4)) {}
  int n;
};
struct Mv {
  template <size_t N>
  Mv(int (&&v)[N]) : n(int(N)) {}
  int n;
};
struct Str {
  template <size_t N>
  Str(const char (&s)[N]) : n(int(N)) {}
  int n;
};
static int fixed(Fixed f) { return f.n; }
static int fixed_ref(const Fixed &f) { return f.n; }
static int cb(Cb c) { return c.n; }
static int mv(Mv m) { return m.n; }
static int str(const Str &s) { return s.n; }
static int str2(Str &&s) { return s.n; }
static int times(int v) { return v * 3; }
static int pick(const Str &) { return 1; }
static int pick(const void *) { return 2; }
static int over(View<const int>) { return 5; }
static int over(const Str &) { return 6; }
static Str made() { return "abcd"; }
static View<const int> wide(const int (&v)[3]) { return v; }
struct Holder {
  Str s;
  View<int> v;
  Holder(int (&a)[2]) : s("xy"), v(a) {}
};
template <size_t N>
static int tmpl(int (&a)[N]) {
  View<int> v = a;
  return int(v.size);
}
int cpp_test_entry() {
  int a[3] = {7, 8, 9};
  const int c[3] = {4, 5, 6};
  int two[2] = {1, 2};
  int r = fixed(a) + fixed_ref(c) * 10 + cb(times) * 100 + str("abc") * 10000 + str2("ab") * 100000 +
          pick("abc") * 1000000 + over(a) * 10000000;
  typedef int T3[2];
  int s = mv(static_cast<T3 &&>(two)) + made().n * 10 + int(wide(a).size) * 100;
  Holder h(two);
  s += h.s.n * 1000 + int(h.v.size) * 10000 + tmpl(two) * 100000;
  Fixed f = a;
  f = c;
  Str q = "x";
  q = "xyz";
  const Str &k = "hello";
  s += f.n * 1000000 + q.n * 10000000 + k.n * 100000000;
  return r;
}
'''),
    ('functions-by-reference', 644223352, r'''
#include <cstddef>
#include <type_traits>
template <class T>
struct View {
  template <size_t NA, typename = std::enable_if_t<NA != 0>>
  constexpr View(T (&array)[NA]) : data(array), size(NA) {}
  constexpr View(T *p, size_t n) : data(p), size(n) {}
  T *data;
  size_t size;
};
struct Fixed {
  Fixed(const int (&v)[3]) : n(v[0]) {}
  int n;
};
struct Cb {
  template <class R>
  Cb(R (&f)(int)) : n(f(4)) {}
  int n;
};
struct Mv {
  template <size_t N>
  Mv(int (&&v)[N]) : n(int(N)) {}
  int n;
};
struct Str {
  template <size_t N>
  Str(const char (&s)[N]) : n(int(N)) {}
  int n;
};
static int fixed(Fixed f) { return f.n; }
static int fixed_ref(const Fixed &f) { return f.n; }
static int cb(Cb c) { return c.n; }
static int mv(Mv m) { return m.n; }
static int str(const Str &s) { return s.n; }
static int str2(Str &&s) { return s.n; }
static int times(int v) { return v * 3; }
static int pick(const Str &) { return 1; }
static int pick(const void *) { return 2; }
static int over(View<const int>) { return 5; }
static int over(const Str &) { return 6; }
static Str made() { return "abcd"; }
static View<const int> wide(const int (&v)[3]) { return v; }
struct Holder {
  Str s;
  View<int> v;
  Holder(int (&a)[2]) : s("xy"), v(a) {}
};
template <size_t N>
static int tmpl(int (&a)[N]) {
  View<int> v = a;
  return int(v.size);
}
int cpp_test_entry() {
  int a[3] = {7, 8, 9};
  const int c[3] = {4, 5, 6};
  int two[2] = {1, 2};
  int r = fixed(a) + fixed_ref(c) * 10 + cb(times) * 100 + str("abc") * 10000 + str2("ab") * 100000 +
          pick("abc") * 1000000 + over(a) * 10000000;
  typedef int T3[2];
  int s = mv(static_cast<T3 &&>(two)) + made().n * 10 + int(wide(a).size) * 100;
  Holder h(two);
  s += h.s.n * 1000 + int(h.v.size) * 10000 + tmpl(two) * 100000;
  Fixed f = a;
  f = c;
  Str q = "x";
  q = "xyz";
  const Str &k = "hello";
  s += f.n * 1000000 + q.n * 10000000 + k.n * 100000000;
  return s;
}
'''),
    ('ranges-found-by-argument', 128129, r'''
namespace n {
struct St {
  int v[4];
  int k;
};
struct It {
  const St *s;
  int i;
  int operator*() const { return s->v[i]; }
  It &operator++() {
    ++i;
    return *this;
  }
  bool operator!=(It o) const { return i != o.i; }
};
It begin(const St *s) { return {s, 0}; }
It end(const St *s) { return {s, s->k}; }
enum class E { a = 3 };
int data[5] = {1, 2, 3, 4, 5};
int *begin(E) { return data; }
int *end(E e) { return data + int(e); }
} // namespace n
int cpp_test_entry() {
  n::St s{{1, 2, 3, 4}, 3};
  int r = 0;
  for (int x : &s) r = r * 10 + x;
  n::St *p = &s;
  for (int x : p) r = r * 10 + x;
  for (int &x : n::E::a) {
    r += x;
    x = 0;
  }
  return r + n::data[1] + n::data[4] * 1000;
}
'''),
    ('deduction-in-conditions', 22106, r'''
template <class T>
struct S {
  T *p;
  int n;
  S(T *q, int k) : p(q), n(k) {}
  explicit operator bool() const { return n > 0; }
  bool operator!=(const S &o) const { return n != o.n; }
};
int cpp_test_entry() {
  int a[3] = {1, 2, 3};
  int r = 0;
  if (S(a, 2) != S(a, 3)) r += 1;
  if (S(a, 0))
    r += 10;
  else if (S(a, 1))
    r += 100;
  int k = 0;
  while (S(a, k) != S(a, 3)) ++k;
  if (S s(a, 2); s) r += s.n * 1000;
  for (; S(a, k) != S(a, 5); ++k) r += 10000;
  return r + k;
}
'''),
    ('function-assigned-to-an-object', 5207, r'''
#include <variant>
using F = int (*)(int);
using G = int (*)(int, int);
struct C {
  std::variant<std::monostate, F, G> cb;
  int operator()(int a, int b) const {
    switch (cb.index()) {
      default:
        return 0;
      case 1:
        return std::get<1>(cb)(a);
      case 2:
        return std::get<2>(cb)(a, b);
    }
  }
};
struct H {
  int k;
  C c;
};
static void set(H *h, int (*f)(int)) { h->c.cb = f; }
static void set2(H *h, G f) { h->c.cb = f; }
static int one(int a) { return a + 1; }
static int two(int a, int b) { return a * b; }
int cpp_test_entry() {
  H h{};
  int r = h.c(1, 2);
  set(&h, one);
  r = r * 10 + h.c(4, 5);
  set2(&h, &two);
  r = r * 100 + h.c(4, 5);
  H *p = &h;
  p->c.cb = one;
  return r * 10 + p->c(6, 7);
}
'''),
    ('function-template-assigned', 10140215, r'''
struct A {
  int (*f)(int);
  int n;
  template <class T>
  A &operator=(const T &t) {
    n += 3;
    f = t;
    return *this;
  }
};
static int inc(int x) { return x + 1; }
static int dbl(int x) { return x * 2; }
static int calls = 0;
static A &at(A *a) {
  ++calls;
  return a[calls];
}
typedef int (*F)(int);
static F pick() {
  calls = 1;
  return dbl;
}
struct T {
  F table[2];
};
int cpp_test_entry() {
  A a[4] = {};
  F t[2] = {inc, dbl};
  T k = {{dbl, inc}};
  at(a) = t[1];
  int r = a[1].f(5);
  at(a) = pick();
  r = r * 100 + a[2].f(7);
  calls = 2;
  at(a) = inc;
  r = r * 100 + a[3].f(1);
  calls = 0;
  at(a) = k.table[1];
  return r * 100 + a[1].f(8) + a[1].n;
}
'''),
    ('local-returned-as-another-class', 4035, r'''
#include <optional>
struct V {
  int *p;
  int n;
  V() : p(nullptr), n(0) {}
  V(const V &) = delete;
  V(V &&o) : p(o.p), n(o.n) { o.p = nullptr; }
  ~V() { delete p; }
};
struct R {
  V a;
  int k = 3;
};
static std::optional<R> make(int n) {
  R r;
  if (n < 0) return std::nullopt;
  r.a.p = new int(n);
  r.a.n = n;
  return r;
}
static std::optional<V> mv(int n) {
  V v;
  v.n = n;
  return v;
}
int cpp_test_entry() {
  auto x = make(5), y = make(-1);
  auto z = mv(4);
  return *x->a.p + x->k * 10 + y.has_value() * 100 + z->n * 1000;
}
'''),
    ('rvalue-results', 17392076, r'''
struct M {
  int n;
  M(int v) : n(v) {}
  M(M &&o) : n(o.n) { o.n = -1; }
  M(const M &o) : n(o.n + 1000) {}
};
struct W {
  int v;
  W(const M &m) : v(m.n) {}
  W(M &&m) : v(m.n + 1) { m.n = 0; }
};
struct X {
  int v;
  ~X() {}
  X(M m) : v(m.n) {}
  X(const X &o) : v(o.v) {}
};
struct B {
  int n;
  B(const B &) = default;
  B(int k) : n(k) {}
};
struct D : B {
  D() : B(7) {}
};
static W a() {
  M m(5);
  return m;
}
static W b(M m) { return m; }
static W c(M &m) { return m; }
static M global(9);
static W d() { return global; }
static W e() {
  static M s(3);
  return s;
}
static B f() {
  D x;
  return x;
}
static W g(const M m) { return m; }
int cpp_test_entry() {
  M m(20);
  return a().v + b(M(6)).v * 10 + c(m).v * 100 + d().v * 10000 + e().v * 100000 + f().n * 1000000 +
         g(M(1)).v * 10000000;
}
'''),
    ('parenthesized-lists', 246720, r'''
struct M {
  int v;
  M(int x) : v(x) {}
  M(M &&o) : v(o.v + 10) {}
  M(const M &o) : v(o.v + 20) {}
};
struct A {
  M m;
  int b;
};
struct P {
  int x, y;
};
struct Q {
  P p[2];
  char s[4];
  int z;
};
struct U {
  int v, w;
  U(int x, int y) : v(x), w(y) {}
  U(U &&o) : v(o.v + 10), w(o.w) {}
};
struct T {
  int v, w;
  T(int x, int y) : v(x), w(y) {}
};
struct Holder {
  A a;
  Q q;
  U u;
  T t;
  Holder() : a({1, 2}), q({{1, 2, 3, 4}, "ab", 5}), u({3, 4}), t({5, 6}) {}
};
template <class X>
X make(int a, int b) {
  return X({a, b});
}
template <int N>
struct F {
  char v[N];
  template <int... I>
  static constexpr F of(const char *s) {
    return (void)s, F({{s[I]..., '\0'}});
  }
};
constexpr F<4> text = F<4>::of<0, 1, 2>("abc");
int f(Q q) { return q.p[1].y * 10 + q.z; }
int f(int x) { return x; }
int cpp_test_entry() {
  Holder h;
  int r = h.a.m.v + h.q.p[1].x + h.q.s[1] + h.u.v + h.t.w;
  A x({1, 2});
  r = r * 3 + x.m.v;
  P p({7, 8});
  r = r * 3 + p.y;
  P *n = new P({9, 10});
  r = r * 3 + n->x;
  delete n;
  A *m = new A({4, 5});
  r = r * 3 + m->m.v;
  delete m;
  r = r * 3 + make<P>(1, 2).y + make<A>(3, 4).m.v + make<U>(5, 6).v + make<T>(7, 8).w;
  r = r * 3 + f({1, 2, 3, 4, "xy", 6}) + f({{{1, 2}, {3}}, {'a', 'b'}, 9}) + f({5});
  static_assert(text.v[1] == 'b' && text.v[3] == 0, "");
  Q q({p, 1, 2, "abc", 3});
  return r * 3 + text.v[2] + q.p[0].x + q.p[1].y + q.z;
}
'''),
    ('movable-arguments', 27516, r'''
template <class T>
struct rr {
  typedef T t;
};
template <class T>
struct rr<T &> {
  typedef T t;
};
template <class T>
constexpr typename rr<T>::t &&mv(T &&v) noexcept {
  return static_cast<typename rr<T>::t &&>(v);
}
struct M {
  int k;
  explicit M(int a) : k(a) {}
  M(const M &) = delete;
  M(M &&) = default;
};
struct D : M {
  int j = 7;
  using M::M;
};
struct N {
  int k;
  explicit N(int a) : k(a) {}
  N(const N &o) : k(o.k + 1) {}
  N(N &&o) : k(o.k + 10) { o.k = 0; }
  ~N() {}
};
struct W {
  M m;
  int s;
  W(M a, int v) : m(mv(a)), s(v) {}
  explicit W(M a) : m(mv(a)), s(1) {}
};
struct L {
  N n;
  L(N a, int) : n(mv(a)) {}
  L(N a, N b, char) : n(a.k * 100 + b.k) {}
};
template <class P, class F>
struct Map {
  P p;
  F f;
  Map(P &&a, F &&b) : p(mv(a)), f(mv(b)) {}
  Map(const Map &) = delete;
  Map(Map &&) = default;
  int run() { return f(p()); }
};
template <class P, class F, class G>
struct Map<Map<P, F>, G> {
  P p;
  F f;
  G g;
  Map(Map<P, F> m, G &&b) : p(mv(m.p)), f(mv(m.f)), g(mv(b)) {}
  Map(const Map &) = delete;
  Map(Map &&) = default;
  int run() { return g(f(p())); }
};
template <class P, class F>
Map(P, F) -> Map<P, F>;
template <class P>
auto wrap(P &&p, int k) {
  return Map(static_cast<P &&>(p), [k](int r) { return r * k; });
}
int take(M a) { return a.k; }
int cpp_test_entry() {
  M m(5);
  D d(6);
  N n(3);
  W w(mv(m), 3);
  W v(mv(d), 4);
  W *p = new W(mv(m));
  W u{mv(m), 9};
  W x(M(8), 2);
  int r = w.m.k + w.s * 10 + v.m.k * 100 + p->m.k + u.m.k * u.s + x.m.k * 3 + take(mv(d));
  delete p;
  L a(n, 1), b(mv(n), 2), c(N(4), N(2), 'c');
  r = r * 7 + a.n.k + b.n.k * 3 + n.k + c.n.k;
  int z = 2;
  auto q = wrap(Map([z] { return z + 3; }, [](int i) { return i + 1; }), 11);
  return r * 5 + q.run();
}
'''),
    ('calls-in-default-arguments', 17558626, r'''
#include <algorithm>
#include <string>
static int calls;
unsigned cores() { return ++calls + 2; }
template <class T>
T twice(T a) {
  calls += 100;
  return a * 2;
}
template <class T>
const T &least(const T &a, const T &b) {
  return b < a ? b : a;
}
template <class T>
constexpr T same(T a) {
  return a;
}

int plain(int a = twice(3)) { return a; }
unsigned long bounded(unsigned long a = least(4u, cores())) { return a; }
int listed(const int &a = std::max(3, 4)) { return a; }
constexpr int fixed(int a = same(5)) { return a; }
static_assert(fixed() == 5, "");

struct B {
  int v;
  B(int a = twice(4)) : v(a) {}
  int more(int a = twice<long>(5), int b = same('c')) const { return v + a + b; }
};
struct D : B {
  D() {}
};
B global;

template <class X>
struct S {
  int v;
  explicit S(int a, unsigned long b = std::min(16u, cores())) : v(a + b) {}
  int m(X a = twice(X(3))) { return a + v; }
};
template <class X>
int free(X a, int b = twice(sizeof(X))) {
  return a + b;
}
template <class U>
int nested(U u) {
  S<U> s(u);
  return s.m();
}

int cpp_test_entry() {
  int start = calls;          // 100
  int r = plain() + plain(1); // 6 + 1, calls 200
  r = r * 7 + bounded();      // calls 201 -> 4
  r = r * 7 + bounded(9);
  r = r * 7 + listed() + listed(2);
  r = r * 7 + fixed();
  D d; // calls 301
  r = r * 7 + d.v + global.v;
  r = r * 7 + d.more(1) + d.more();
  r = r * 7 + S<int>(1).v;
  r = r * 7 + free(1) + free('a');
  r = r % 1000003 * 7 + nested(2) + nested(3L);
  return r * 3 + calls + start;
}
'''),
    ('temporary-of-a-class', 1500120, r'''
int live = 0, order = 0;
struct A {
  int n;
  A(const char *p) : n(p[0]) { ++live; }
  A(int k) : n(k) { ++live; }
  A(const A &) = delete;
  ~A() {
    --live;
    order = order * 3 + n % 7;
  }
  int get() const { return n; }
};
struct T {
  int n;
  long m;
  T(const char *p) : n(p[1]), m(4) {}
  int get() const { return n + int(m); }
};
struct N {
  int n;
  template <int K>
  N(const char (&)[K]) : n(K) {}
};
struct Base {
  int b = 3;
};
struct D : Base {
  int d = 9;
  ~D() { order += 5; }
};
int sum(int a, int b, int c) { return a + b * 3 + c * 7; }
template <class... V>
int all(const V &...v) {
  return sum(static_cast<const A &>(v).get()...);
}
template <class... V>
int triv(const V &...v) {
  return sum(static_cast<const T &>(v).get()...);
}
struct F {
  int b : 5;
};
int cpp_test_entry() {
  A a(2);
  T t("xyz");
  F f{7};
  long big = (1L << 33) + 11;
  int r = 0;
  r = all("a", 3, a);
  return r % 100000 + order % 1000 * 100000;
}
'''),
    ('temporary-of-a-scalar', 33, r'''
int live = 0, order = 0;
struct A {
  int n;
  A(const char *p) : n(p[0]) { ++live; }
  A(int k) : n(k) { ++live; }
  A(const A &) = delete;
  ~A() {
    --live;
    order = order * 3 + n % 7;
  }
  int get() const { return n; }
};
struct T {
  int n;
  long m;
  T(const char *p) : n(p[1]), m(4) {}
  int get() const { return n + int(m); }
};
struct N {
  int n;
  template <int K>
  N(const char (&)[K]) : n(K) {}
};
struct Base {
  int b = 3;
};
struct D : Base {
  int d = 9;
  ~D() { order += 5; }
};
int sum(int a, int b, int c) { return a + b * 3 + c * 7; }
template <class... V>
int all(const V &...v) {
  return sum(static_cast<const A &>(v).get()...);
}
template <class... V>
int triv(const V &...v) {
  return sum(static_cast<const T &>(v).get()...);
}
struct F {
  int b : 5;
};
int cpp_test_entry() {
  A a(2);
  T t("xyz");
  F f{7};
  long big = (1L << 33) + 11;
  int r = 0;
  r = r * 3 + static_cast<const int &>(f.b) + static_cast<const int &>(big) + static_cast<int &&>(big) +
      (const int &)4;
  return r % 100000 + order % 1000 * 100000;
}
'''),
    ('reference-casts', 1049374, r'''
int live = 0, order = 0;
struct A {
  int n;
  A(const char *p) : n(p[0]) { ++live; }
  A(int k) : n(k) { ++live; }
  A(const A &) = delete;
  ~A() {
    --live;
    order = order * 3 + n % 7;
  }
  int get() const { return n; }
};
struct T {
  int n;
  long m;
  T(const char *p) : n(p[1]), m(4) {}
  int get() const { return n + int(m); }
};
struct N {
  int n;
  template <int K>
  N(const char (&)[K]) : n(K) {}
};
struct Base {
  int b = 3;
};
struct D : Base {
  int d = 9;
  ~D() { order += 5; }
};
int sum(int a, int b, int c) { return a + b * 3 + c * 7; }
template <class... V>
int all(const V &...v) {
  return sum(static_cast<const A &>(v).get()...);
}
template <class... V>
int triv(const V &...v) {
  return sum(static_cast<const T &>(v).get()...);
}
struct F {
  int b : 5;
};
int cpp_test_entry() {
  A a(2);
  T t("xyz");
  F f{7};
  long big = (1L << 33) + 11;
  int r = all("a", 3, a);
  r = r * 3 + triv("bc", t, "de");
  r = r * 3 + static_cast<const N &>("abcd").n + ((const A &)"q").get() + static_cast<A &&>(5).get();
  r = r * 3 + static_cast<const int &>(f.b) + static_cast<const int &>(big) + static_cast<int &&>(big) +
      (const int &)4;
  r = r * 3 + static_cast<const Base &>(D()).b + static_cast<Base &&>(D{}).b;
  const int &e = static_cast<const int &>(f.b) + 1;
  r += e;
  {
    const D &x = static_cast<const D &>(D());
    (void)&x;
    order *= 2;
  }
  float g = (const float &)r;
  r += int(g / 16);
  static_cast<const A &>("zz");
  (const A &)8;
  return r + order % 100000 + live * 1000000;
}
'''),
)
VALID = (
    'struct A { char v[3]; }; int g() { return A({{1, 2, 3}}).v[1]; }',
    'struct A { int a, b; }; int g() { return A({1, 2}).b; }',
    'struct A { int a, b; }; int g() { return A({}).b; }',
    'struct A { int a, b; }; int g() { A x({1, 2}); return x.b; }',
    'struct A { int a, b; }; int g() { A x({{1}, 2}); return x.b; }',
    'struct A { int a, b; }; int g() { A *p = new A({1, 2}); int r = p->b; delete p; return r; }',
    'struct A { int a, b; }; struct B { A x; B() : x({1, 2}) {} }; int g() { return B().x.b; }',
    'struct A { int a, b; A(int x, int y) : a(x), b(y) {} }; int g() { return A({1, 2}).b; }',
    'struct A { int a, b; }; template <class T> T f() { return T({3, 4}); } int g() { return f<A>().b; }',
    'template <int N> struct F { char v[N]; template <int... I> static constexpr F of(const char *s) { '
    'return (void)s, F({{s[I]..., \'\\0\'}}); } }; constexpr F<4> x = F<4>::of<0, 1, 2>("abc"); int g() { '
    'static_assert(x.v[1] == \'b\' && x.v[3] == 0, ""); return x.v[2]; }',
    'struct A { int a; }; int g() { return A({A{3}}).a; }',
    'struct M { int v; M(int x) : v(x) {} M(M &&o) : v(o.v + 10) {} }; struct A { M m; int b; }; int g() { '
    'return A({1, 2}).m.v; }',
    'struct M { int v; M(int x) : v(x) {} M(M &&o) : v(o.v + 10) {} }; struct A { M m; int b; }; int g() { '
    'A x({1, 2}); return x.m.v; }',
    'struct M { int v; M(int x) : v(x) {} M(M &&o) : v(o.v + 10) {} }; struct A { M m; int b; }; int g() { '
    'A *x = new A({1, 2}); return x->m.v; }',
    'struct M { int v; M(int x) : v(x) {} M(M &&o) : v(o.v + 10) {} }; struct A { M m; int b; }; struct B '
    '{ A x; B() : x({1, 2}) {} }; int g() { return B().x.m.v; }',
    'struct A { int v, w; A(int x, int y) : v(x), w(y) {} A(A &&o) : v(o.v + 10), w(o.w) {} }; int g() { '
    'return A({1, 2}).v; }',
    'struct A { int v, w; A(int x, int y) : v(x), w(y) {} A(A &&o) : v(o.v + 10), w(o.w) {} }; int g() { A '
    'x({1, 2}); return x.v; }',
    'struct A { int v; A(int x) : v(x) {} A(A &&o) : v(o.v + 10) {} }; int g() { return A({1}).v; }',
    'struct A { int a, b; A(int x, int y); A(const int (&)[2]); }; int g() { return A({1, 2}).b; }',
    'struct A { int v[2][2]; int w; }; int g() { return A({1, 2, 3, 4, 5}).w + A({{1, 2, 3}, 5}).w + '
    'A({{{1, 2}, {3}}}).v[1][0]; }',
    'struct A { char s[4]; int w; }; int g() { return A({"abc", 5}).w + A({{"ab"}, 5}).s[1]; }',
    'struct P { int x, y; }; struct A { P p; P q; int z; }; int g() { P p = {1, 2}; return A({p, 3, 4, '
    '5}).z + A({p, {3, 4}, 5}).q.y + A({1, 2, p, 9}).z; }',
    'struct P { int x, y; }; struct A { P p; int z; }; int f(A a) { return a.z; } int f(int) { return 100; '
    '} int g() { return f({1, 2, 3}) + f({7}); }',
    'struct M { M(int); M(const M &); }; struct A { M m; int b; }; int g() { return A({1, 2}).b; }',
    'struct D { int a; }; struct A { int a, b; A(int x, int y); A(const D &); }; int g() { return A({1}).b; }',
    'struct A { int a; A(const A &, int = 0); A(int); }; int g() { return A({1}).a; }',
    'template <bool B, class T = void> struct E { using type = T; }; template <class T> struct P { static '
    'constexpr bool is() { return false; } }; template <class T, class U, class V = void> struct C { '
    'static constexpr int v = 0; }; template <class T, class U> struct C<T, U, E<!P<U>::is()>> { static '
    'constexpr int v = 1; }; static_assert(C<int, int>::v == 0 && C<int, int, E<true>>::v == 1 && C<int, '
    'int, E<false>>::v == 0, "");',
    'template <bool B, class T = void> struct E { using type = T; }; template <class T> struct P { static '
    'constexpr bool is = false; }; template <class T, class U, class V = void> struct C { static constexpr '
    'int v = 0; }; template <class T, class U> struct C<T, U, E<!P<U>::is>> { static constexpr int v = 1; '
    '}; static_assert(C<int, int>::v == 0 && C<int, int, E<true>>::v == 1 && C<int, int, E<false>>::v == '
    '0, "");',
    'template <bool B, class T = void> struct E { using type = T; }; template <class T, class V = void> '
    'struct C { static constexpr int v = 0; }; template <class U> struct C<U, E<sizeof(U) == 4>> { static '
    'constexpr int v = 1; }; static_assert(C<int, int>::v == 0 && C<int, E<true>>::v == 1 && C<char, '
    'E<true>>::v == 0, "");',
    'template <bool B, class T = void> struct E { using type = T; }; template <int N, class V> struct C { '
    'static constexpr int v = 0; }; template <int N> struct C<N, E<(N > 3)>> { static constexpr int v = 1; '
    '}; static_assert(C<4, int>::v == 0 && C<4, E<true>>::v == 1 && C<3, E<true>>::v == 0, "");',
    'template <int N> struct I {}; template <class T, class V> struct C { static constexpr int v = 0; }; '
    'template <class T> struct C<T, I<sizeof(T)> *> { static constexpr int v = 1; }; static_assert(C<int, '
    'I<4>>::v == 0 && C<int, I<4> *>::v == 1 && C<char, I<4> *>::v == 0, "");',
    'template <int N> struct I {}; template <class T, class V> struct C { static constexpr int v = 0; }; '
    'template <class T> struct C<T, I<T::n>> { static constexpr int v = 1; }; struct A { static constexpr '
    'int n = 7; }; static_assert(C<A, I<4>>::v == 0 && C<A, I<7>>::v == 1 && C<int, I<7>>::v == 0, "");',
    'template <class T, class V> struct C; template <class T> struct C<T, int[sizeof(T)]> { static '
    'constexpr int v = 1; }; static_assert(C<int, int[4]>::v == 1, "");',
    'template <int N, int M> struct C { static constexpr int v = 0; }; template <int N> struct C<N, N + 1> '
    '{ static constexpr int v = 1; }; static_assert(C<1, 2>::v == 1 && C<1, 3>::v == 0, "");',
    'template <int N, int M> struct C { static constexpr int v = 0; }; template <int N> struct C<N, N * 2> '
    '{ static constexpr int v = 1; };',
    'template <class T, int M> struct C { static constexpr int v = 0; }; template <class T> struct C<T, '
    'sizeof(T)> { static constexpr int v = 1; }; static_assert(C<int, 4>::v == 1 && C<int, 3>::v == 0, "");',
    'template <class T> struct P { template <int N> struct X {}; static constexpr int v = 3; }; template '
    '<class T, class V> struct C { static constexpr int v = 0; }; template <class T> struct C<T, typename '
    'P<T>::template X<P<T>::v>> { static constexpr int v = 1; }; static_assert(C<int, P<int>::X<3>>::v == '
    '1 && C<int, P<char>::X<3>>::v == 0, "");',
    'template <class T> struct C { static constexpr int v = 0; }; template <class T, int N> struct C<T[N]> '
    '{ static constexpr int v = 1; }; template <class T, int N> struct C<T *[N]> { static constexpr int v '
    '= 2; }; static_assert(C<int[4]>::v == 1 && C<int *[3]>::v == 2 && C<int>::v == 0, "");',
    'template <class T, int N> struct C { static constexpr int v = 0; }; template <class T> struct C<T, '
    'sizeof(T)> { static constexpr int v = 1; }; template <class T> struct C<T *, sizeof(T *)> { static '
    'constexpr int v = 2; }; static_assert(C<int, 4>::v == 1 && C<int *, 3>::v == 0, "");',
    'template <class T, int N> struct C { static constexpr int v = 0; }; template <class T, int N> struct '
    'C<T *, N> { static constexpr int v = 1; }; template <class T> struct C<T *, 8> { static constexpr int '
    'v = 2; }; template <class T> struct C<T *, sizeof(T) * 2> { static constexpr int v = 3; }; '
    'static_assert(C<int *, 3>::v == 1 && C<char *, 8>::v == 2 && C<char *, 2>::v == 3, "");',
    'template <class T, int N> struct A {}; template <class T> struct C { static constexpr int v = 0; }; '
    'template <class T> struct C<A<T, sizeof(T)>> { static constexpr int v = 1; }; static_assert(C<A<int, '
    '4>>::v == 1 && C<A<int, 5>>::v == 0, "");',
    'template <class T, int N> struct A {}; template <class T> struct C { static constexpr int v = 0; }; '
    'template <class T, int N> struct C<A<T, N>> { static constexpr int v = 2; }; template <class T> '
    'struct C<A<T, sizeof(T)>> { static constexpr int v = 1; }; static_assert(C<A<int, 4>>::v == 1 && '
    'C<A<int, 5>>::v == 2, "");',
    'template <int A, int B, int C> struct S { static constexpr int v = 0; }; template <int A, int B> '
    'struct S<A, B, A + B> { static constexpr int v = 1; }; template <int A> struct S<A, A, A + A> { '
    'static constexpr int v = 2; }; static_assert(S<1, 2, 3>::v == 1 && S<1, 2, 4>::v == 0, "");',
    'template <int A, int B, int C> struct S { static constexpr int v = 0; }; template <int A, int B> '
    'struct S<A, B, A + B> { static constexpr int v = 1; }; template <int A> struct S<A, A, A + A> { '
    'static constexpr int v = 2; }; static_assert(S<2, 2, 4>::v == 2, "");',
    'template <int A, int B, int C> struct S { static constexpr int v = 0; }; template <int A, int B> '
    'struct S<A, B, A + B> { static constexpr int v = 1; }; template <int A, int B> struct S<B, A, B + A> '
    '{ static constexpr int v = 2; };',
    'template <int N, class... T> struct S { static constexpr int v = 0; }; template <class U, class... T> '
    'struct S<sizeof...(T) + 1, U, T...> { static constexpr int v = 1; }; static_assert(S<3, int, int, '
    'int>::v == 1 && S<2, int, int, int>::v == 0, "");',
    'template <int N, class... T> struct S { static constexpr int v = 0; }; template <class... T> struct '
    'S<sizeof...(T), T...> { static constexpr int v = 1; }; static_assert(S<3, int, int, int>::v == 1 && '
    'S<2, int, int, int>::v == 0 && S<0>::v == 1, "");',
    'template <class T, bool = (sizeof(T) > 4)> struct S { static constexpr int v = 0; }; template <class '
    'T> struct S<T, (sizeof(T) > 8)> { static constexpr int v = 1; }; struct B { char a[20]; }; '
    'static_assert(S<int>::v == 1 && S<B>::v == 1 && S<long>::v == 0, "");',
    'template <class T, T v> struct K {}; template <class T, class V> struct S { static constexpr int v = '
    '0; }; template <class T> struct S<T, K<T, T(1) + 1>> { static constexpr int v = 1; }; '
    'static_assert(S<int, K<int, 2>>::v == 1 && S<int, K<int, 3>>::v == 0 && S<long, K<long, 2>>::v == 1, "");',
    'template <class T> T mn(T a, T b) { return b < a ? b : a; } int f(int a = mn(1, 2)) { return a; } int '
    'g() { return f(); }',
    'template <class T> const T &mn(const T &a, const T &b) { return b < a ? b : a; } unsigned n(); int '
    'f(unsigned long a = mn(16u, n())) { return a; } int g() { return f() + f(); }',
    'template <class T> const T &mn(const T &a, const T &b) { return b < a ? b : a; } unsigned n(); struct '
    'S { int v; explicit S(int a, unsigned long b = mn(16u, n())) : v(a + b) {} }; int g() { S s(1); '
    'return s.v; }',
    'template <class T> const T &mn(const T &a, const T &b) { return b < a ? b : a; } unsigned n(); '
    'template <class X> struct S { int v; explicit S(int a, unsigned long b = mn(16u, n())) : v(a + b) {} '
    '}; int g() { S<int> s(1); return s.v; }',
    'template <class T> const T &mn(const T &a, const T &b) { return b < a ? b : a; } template <class X> '
    'struct S { int v; explicit S(int a, unsigned long b = mn(sizeof(X), 7ul)) : v(a + b) {} }; int g() { '
    'S<int> s(1); return s.v; }',
    'template <class T> T mn(T a) { return a; } template <class X> int f(X a, int b = mn(sizeof(X))) { '
    "return a + b; } int g() { return f(1) + f('a'); }",
    'template <class T> T mn(T a) { return a; } struct S { int f(int a = mn(3), int b = mn<long>(4)) { '
    'return a + b; } }; int g() { S s; return s.f() + s.f(1); }',
    'template <class T> struct K { static T mk(T a) { return a; } template <class U> static U mu(U a) { '
    'return a; } }; struct S { int f(int a = K<int>::mk(3), int b = K<int>::mu(4L)) { return a + b; } }; '
    'int g() { S s; return s.f() + s.f(1); }',
    'template <class T> constexpr T mn(T a) { return a; } int f(int a = mn(3)) { return a; } constexpr int '
    'h(int a = mn(3)) { return a; } static_assert(h() == 3, ""); int g() { return f(); }',
    'template <class T> T mn(T a) { return a; } struct B { int v; B(int a = mn(3)) : v(a) {} }; struct D : '
    'B { D() {} }; B gb; int g() { D d; return d.v; }',
    'template <class T> T mn(T a) { return a; } template <class T> struct Q { int m(T a = mn(T(3))) { '
    'return a; } }; template <class U> int h(U u) { Q<U> q; return q.m(); } int g() { return h(1) + h(2L); }',
    'template <class T> auto mk(T a) { return [a](T b) { return a + b; }; } int f(int a = mk(3)(4)) { '
    'return a; } int g() { return f(); }',
    'int f(int a = [] { return 3; }()) { return a; } int g() { return f() + f(); }',
    '#include <algorithm>\nint f(int a = std::max(3, 4)) { return a; } int g() { return f(); }',
    '#include <algorithm>\nint f(const int &a = std::max(3, 4)) { return a; } int g() { return f(); }',
    'template <class T> const T &mn(const T &a, const T &b) { return b < a ? b : a; } int f(const int &a = '
    'mn(3, 4)) { return a; } int g() { return f(); }',
    'template <class T> struct V { T *b, *e; T *begin() { return b; } T *end() { return e; } const T '
    '*begin() const { return b; } const T *end() const { return e; } }; struct M { int n; }; struct S { '
    'V<M> v; int f() const { return [&, this]() { int s = 0; for (const auto &m : v) s += m.n; return s; '
    '}(); } };',
    'struct M { int n; }; struct S { M v[3]; int f() const { return [&, this]() { int s = 0; for (const '
    'auto &m : v) s += m.n; return s; }(); } };',
    'struct M { int n; }; struct S { M v[3]; int f() const { int s = 0; for (const auto &m : v) s += m.n; '
    'return s; } };',
    'struct M { int n; }; struct S { M v[3]; int f() const { int s = 0; for (auto &m : v) s += m.n; return '
    's; } };',
    'struct M { int n; }; struct S { M v[3]; int f() { return [&]() { int s = 0; for (auto &m : v) s += '
    'm.n; return s; }(); } };',
    'typedef const int &R; int f(int a) { return R(a) + R(3); }',
    'struct S { int v; S(int); }; typedef const S &R; int f(S &a) { return R(a).v; } int g(S &a) { typedef '
    'S &Q; Q(a).v = 3; return Q(a).v; }',
    'template <class T> const T &id(const T &a) { using U = const T &; return U(a); } int f(int a) { '
    "return id(a) + id('c'); }",
    'typedef int &&R; int f(int a) { int &&r = R(a); return r; }',
    'struct B {}; struct D : B { int v; }; typedef B &Q; typedef D &P; int f(D &d) { return P(Q(d)).v; }',
    '#include <utility>\n'
    'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = delete; M(M &&) = default; ~M() {} }; '
    'struct W { M m; W(M a, int) : m(std::move(a)) {} }; int f(M &m) { W w(std::move(m), 3); return w.m.k; }',
    '#include <utility>\n'
    'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = delete; M(M &&) = default; }; struct W { '
    'M m; W(M a, int) : m(std::move(a)) {} }; int f(M &m) { W w(std::move(m), 3); return w.m.k; }',
    '#include <utility>\n'
    'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = delete; M(M &&) = default; }; struct W { '
    'M m; W(M a, int) : m(std::move(a)) {} }; W f(M &m) { return W(std::move(m), 3); }',
    '#include <utility>\n'
    'template <class P, class F> struct M { P p; F f; M(P &&a, F &&b) : p(std::forward<P>(a)), '
    'f(std::forward<F>(b)) {} M(const M &) = delete; M(M &&) = default; }; template <class P, class F, '
    'class G> struct M<M<P, F>, G> { P p; F f; G g; M(M<P, F> m, G &&b) : p(std::move(m.p)), '
    'f(std::move(m.f)), g(std::forward<G>(b)) {} M(const M &) = delete; M(M &&) = default; }; template '
    '<class P> auto w(P &&p) { return M(std::forward<P>(p), [](int r) { return r; }); } int f() { return '
    'w(M([] { return 3; }, [] { return 4; })).g(5); }',
    '#include <utility>\n'
    'template <class P, class F> struct M { P p; F f; M(P &&a, F &&b) : p(std::forward<P>(a)), '
    'f(std::forward<F>(b)) {} M(const M &) = delete; M(M &&) = default; }; template <class P> auto w(P '
    '&&p) { return M(std::forward<P>(p), [](int r) { return r; }); } int f() { return w(M([] { return 3; '
    '}, [] { return 4; })).f(5); }',
    '#include <utility>\n'
    'template <class P, class F> struct M { P p; F f; M(P &&a, F &&b) : p(std::forward<P>(a)), '
    'f(std::forward<F>(b)) {} M(const M &) = delete; M(M &&) = default; }; template <class P, class F, '
    'class G> struct M<M<P, F>, G> { P p; F f; G g; M(M<P, F> m, G &&b) : p(std::move(m.p)), '
    'f(std::move(m.f)), g(std::forward<G>(b)) {} M(const M &) = delete; M(M &&) = default; }; int f() { '
    "auto g = [](int r) { return r; }; using Q = M<int, char>; Q q(3, 'c'); M<Q, decltype(g)> "
    'm(std::move(q), std::move(g)); return m.g(5); }',
    '#include <utility>\n'
    'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = delete; M(M &&) = default; }; int h(M a) '
    '{ return a.k; } int f(M &m) { return h(std::move(m)); }',
    '#include <utility>\n'
    'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = delete; M(M &&) = default; }; struct W { '
    'int k; W(M a, int) : k(a.k) {} }; int f(M &m) { W w(M(3), 3); return w.k; }',
    '#include <utility>\n'
    'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = delete; M(M &&) = default; }; struct W { '
    'int h(M a) { return a.k; } }; int f(M &m, W w) { return w.h(std::move(m)); }',
    '#include <utility>\n'
    'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = delete; M(M &&) = default; }; int f(M '
    '&m, int (*h)(M)) { return h(std::move(m)); }',
    '#include <utility>\n'
    'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = delete; M(M &&) = default; }; struct W { '
    'int operator+(M a) { return a.k; } }; int f(M &m, W w) { return w + std::move(m); }',
    '#include <utility>\n'
    'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = delete; M(M &&) = default; }; M g(M &m) '
    '{ return std::move(m); }',
    '#include <utility>\n'
    'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = delete; M(M &&) = default; }; struct D : '
    'M { using M::M; }; struct W { int k; W(M a, int) : k(a.k) {} }; int f(D &m) { W w(std::move(m), 3); '
    'return w.k; }',
    '#include <utility>\n'
    'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = default; M(M &&) = delete; }; struct W { '
    'int k; W(M a, int) : k(a.k) {} }; int f(M &m) { W w(m, 3); return w.k; }',
    '#include <utility>\n'
    'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = delete; M(M &&) = default; }; struct W { '
    'M m; explicit W(M a) : m(std::move(a)) {} }; W *f(M &m) { return new W(std::move(m)); }',
    'struct A { int n; A(const char *p); A(int); int get() const; }; int f() { return static_cast<const A '
    '&>("a").get(); }',
    'struct A { int n; A(const char *p); A(int); int get() const; }; int f(const char (&s)[2]) { return '
    'static_cast<const A &>(s).get(); }',
    'struct A { int n; A(const char *p); A(int); int get() const; }; template <class T> int f(const T &s) '
    '{ return static_cast<const A &>(s).get(); } int g() { return f("a") + f(3); }',
    'struct A { int n; A(const char *p); A(int); A(const A &) = delete; ~A(); int get() const; }; template '
    '<class T> int f(const T &s) { return static_cast<const A &>(s).get(); } int g(const A &a) { return '
    'f("a") + f(3) + f(a); }',
    'struct A { int n; A(const char *p); A(int); A(const A &) = delete; ~A(); int get() const; }; int '
    'h(int, int, int); template <class... T> int f(const T &... s) { return h(static_cast<const A '
    '&>(s).get()...); } int g(const A &a) { return f("a", 3, a); }',
    'struct A { int n; A(const char *p); A(int); A(const A &) = delete; ~A(); int get() const; }; int f() '
    '{ return ((const A &)"a").get(); }',
    'struct A { int n; A(const char *p); }; int f() { return static_cast<A &&>("a").n; }',
    'struct A { int n; A(int (*)()); }; int k(); int f() { return static_cast<const A &>(k).n; }',
    'struct A { int n; template <int N> A(const char (&)[N]) : n(N) {} }; int f() { return '
    'static_cast<const A &>("abc").n; }',
    'int f() { return static_cast<const char *const &>("abc")[1]; }',
    'int f() { return static_cast<const int &>(5); }',
    'int f(long x) { return static_cast<const int &>(x) + static_cast<int &&>(x); }',
    'struct B { int b : 5; }; int f(B &x) { return static_cast<const int &>(x.b); }',
    'struct A { int n; }; struct D : A { ~D(); }; D g(); int f() { return static_cast<const A &>(g()).n + '
    'static_cast<A &&>(g()).n; }',
    'struct A { int n; }; A g(); int f() { return static_cast<A &&>(g()).n + ((A &&)g()).n + ((const A '
    '&)g()).n; }',
    'float f(int x) { return (const float &)x; }',
    'float f(int x) { return (float &)x; }',
    'struct A { int n; }; int f(int x) { return ((const A &)x).n; }',
    'struct A { int n; }; int f(int x) { return ((A &&)x).n; }',
    'typedef const int &R; int f() { return R(3); }',
    'struct S { template <class T> S(const T &); }; struct U {}; void g(const S &); void f(U u) { '
    'g(static_cast<const S &>(u)); }',
    'struct E { int a; }; struct R { operator E() const; }; int g() { E e[2] = {R(), {3}}; return e[1].a; }',
    'struct E { int a; }; struct R { operator E() const; }; struct W { E e; int k; }; int g() { W w = '
    '{R(), 3}; return w.k; }',
    'struct E { int a; }; struct R { operator E() const; }; R f(); struct W { E e; int k; }; int g() { W w '
    '= {f(), 3}; return w.k; }',
    'struct E { int a; }; struct R { R(int); operator E() const; }; struct W { E e; int k; }; int g() { W '
    'w = {R(4), 3}; return w.k; }',
    'struct E { int a; }; struct R { R(int); ~R(); operator E() const; }; struct W { E e; int k; }; int '
    'g(const R &r) { W w = {r, 3}; return w.k; }',
    'struct E { int a; }; struct R { operator E() const; }; void f(E); void g() { f(R()); }',
    'struct E { int a; }; struct R { operator E() const; }; E g() { return R(); }',
    'struct E { int a; }; struct R { R(int); ~R(); operator E() const; }; int g(R r) { E e[2] = {r, {3}}; '
    'return e[1].a; }',
    '#include <map>\nint f() { const std::map<int, int> m{{1, 2}}; return m.size(); }',
    '#include <map>\nint f() { std::map<int, int> m({{1, 2}}); return m.size(); }',
    '#include <map>\nint f() { std::map<int, int> m = {{1, 2}}; return m.size(); }',
    '#include <map>\nint f() { std::map<int, int> m{{1, 2}, {3, 4}}; return m.size(); }',
    '#include <map>\nint f() { std::initializer_list<std::pair<const int, int>> m{{1, 2}}; return m.size(); }',
    '#include <initializer_list>\n'
    'struct P { int a, b; P(int x, int y) : a(x), b(y) {} }; struct M { M(std::initializer_list<P>) {} '
    'M(const M &) {} M(int, int) {} }; int f() { M m{{1, 2}}; return 0; }',
    '#include <initializer_list>\n'
    'struct P { int a, b; P(int x, int y) : a(x), b(y) {} }; struct M { M(std::initializer_list<P>) {} '
    'M(const M &) {} template <class T> M(T, T) { static_assert(sizeof(T) == 0); } }; int f() { M m{{1, '
    '2}}; return 0; }',
    '#include <initializer_list>\n'
    'struct P { int a, b; P(int x, int y) : a(x), b(y) {} }; template <class K> struct M { '
    'M(std::initializer_list<P>) {} M(const M &) {} M(M &&) {} template <class T> M(T, T) { '
    'static_assert(sizeof(T) == 0); } }; int f() { M<int> m{{1, 2}}; return 0; }',
    '#include <initializer_list>\n'
    'struct P { int a, b; template <class U, class V> P(U &&x, V &&y) : a(x), b(y) {} P(const int &x, '
    'const int &y) : a(x), b(y) {} }; template <class K> struct M { M(std::initializer_list<P>) {} M(const '
    'M &) {} M(M &&) {} template <class T> M(T, T) { static_assert(sizeof(T) == 0); } }; int f() { M<int> '
    'm{{1, 2}}; return 0; }',
    '#include <map>\n'
    'struct K { std::map<int, int> m; K() : m{{1, 2}} {} K(int) : m({{1, 2}}) {} }; int f() { K k; return '
    'k.m.size(); }',
    '#include <map>\nstruct K { std::map<int, int> m{{1, 2}}; }; int f() { K k; return k.m.size(); }',
    '#include <map>\nint f() { std::map<int, int> *m = new std::map<int, int>{{1, 2}}; return m->size(); }',
    '#include <map>\nint f() { return std::map<int, int>{{1, 2}}.size(); }',
    '#include <map>\nint g(const std::map<int, int> &m) { return m.size(); } int f() { return g({{1, 2}}); }',
    '#include <map>\nstd::map<int, int> m{{1, 2}}; int f() { return m.size(); }',
    '#include <map>\nstd::map<int, int> g() { return {{1, 2}}; } int f() { return g().size(); }',
    'struct E { int a; ~E(); }; struct R { R(int); ~R(); operator E() const; }; struct W { E e; int k; }; '
    'int g(const R &r) { W w = {r, 3}; return w.k; }',
    'struct E { int a; }; struct R { R(int); ~R(); operator E() const; }; E e[2] = {R(3), {3}}; int g() { '
    'return e[1].a; }',
)
INVALID = (
    ('struct A { int a, b; }; int g() { return A({1, 2}, 3).b; }',
     'cpp.no-viable-overload'),
    ('struct A { int a, b; }; int g() { return A({1, 2, 3}).b; }',
     'cpp.no-viable-overload'),
    ('struct A { int a, b; }; int g() { return A({1.5, 2}).b; }',
     'cpp.narrowing-conversion'),
    ('struct A { int a, b; A(const A &) = delete; A() = default; }; int g() { return A({1, 2}).b; }',
     'cpp.use-of-deleted-function'),
    ('struct A { int a, b; explicit A(int x, int y) : a(x), b(y) {} }; int g() { return A({1, 2}).b; }',
     'cpp.explicit-copy-list'),
    ('struct A { int a; A(int) = delete; }; int g() { return A({1}).a; }',
     'cpp.use-of-deleted-function'),
    ('struct L { int k; L(int, int); }; struct A { int a, b; A(int x, int y); A(L l); }; int g() { return '
     'A({1, 2}).b; }',
     'cpp.ambiguous-overload'),
    ('struct A { int a, b; A(int x, int y); }; int g() { return A({}).b; }',
     'cpp.no-viable-overload'),
    ('struct A { int v[2][2]; int w; }; int g() { return A({1, 2, 3, 4, 5, 6}).w; }',
     'cpp.no-viable-overload'),
    ('struct A { int v[2]; int w; }; int g() { return A({{1, 2, 3}, 5}).w; }',
     'cpp.no-viable-overload'),
    ('struct A { char s[4]; int w; }; int g() { return A({"abcd", 5}).w; }',
     'cpp.no-viable-overload'),
    ('struct P { int x, y; }; struct A { P p; int z; }; int f(A a) { return a.z; } int g() { return f({1, '
     '2, 3, 4}); }',
     'cpp.no-viable-overload'),
    ('struct A { int a, b; A(int x, int y); A(A &&) = delete; }; int g() { return A({1, 2}).b; }',
     'cpp.use-of-deleted-function'),
    ('struct A { int a, b; A(int x, int y); private: A(A &&); }; int g() { return A({1, 2}).b; }',
     'cpp.member-access'),
    ('struct M { M(int); M(M &&) = delete; }; struct A { M m; int b; }; int g() { return A({1, 2}).b; }',
     'cpp.use-of-deleted-function'),
    ('template <unsigned N> struct I {}; template <int N, class T> struct S { static constexpr int v = 0; '
     '}; template <int N> struct S<N, I<N>> { static constexpr int v = 1; }; static_assert(S<3, I<3>>::v '
     '== 1 && S<4, I<3>>::v == 0, "");',
     'cpp.static-assertion-failed'),
    ('typedef int &R; int f() { return R(3); }',
     'cpp.invalid-reference-binding'),
    ('typedef int &R; int f() { return R(); }',
     'cpp.invalid-reference-binding'),
    ('#include <utility>\n'
     'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = delete; M(M &&) = default; }; int h(M '
     'a) { return a.k; } int f(M &m) { return h(m); }',
     'cpp.use-of-deleted-function'),
    ('#include <utility>\n'
     'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = delete; M(M &&) = default; }; struct W '
     '{ int k; W(M a, int) : k(a.k) {} }; int f(M &m) { W w(m, 3); return w.k; }',
     'cpp.use-of-deleted-function'),
    ('#include <utility>\n'
     'struct M { int k; explicit M(int a) : k(a) {} M(const M &) = default; M(M &&) = delete; }; struct W '
     '{ int k; W(M a, int) : k(a.k) {} }; int f(M &m) { W w(std::move(m), 3); return w.k; }',
     'cpp.use-of-deleted-function'),
    ('struct A { int n; A(const char *p); }; int f() { return static_cast<A &>("a").n; }',
     'cpp.invalid-reference-binding'),
    ('struct A { int n; explicit A(const char *p); }; int f() { return static_cast<const A &>("a").n; }',
     'cpp.invalid-reference-binding'),
    ('struct B { int b : 5; }; int f(B &x) { return static_cast<int &>(x.b); }',
     'cpp.invalid-reference-binding'),
    ('struct A { int n; }; A g(); int f() { return static_cast<A &>(g()).n; }',
     'cpp.invalid-reference-binding'),
    ('int f(int x) { return static_cast<long &>(x); }',
     'cpp.invalid-reference-binding'),
    ('struct A { int n; }; int f() { return ((const A &)3).n; }',
     'cpp.invalid-reference-binding'),
    ('struct N { int how; N(const N &o) : how(o.how + 100) {} N(int a, int b) : how(a * 10 + b) {} }; int '
     'f() { N n{{1, 2}}; return n.how; }',
     'cpp.no-viable-overload'),
)
GAPS = (
    ('template <class T, class V> struct C { static constexpr int v = 0; }; template <class T> struct C<T, '
     'void(char (*)[sizeof(T)])> { static constexpr int v = 1; }; static_assert(C<int, void(char '
     '(*)[4])>::v == 1 && C<int, void(char (*)[3])>::v == 0, "");',
     'cpp.unsupported.array-templates'),
    ('template <int N> struct I {}; template <class V> struct C { static constexpr int v = 0; }; template '
     '<int N> struct C<I<N + 1>> { static constexpr int v = 1; };',
     'cpp.unsupported.class-templates'),
    ('template <class T, int N> struct C { static constexpr int v = 0; }; template <class T> struct C<T, '
     'sizeof(T)> { static constexpr int v = 1; }; template <class T> struct C<T *, sizeof(T *)> { static '
     'constexpr int v = 2; }; static_assert(C<int *, 8>::v == 2, "");',
     'cpp.unsupported.class-templates'),
    ('template <class T, int N> struct C { static constexpr int v = 0; }; template <class T> struct C<T *, '
     '8> { static constexpr int v = 2; }; template <class T> struct C<T *, sizeof(T) * 2> { static '
     'constexpr int v = 3; }; static_assert(C<int *, 8>::v == 3, "");',
     'cpp.unsupported.class-templates'),
    ('typedef int &R; int f(int a) { return R{a}; } int g(const int &a) { R(a) = 3; return a; }',
     'cpp.unsupported.references'),
    ('typedef int &R; int f(int a) { return R(a, 3); }',
     'cpp.unsupported.syntax'),
    ('typedef const int &R; int f() { return R{3}; }',
     'cpp.unsupported.references'),
    ('struct E { int a; }; struct R { R(int); ~R(); operator E() const; }; struct W { E e; int k; }; int '
     'g() { W w = {R(4), 3}; return w.k; }',
     'cpp.unsupported.class-temporaries'),
    ('struct E { int a; }; struct R { R(int); ~R(); operator E() const; }; int g() { E e[2] = {R(3), {3}}; '
     'return e[1].a; }',
     'cpp.unsupported.class-temporaries'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected


def test_valid_forms_are_accepted():
    refused = []
    for source in VALID:
        try:
            parse(source)
        except CppDiagnostic as error:
            refused.append((str(error), source))
    assert not refused


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_accepts_the_same_forms(tmp_path):
    forms = [(str(index) + '.cpp', source) for index, source in enumerate(VALID)]
    rejected, message = reference_rejects(forms, tmp_path)
    assert not rejected, message


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code


@pytest.mark.parametrize('source,code', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, code, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code
