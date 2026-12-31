"""Declarators with parentheses, unnamed parameters and classes defined in the same declaration.

N4659 [dcl.meaning], [dcl.name], [dcl.type.elab], [class.mem]/19-22.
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
    ('only-an-ellipsis', 9413405, r'''
struct Helper {
  static void sink(...) {}
  struct NAT {
    int v;
  };
  template <class K>
  static auto get(int) -> decltype(K()()) {
    return K()();
  }
  template <class K>
  static NAT get(...) {
    return {40};
  }
  int any(...) const { return 3; }
  template <class K>
  static decltype(nullptr) doit() {
    sink(1, 2.5, "x");
    return nullptr;
  }
};
template <class T>
struct Box {
  static int count(...) { return 9; }
  template <class U>
  static int count(U *, typename U::type * = nullptr) {
    return 4;
  }
};
struct F {
  int operator()() const { return 5; }
  using type = int;
};
int cpp_test_entry() {
  F f;
  int x = 0;
  return Helper::get<F>(0) + Helper::get<int *>(0).v * 10 + Helper().any(1, 'c') * 1000 +
         (Helper::doit<int>() == nullptr) * 10000 + Box<int>::count(&f) * 100000 + Box<int>::count(&x) * 1000000;
}
'''),
    ('parenthesized-name', 6543, r'''
struct Plain {
  static int(low)(int a) { return a; }
  int(high)(int b) const { return b * 2; }
  int (*pick(int c))(int) { return c ? &twice : nullptr; }
  static int twice(int d) { return d * 2; }
};
int(free_one)(int a) { return a + 1; }
int cpp_test_entry() { return Plain::low(3) + Plain().high(2) * 10 + free_one(4) * 100 + Plain().pick(1)(3) * 1000; }
'''),
    ('parenthesized-names-in-classes', 11523, r'''
struct Plain {
  static constexpr int(low)(int a) noexcept { return a; }
  int(high)(int b) const noexcept;
  int v = 1;
};
int(Plain::high)(int b) const noexcept { return b * v; }
int(free_one)(int a) noexcept { return a + 1; }
int cpp_test_entry() {
  return Plain::low(3) + Plain().high(2) * 10 + free_one(4) * 100 + noexcept(free_one(1)) * 1000 +
         noexcept(Plain::low(1)) * 10000;
}
'''),
    ('parenthesized-template-names', 853764, r'''
template <class T>
T(one)(T a) {
  return a + 1;
}
template <class T>
T *(two)(T * a) {
  return a + 1;
}
template <class T>
struct Lim {
  static constexpr T(max)() noexcept { return T(7); }
  static T(add)(T a, T b) { return a + b; }
  T(get)() const { return T(5); }
  template <class U>
  U(conv)(U u) const {
    return u * 2;
  }
};
int cpp_test_entry() {
  int a[2] = {4, 6};
  return one(3) + *two(a) * 10 + Lim<int>::max() * 100 + (Lim<int>::add)(1, 2) * 1000 + Lim<int>().get() * 10000 +
         Lim<int>().conv(4L) * 100000;
}
'''),
    ('trailing-results', 6543299, r'''
template <class T>
class civil {
  int y_ = 0;

 public:
  constexpr civil() = default;
  constexpr explicit civil(int y) : y_(y) {}
  static constexpr auto(max)() -> civil { return civil(99); }
  static constexpr auto(min)() -> civil { return civil(1); }
  constexpr int year() const { return y_; }
  auto(next)() const -> civil<T> { return civil<T>(y_ + 1); }
};
struct Plain {
  static auto(low)(int a) -> int { return a; }
  int(high)(int b) { return b * 2; }
};
auto(free_one)(int a) -> int { return a + 1; }
template <class T>
auto(free_two)(T a) -> T {
  return a * 2;
}
int cpp_test_entry() {
  return (civil<int>::max)().year() + (civil<int>::min)().next().year() * 100 + (Plain::low)(3) * 1000 +
         Plain().high(2) * 10000 + free_one(4) * 100000 + (free_two)(3) * 1000000;
}
'''),
    ('unnamed-classes-with-declarators', 32387215, r'''
static const struct {
  unsigned char oid[9];
  unsigned char len;
  int nid;
} table[] = {{{0x2a, 0x86}, 8, 4}, {{0x2b}, 5, 64}};
static struct {
  int a, b;
} one = {1, 2}, *two = &one;
const struct {
  const char *name;
  int (*fn)(int);
} calls[2] = {{"x", nullptr}, {"yz", [](int v) { return v * 2; }}};
union {
  int i;
  float f;
} word;
int cpp_test_entry() {
  int total = 0;
  for (const auto &row : table) total += row.nid + row.len + row.oid[1];
  word.i = 3;
  two->b += 5;
  return total + one.b * 1000 + calls[1].fn(4) * 10000 + word.i * 100000 + int(sizeof(table)) * 1000000;
}
'''),
    ('default-values-of-unnamed-members', 401486138, r'''
#include <cstdint>
struct H {
  int before = 4;
  union {
    uint32_t sent = 7;
    uint32_t received;
  } extensions;
  struct {
    int a = 1, b;
    const char *n = "x";
  } plain, *link = nullptr;
  union {
    int lone;
    long wide = 9;
  };
  H() : link(&plain) { extensions.received += 1; }
  H(int v) : extensions{uint32_t(v)}, plain{v, v + 1} {}
  int sum() const { return before + int(extensions.sent) * 10 + plain.a * 1000 + int(wide) * 10000; }
};
struct K {
  union {
    int s = 3;
    int r;
  } u;
  struct {
    int q = 5;
    int fn() const { return q * 2; }
  } w;
  union {
    short p;
    char c = 1;
  } arr[2];
};
template <class T>
struct Tm {
  struct {
    T v = 6;
  } in;
};
int cpp_test_entry() {
  H h;
  H g(5);
  K k;
  K z = {};
  K y = {{8}, {9}};
  H copy = h;
  copy = g;
  return h.sum() + (g.extensions.sent + g.plain.b + (g.link == nullptr) + (h.link == &h.plain)) * 100000 +
         (k.u.r + k.w.fn() + z.u.s + y.u.s + y.w.q + k.arr[1].c + Tm<int>().in.v) * 10000000 + copy.sum();
}
'''),
    ('flexible-array-members', 117164, r'''
#include <atomic>
#include <cstdlib>
#include <new>
struct One {
  unsigned cond;
  unsigned action[];
};
struct State {
  bool match() const { return flag != 0; }
  int *inst;
  int n;
  unsigned flag;
  std::atomic<State *> next[];
};
int cpp_test_entry() {
  One *o = static_cast<One *>(malloc(sizeof(One) + 3 * sizeof(unsigned)));
  o->cond = 1;
  o->action[2] = 7;
  State *s = reinterpret_cast<State *>(malloc(sizeof(State) + 2 * sizeof(std::atomic<State *>)));
  s->flag = 1;
  new (s->next) std::atomic<State *>[ 2 ];
  s->next[1].store(s);
  int r = int(sizeof(One)) + int(sizeof(State)) * 10 + int(o->action[2]) * 1000 + (s->next[1].load() == s) * 10000 +
          s->match() * 100000;
  free(o);
  free(s);
  return r;
}
'''),
    ('flexible-arrays-in-templates', 105559435, r'''
#include <cstdlib>
#include <cstring>
#include <cstddef>
struct Item {
  short a;
  char b;
};
struct List {
  long head;
  unsigned char count;
  Item items[];
};
struct Holder {
  int before;
  List list;
};
struct Text {
  int size;
  char text[];
  Text &operator=(const Text &) = default;
};
template <class T>
struct Tail {
  int n;
  T data[];
  T &last() { return data[n - 1]; }
};
static Text fixed = {3};
int cpp_test_entry() {
  List *l = static_cast<List *>(malloc(sizeof(List) + 4 * sizeof(Item)));
  l->count = 4;
  for (int i = 0; i < l->count; i++) l->items[i] = {short(i * 3), 'a'};
  Text *t = static_cast<Text *>(malloc(sizeof(Text) + 6));
  t->size = 5;
  strcpy(t->text, "hello");
  Text copy = {0};
  copy = *t;
  Item *p = l->items;
  const char *q = t->text;
  Tail<double> *d = static_cast<Tail<double> *>(malloc(sizeof(Tail<double>) + 16));
  d->n = 2;
  d->data[1] = 2.5;
  int r = int(sizeof(List)) + int(sizeof(Text)) * 100 + p[3].a * 1000 + int(strlen(q)) * 10000 + copy.size * 100000 +
          int(d->last() * 2) * 1000000 + int(offsetof(List, items)) * 10000000 + fixed.size + int(alignof(List)) +
          int(sizeof(Tail<double>));
  free(l);
  free(t);
  free(d);
  return r;
}
'''),
    ('sizes-of-pointer-types', 88816264, r'''
struct C {
  int a;
  int f(int);
};
template <class T>
struct Box {
  T v;
};
template <class T>
int width() {
  return int(sizeof(T (*)(int))) + int(sizeof(Box<T>));
}
int cpp_test_entry() {
  return int(sizeof(int (*)(int))) + int(sizeof(int (*[3])(long))) * 10 + int(sizeof(int (C::*)(int))) * 1000 +
         int(sizeof(int C::*)) * 100000 + int(alignof(int (*)())) * 1000000 + int(sizeof(C(*)[4])) * 10000000 +
         width<double>();
}
'''),
    ('objects-defined-outside-their-namespace', 540923, r'''
namespace bssl {
extern unsigned armcap;
extern unsigned table[4];
unsigned get();
extern const int limit;
struct S {
  int a;
};
extern S s;
extern "C" {
extern int linked;
}
} // namespace bssl
__attribute__((visibility("hidden"))) unsigned bssl::armcap = 3;
unsigned bssl::table[4] = {1, 2};
const int bssl::limit = 9;
bssl::S bssl::s = {40};
int bssl::linked = 5;
unsigned bssl::get() { return armcap + table[1] * 10; }
int cpp_test_entry() { return bssl::get() + bssl::limit * 100 + bssl::s.a * 1000 + bssl::linked * 100000; }
'''),
    ('unnamed-member-pointer-parameters', 13, r'''
struct O {
  constexpr O(int O::*) noexcept : x(0) {}
  int x;
};
struct Q {
  Q(int (Q::*)(int), int) {}
  Q(long, int Q::*, int = 0);
};
Q::Q(long, int Q::*, int) {}
static int f(int O::*) { return 3; }
static int g(O o, int (*)(int), int O::* p) { return p != nullptr; }
int cpp_test_entry() {
  O o = 0;
  Q q(nullptr, 1);
  return f(&O::x) + g(o, nullptr, &O::x) * 10 + g(nullptr, nullptr, nullptr) * 100;
}
'''),
    ('inline-function-defined-outside', 154, r'''
extern "C" {
inline int wake(int a);
}
namespace a {
namespace b {
int plus(int x, int y);
struct T;
int use(T *);
} // namespace b
} // namespace a
inline int a::b::plus(int x, int y) { return x + y; }
struct a::b::T {
  int k;
};
inline int a::b::use(T *t) { return t->k; }
inline int wake(int a) { return a; }
int cpp_test_entry() {
  a::b::T t{4};
  return a::b::plus(2, 3) * 10 + a::b::use(&t) + wake(1) * 100;
}
'''),
    ('member-types-of-an-unnamed-class', 40115734, r'''
typedef enum { K_STRING, K_POINTER } kind_t;
typedef struct {
  kind_t type;
  char *key;
  union arg_value {
    char *string;
    int integer;
    struct arg_pointer {
      void *p;
      const int *vtable;
    } pointer;
  } value;
  enum mode { OFF, ON = 4 } state;
} arg_t;
typedef struct {
  struct inner {
    int a, b;
  } one, *many;
} outer_t;
static int total(const arg_t &a) { return a.type == K_POINTER ? *a.value.pointer.vtable + a.state : a.value.integer; }
int cpp_test_entry() {
  int table = 30;
  arg_t a = {K_POINTER, nullptr, {nullptr}, arg_t::ON};
  a.value.pointer.p = &a;
  a.value.pointer.vtable = &table;
  arg_t b = {};
  b.value.integer = 7;
  arg_t::arg_value v;
  v.integer = 5;
  outer_t o = {{1, 2}, &o.one};
  outer_t::inner i = {8, 9};
  return total(a) + total(b) * 100 + v.integer * 1000 + (o.many->b + i.b) * 10000 + int(sizeof(arg_t)) * 1000000;
}
'''),
    ('static-functions-of-an-object', 286142, r'''
#include <algorithm>
#include <vector>
template <class V>
struct Sparse {
  struct Iv {
    int index;
    V value;
  };
  static bool less(const Iv &a, const Iv &b) { return a.index < b.index; }
  std::vector<Iv> d;
  typename std::vector<Iv>::iterator begin() { return d.begin(); }
  typename std::vector<Iv>::iterator end() { return d.end(); }
};
struct P {
  static int twice(int a) { return a * 2; }
  int (*get() const)(int) { return twice; }
};
static int apply(int (*f)(int), int v) { return f(v); }
int cpp_test_entry() {
  Sparse<int> s;
  s.d.push_back({3, 1});
  s.d.push_back({1, 2});
  s.d.push_back({2, 4});
  std::sort(s.begin(), s.end(), s.less);
  P p, *q = &p;
  int (*g)(int) = p.twice;
  return s.d[0].value + s.d[1].value * 10 + s.d[2].value * 100 + apply(p.twice, 3) * 1000 +
         apply(q->twice, 4) * 10000 + g(1) * 100000;
}
'''),
    ('static-functions-of-temporaries', 145611132, r'''
struct P {
  static int twice(int a) { return a * 2; }
  static int thrice(int a) { return a * 3; }
  int v;

 protected:
  static int hidden(int a) { return a; }
  friend int use(P &);
};
int use(P &p) { return (true ? p.hidden : p.twice)(4); }
struct D : P {
  int (*own())(int) { return this->hidden; }
};
static int calls = 0;
static P pool[2];
static P *next() {
  calls++;
  return &pool[0];
}
static P &same() {
  calls += 10;
  return pool[1];
}
template <class F>
int run(F f, int a) {
  return f(a);
}
template <class T>
int pick(T t, int a) {
  int (*f)(int) = t.thrice;
  return f(a) + run(t.twice, a);
}
int cpp_test_entry() {
  int (*f)(int) = next()->twice;
  int (*g)(int) = same().thrice;
  P p;
  D d;
  const P *q = &p;
  return f(1) + g(1) * 10 + calls * 100 + (p.twice == &P::twice) * 10000 + (q->twice)(3) * 100000 +
         pick(p, 1) * 1000000 + use(p) * 10000000 + d.own()(1) * 100000000;
}
'''),
)
VALID = (
    'struct S { int v; }; char f(...); int f(int); static_assert(sizeof(f(S())) == 1 && sizeof(f(3)) == 4, "");',
    'struct S { int v; ~S(); }; char f(...); int f(int); S &s(); static_assert(sizeof(f(S())) == 1 && '
    'sizeof(f(s())) == 1, "");',
    'struct S { int v; }; int f(int, ...); int g(S &s) { return f(1, s, 2); }',
    'struct S { long a, b, c; }; int f(int, ...); int g(S &s) { return f(1, s, S{1, 2, 3}, 2); }',
    'struct B { int v; }; struct S : B { int w; }; int f(int, ...); int g(const S &s) { return f(1, s, 2); }',
    'struct S { int v; }; struct T { static char f(...); static int f(int); }; '
    'static_assert(sizeof(T::f(S())) == 1, "");',
    'template <class U> struct D { template <class T> static int t(decltype(T() + 1) *); template <class '
    'T> static char t(...); static constexpr bool v = sizeof(t<U>(0)) == 4; }; struct S {}; '
    'static_assert(D<int>::v && !D<S>::v, "");',
    'struct S { S(int); S(const S &) = delete; }; char f(...); S &s(); static_assert(sizeof(f(s())) == 1, "");',
    'struct S { int v; }; char f(...); template <class T> int g(T t) { return sizeof(f(t)) + '
    'sizeof(f(T())); } int h() { return g(S()) + g(3); }',
    'struct M { int a; int (*f)(int); }; namespace { extern const M m; } int g(int x) { return m.f(x) + '
    'm.a; } namespace { int h(int x) { return x; } const M m = {3, h}; }',
    'struct M { int a; }; namespace { extern M m; int f() { return m.a; } M m = {4}; } int g() { return '
    'f() + m.a; }',
    'struct M { int a; M(int); ~M(); }; namespace { extern M m; int f() { return m.a; } M m(4); } int g() '
    '{ return f() + m.a; }',
    'struct M { int a; }; namespace { extern M ms[2]; int f() { return ms[1].a; } M ms[2] = {{1}, {2}}; } '
    'int g() { return f(); }',
    'struct M { int a; }; namespace n { extern const M m; } int f() { return n::m.a; } namespace n { '
    'extern const M m = {5}; }',
    'struct M { int a; }; extern const M m; static int f() { return m.a; } const M m = {5};',
    'struct M { int a; }; namespace { namespace k { extern const M m; } } int f() { return k::m.a; } '
    'namespace { namespace k { const M m = {5}; } }',
    'struct M { int a; }; namespace { extern int m; } int f() { return m; } namespace { int m = 5; }',
    'namespace { struct M { int a; }; extern M m; } int f() { return m.a; } namespace { M m = {5}; }',
    'namespace { struct M; extern M m; M *p = &m; struct M { int a; }; M m = {5}; } int f() { return p->a; }',
    'namespace { struct M; extern M m; extern M m; } int f() { return 1; }',
    'struct M { int a; }; static M m; extern M m; int f() { return m.a; }',
    'struct E {}; struct R { R(int &, const char *); operator E() const; }; int x; E e = R(x, "f"); E g() '
    '{ return e; }',
    'struct E {}; struct R { R(int &, const char *); operator E() const; }; int x; E e(R(x, "f")); E g() { '
    'return e; }',
    'struct E { int a; }; struct R { R(int &, const char *); operator E() const; }; int x; E e = R(x, '
    '"f"); E g() { return e; }',
    'struct E { int a; }; struct R { R(int &, const char *); operator E() const; }; int x; E e(R(x, "f")); '
    'E g() { return e; }',
    'struct E { int a; }; E f(); E e = f(); E g() { return e; }',
    'struct E { int a; }; E f(); E e(f()); E g() { return e; }',
    'struct E { int a; }; E f(); E e{f()}; E g() { return e; }',
    'struct E { int a; }; E f(); static E e = f(); E g() { static E k = f(); static const E m = e; return '
    'e.a ? k : m; }',
    'struct E { int a; }; extern E f; E e = f; E g() { return e; }',
    'struct E { int a; }; struct D : E { int b; }; extern D f; E e = f; E g() { return e; }',
    'struct E { int a; }; struct R { constexpr operator E() const { return {4}; } }; E e = R(); const E h '
    '= R(); E g() { return h; }',
    'struct E { int a; }; constexpr E f() { return {4}; } E e = f(); const E h = f(); constexpr E i = f(); '
    'int g() { static_assert(i.a == 4, ""); return i.a; }',
    'struct E { int a; E(int); }; struct R { operator E() const; }; E e = R(); E g() { return e; }',
    'struct E {}; struct R { R(int &, const char *); operator E() const; }; namespace n { int x; E e = '
    '(R(x, "f"), R(x, "g")); }',
    'struct E {}; struct R { R(int &); R &&up(void (*)()) &&; operator E() const; ~R(); }; void cb(); '
    'namespace n { int x; E e = R(x).up(cb); }',
    'struct A { int a; A &&m() &&; const A &&n() const &&; int g() const; }; A f(); int h() { return '
    'f().m().a + f().n().g() + f().m().m().g(); } A k() { return f().m(); }',
    'struct A { int a; ~A(); A(const A &); A &&m() &&; const A &&n() const &&; int g() const; }; A f(); '
    'int h() { return f().m().a + f().n().g() + f().m().m().g(); } A k() { return f().m(); }',
    '#include <atomic>\nstruct P{int a,b;};int f(std::atomic<P> *p){return p->load().a;}',
    'template <class T, class = void> const bool constexpr k = false; static_assert(!k<int>, "");',
    'bool constexpr a = true; static_assert(a, "");',
    'const bool constexpr a = true; static_assert(a, "");',
    'int static constexpr a = 3; static_assert(a == 3, "");',
    'int static f() { return 1; } int inline g() { return 2; } int constexpr h() { return 3; } int main() '
    '{ int const static x = 3; int static constexpr y = 4; return f() + g() + h() + x + y; }',
    'struct S { int static constexpr v = 3; bool constexpr f() const { return true; } int static g() { '
    'return 1; } int mutable m; int virtual vf() { return 1; } int inline i() { return 1; } }; '
    'static_assert(S::v == 3, "");',
    'int typedef I; I x; int extern e; unsigned constexpr long z = 3; static_assert(sizeof(z) == 8, "");',
    'template <class T> T constexpr f(T a) { return a; } static_assert(f(3) == 3, ""); template <class T> '
    'T inline g(T a) { return a; } int h() { return g(3); }',
    'template <class T> struct C { T static constexpr v = 3; T static f() { return 1; } T constexpr g() '
    'const { return 2; } T mutable m; }; static_assert(C<int>::v == 3, ""); int g() { return C<int>::f() '
    '+ C<int>().g(); }',
    'int thread_local t; int g() { return t; }',
    'struct E { int a; }; struct R { operator E() const; }; E e[2] = {R(), {3}}; E g() { return e[1]; }',
)
INVALID = (
    ('namespace { struct M { int a; }; extern M m; extern const M m; } int f() { return 1; }',
     'cpp.conflicting-object-type'),
    ('struct E {}; struct R { R(int &, const char *); operator E() const; }; int x; E e{R(x, "f")}; E g() '
     '{ return e; }',
     'cpp.too-many-initializers'),
    ('#include <atomic>\nstruct P{P(const P &); int a;};int f(std::atomic<P> *p){return p->load().a;}',
     'cpp.static-assertion-failed'),
)
GAPS = (
    ('struct S { int v; } constexpr s = {3}; static_assert(s.v == 3, "");',
     'cpp.unsupported.syntax'),
    ('struct S { int v; ~S(); }; char f(...); int g(S &s) { return f(s); }',
     'cpp.unsupported.variadic-argument'),
    ('struct S { int v; S(const S &); }; char f(...); int g(S &s) { return f(s); }',
     'cpp.unsupported.variadic-argument'),
    ('struct S {}; int f(int, ...); int g(S &s) { return f(1, s, 2); }',
     'cpp.unsupported.variadic-argument'),
    ('struct M { int a; }; namespace { extern const M m; } const M *f() { return &m; } namespace { '
     'constexpr M m = {5}; }',
     'cpp.unsupported.inline-variables'),
    ('struct E { int a; }; struct R {}; E e = R();',
     'cpp.unsupported.class-initialization'),
    ('struct E { int a; }; struct R { explicit operator E() const; }; E e = R();',
     'cpp.unsupported.class-initialization'),
    ('struct E { int a; }; struct R { explicit operator E() const; }; E e(R()); E h((R()));',
     'cpp.unsupported.syntax'),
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
