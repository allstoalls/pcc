"""Pointers to virtual functions, virtual operators, deduced results of members and calls through conversions.

N4659 [expr.mptr.oper], [over.call.object], [over.surrogate], [dcl.spec.auto]/9, [class.conv.fct].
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
    ('g52-0', 7, r'''
#include <type_traits>
#include <utility>
template <class H, class T>
auto pr(H h, const T &t) -> std::enable_if_t<std::is_same<H, decltype(Hv(std::move(h), t))>::value, H>;
template <class T, class = void>
struct Is : std::false_type {};
template <class T>
struct Is<T, std::void_t<decltype(pr(3, std::declval<const T &>()))>> : std::true_type {};
struct L {
  struct K {
    int a;
    template <class H>
    friend H Hv(H h, const K &k) {
      return h + k.a;
    }
  };
};
struct M {
 private:
  struct K {
    int a;
    template <class H>
    friend H Hv(H h, const K &k) {
      return h + k.a;
    }
  };

 public:
  static int f() { return Is<K>::value; }
};
struct N {
  struct K {
    int a;
    template <class H>
    friend H Hv(H h, const K &k) {
      return h + k.a;
    }
  };
  static constexpr bool v = Is<K>::value;
};
int cpp_test_entry() { return Is<L::K>::value + 2 * M::f() + 4 * N::v; }
'''),
    ('g52-1', 7, r'''
#include <type_traits>
#include <utility>
template <class T, class = void>
struct Is : std::false_type {};
template <class T>
struct Is<T, std::void_t<decltype(Hv(3, std::declval<const T &>()))>> : std::true_type {};
struct L {
  struct K {
    int a;
    template <class H>
    friend H Hv(H h, const K &k) {
      return h + k.a;
    }
  };
};
struct M {
 private:
  struct K {
    int a;
    template <class H>
    friend H Hv(H h, const K &k) {
      return h + k.a;
    }
  };

 public:
  static int f() { return Is<K>::value; }
};
struct N {
  struct K {
    int a;
    template <class H>
    friend H Hv(H h, const K &k) {
      return h + k.a;
    }
  };
  static constexpr bool v = Is<K>::value;
};
int cpp_test_entry() { return Is<L::K>::value + 2 * M::f() + 4 * N::v; }
'''),
    ('g52-2', 7, r'''
#include <type_traits>
#include <utility>
template <class T, class = void>
struct Is : std::false_type {};
template <class T>
struct Is<T, std::void_t<decltype(Hv(3, std::declval<const T &>()))>> : std::true_type {};
struct L {
  struct K {
    int a;
    friend int Hv(int h, const K &k) { return h + k.a; }
  };
};
struct M {
 private:
  struct K {
    int a;
    friend int Hv(int h, const K &k) { return h + k.a; }
  };

 public:
  static int f() { return Is<K>::value; }
};
struct N {
  struct K {
    int a;
    friend int Hv(int h, const K &k) { return h + k.a; }
  };
  static constexpr bool v = Is<K>::value;
};
int cpp_test_entry() { return Is<L::K>::value + 2 * M::f() + 4 * N::v; }
'''),
    ('g52-3', 6, r'''
#include <type_traits>
#include <utility>
struct St {
  static St combine(St s, int v);
  template <class T>
  static St combine(St s, const T &v, int, int);
};
struct Pv {
  template <class H, class T>
  static auto Invoke(H state, const T &value)
      -> std::enable_if_t<std::is_same<H, decltype(Hv(std::move(state), value))>::value, H> {
    return Hv(std::move(state), value);
  }
};
template <class Hash, class T>
struct Probe : Hash {
 private:
  template <class H, class = decltype(H::Invoke(std::declval<St>(), std::declval<const T &>()))>
  static std::true_type Test(int);
  template <class U>
  static std::false_type Test(char);

 public:
  static constexpr bool value = decltype(Test<Hash>(0))::value;
};
struct M {
 private:
  struct K {
    int a;
    template <class H>
    friend H Hv(H h, const K &k) {
      return H::combine(std::move(h), k.a);
    }
  };

 public:
  static int f() { return Probe<Pv, K>::value; }
};
struct N {
  struct K {
    int a;
    template <class H>
    friend H Hv(H h, const K &k) {
      return H::combine(std::move(h), k.a);
    }
  };
  static constexpr bool v = Probe<Pv, K>::value;
};
int cpp_test_entry() { return 2 * M::f() + 4 * N::v; }
'''),
    ('g52-4', 492855, r'''
struct A {
  virtual A &operator=(const A &o) {
    v = o.v + 1;
    return *this;
  }
  virtual ~A() {}
  int v = 0;
};
struct B : A {
  int w = 5;
  B &operator=(const A &o) override {
    A::operator=(o);
    w = 9;
    return *this;
  }
};
struct C : B {
  C &operator=(const C &o) {
    B::operator=(static_cast<const A &>(o));
    this->A::operator=(o);
    return *this;
  }
};
struct D {
  B b;
  A a[2];
};
int cpp_test_entry() {
  B x, y;
  x.v = 3;
  y = x;
  A &r = y;
  r = x;
  C c, d;
  c.v = 1;
  d = c;
  D e, f;
  e.b.v = 7;
  e.a[1].v = 4;
  f = e;
  return y.v * 100000 + y.w * 10000 + d.v * 1000 + f.b.v * 100 + f.a[1].v * 10 + f.b.w;
}
'''),
    ('g52-5', 14281, r'''
struct O {
  struct I {
    int v;
    friend I operator+(I a, I b) { return I{a.v + b.v}; }
    friend bool operator==(const I &a, const O &b);
    friend O mk(I i, O o);
    template <class T>
    friend T sm(I i, T t) {
      return (T)(i.v + t);
    }
    int two() const { return (*this + *this).v + sm(*this, 1); }
  };
  I i;
  int j;
  static int go(I x) { return (x + x).v + sm(x, 2); }
};
bool operator==(const O::I &a, const O &b) { return a.v == b.j; }
O mk(O::I i, O o) {
  o.i = i;
  return o;
}
int cpp_test_entry() {
  O o{{4}, 5};
  O p = mk(O::I{9}, o);
  return O::go(o.i) * 1000 + p.i.two() * 10 + (O::I{5} == o);
}
'''),
    ('g52-7', 111, r'''
template <class T>
struct Q {
  struct R {
    T v;
    friend bool operator<(const R &a, const R &b) { return a.v < b.v; }
    friend T get(R r) { return r.v; }
  };
  static constexpr bool ok = sizeof(get(R{})) == sizeof(T);
  R r;
  bool less(R o) { return r < o && get(o) > 0; }
};
int cpp_test_entry() {
  Q<int> q{{3}};
  return Q<int>::ok * 10 + q.less({4}) + Q<char>::ok * 100;
}
'''),
    ('g50-0', 8, r'''
struct L {
  struct P {
    virtual ~P() {}
    virtual int m() const = 0;
  };
  static P *make(int v);

 private:
  template <class T>
  class SP;
  int x;
};
template <class T>
class L::SP : public L::P {
 public:
  SP(T v) : v_(v) {}
  int m() const override { return (int)v_ + 1; }
  static int t() { return 3; }

 private:
  T v_;
};
L::P *L::make(int v) { return new SP<long>(v + SP<int>::t()); }
int cpp_test_entry() {
  L::P *p = L::make(4);
  int r = p->m();
  delete p;
  return r;
}
'''),
    ('g50-1', 435, r'''
#include <atomic>
#include <memory>
template <class T>
struct Hook {
  T v;
  Hook<T> *next;
};
namespace {
template <class T>
std::atomic<Hook<T> *> hooks = nullptr;
}
template <class T>
void reg(T v) {
  auto *h = new Hook<T>{v, hooks<T>.load(std::memory_order_acquire)};
  while (!hooks<T>.compare_exchange_weak(h->next, h, std::memory_order_acq_rel)) {}
}
int cpp_test_entry() {
  reg(3);
  reg(4);
  reg(5L);
  int s = 0;
  for (auto *h = hooks<int>.load(); h; h = h->next) s = s * 10 + h->v;
  return s * 10 + (int)hooks<long>.load()->v;
}
'''),
    ('g50-2', 1471, r'''
#include <memory>
struct Pol {
  int k;
};
struct E {
  class N {
   public:
    explicit N(std::shared_ptr<E> l) : l_(l) {}
    template <class T>
    T *list() const {
      return static_cast<T *>(l_.get());
    }
    template <class T>
    T *policy() const {
      return l_->policy<T>();
    }
    template <class T>
    int two() const {
      return l_->template policy<T>()->k + (*l_).template policy<T>()->k;
    }

   private:
    std::shared_ptr<E> l_;
  };
  template <class T>
  T *policy() const {
    return static_cast<T *>(p);
  }
  void *p;
};
int cpp_test_entry() {
  Pol q{7};
  auto e = std::make_shared<E>();
  e->p = &q;
  E::N n(e);
  return n.policy<Pol>()->k * 10 + (n.list<E>() == e.get()) + n.two<Pol>() * 100;
}
'''),
    ('g50-3', 6, r'''
class C {
 protected:
  struct PC {
    int *p;
    ~PC() { *p += 5; }
  };
  PC *pc() { return q; }
  PC *q;
};
class F : public C {
 public:
  static void go(void *v) {
    auto *c = static_cast<F *>(v);
    PC *k = c->pc();
    if (k != nullptr) { k->~PC(); }
  }
  int run() {
    int n = 1;
    alignas(PC) char b[sizeof(PC)];
    q = reinterpret_cast<PC *>(b);
    q->p = &n;
    go(this);
    return n;
  }
};
int cpp_test_entry() {
  F f;
  return f.run();
}
'''),
    ('g50-4', 15265, r'''
struct I {
  virtual ~I() = default;
  virtual int size() const = 0;
  virtual int operator[](int i) const = 0;
  virtual int operator()(int a, int b) = 0;
  virtual I &operator+=(int k) = 0;
  virtual explicit operator bool() const { return true; }
  virtual int operator-() const { return -1; }
};
struct A : I {
  int s;
  A(int k) : s(k) {}
  int size() const override { return s; }
  int operator[](int i) const override { return i * s; }
  int operator()(int a, int b) override { return a * b + s; }
  I &operator+=(int k) override {
    s += k;
    return *this;
  }
  int operator-() const override { return -s; }
};
int go(I &i) {
  i += 2;
  return i[3] + i(4, 5) * 10 + i.size() * 1000 + (i ? 1 : 0) * 10000 + -i;
}
int cpp_test_entry() {
  A a(3);
  return go(a) + a[1];
}
'''),
    ('g50-5', 130, r'''
#include <string>
#include <vector>
struct R {
  struct G {
    G(int k);
    int v;
  };
  struct H;
};
R::G::G(int k) {
  struct W {
    std::string key;
    unsigned w = 1;
    double d;
  };
  std::vector<W> l;
  int s = 0;
  for (int i = 0; i < k; i++) {
    W e;
    e.key = std::string(i, 'a');
    e.d = i * 0.5;
    if (i > 1) e.w = i;
    l.push_back(std::move(e));
  }
  for (const auto &e : l) s += (int)(e.key.size() + e.w * 10 + e.d * 2);
  v = s;
}
int cpp_test_entry() { return R::G(5).v; }
'''),
    ('g50-6', 2233, r'''
#include <map>
#include <unordered_map>
#include <string>
#include <memory>
#include <list>
struct L {
 private:
  struct Key {
    std::map<std::string, std::string> m;
    bool operator==(const Key &r) const { return m == r.m; }
  };
  struct Ha {
    size_t operator()(const Key &k) const { return k.m.size(); }
  };
  struct Entry {
    int v;
  };
  struct Cache {
    explicit Cache(L *l) : l_(l) {}
    ~Cache() {}
    L *l_;
    std::list<Key> lru;
    std::unordered_map<Key, std::unique_ptr<Entry>, Ha> map_;
    int put(int v) {
      Key k;
      k.m["a"] = "b";
      auto it = map_.find(k);
      if (it == map_.end()) {
        it = map_.emplace(k, std::make_unique<Entry>()).first;
        it->second->v = v;
      }
      map_.emplace(Key{}, std::unique_ptr<Entry>(new Entry{9}));
      return it->second->v + (int)map_.size() * 100;
    }
  };
  Cache c;
  std::unordered_map<Key, std::unique_ptr<Entry>, Ha> rq;

 public:
  L() : c(this) {}
  int go() { return c.put(3) * 10 + c.put(4) + (int)rq.size(); }
};
int cpp_test_entry() {
  L l;
  return l.go();
}
'''),
    ('g50-8', 1125, r'''
struct F {
  int v;
};
struct M {
  enum class K { a, b };
  template <K k>
  void put(F f, int s);
  template <K k>
  void put2(int s);
  template <K k>
  void put2(char c, int n);
  int r = 0;
};
template <M::K k>
void M::put2(int s) {
  r += s;
}
template void M::put2<M::K::a>(int s);
template <M::K k>
void M::put2(char c, int n) {
  r += n * 2;
}
template void M::put2<M::K::a>(char c, int n);
template void M::put<M::K::a>(F f, int s);
template void M::put<M::K::b>(F f, int s);
template <M::K k>
void M::put(F f, int s) {
  r += f.v + s + (k == K::a ? 100 : 1000);
}
int cpp_test_entry() {
  M m;
  m.put<M::K::a>(F{3}, 4);
  m.put<M::K::b>(F{3}, 4);
  m.put2<M::K::a>(1);
  m.put2<M::K::a>('c', 5);
  return m.r;
}
'''),
    ('g50-10', 8, r'''
#include <type_traits>
#include <utility>
template <class T>
struct Fwd
    : std::conditional<(!std::is_reference<T>::value && std::is_trivially_copyable<T>::value && sizeof(T) <= 16), T,
                       T &&> {};
template <class R, class... A>
using Inv = R (*)(void *, typename Fwd<A>::type...);
template <class S>
class FR;
template <class R, class... A>
class FR<R(A...)> {
  void *p;
  Inv<R, A...> i;
  template <class F>
  static R call(void *q, typename Fwd<A>::type... a) {
    return (*static_cast<F *>(q))(static_cast<A &&>(a)...);
  }

 public:
  template <class F, class = decltype(std::declval<F &>()(std::declval<A>()...))>
  FR(F &&f) : p((void *)&f), i(&call<std::remove_reference_t<F>>) {}
  R operator()(A... a) const { return i(p, std::forward<A>(a)...); }
};
class B {
 public:
  static void run(int v, FR<void(B)> f) { f(B(v)); }
  int v() const { return v_; }

 private:
  B(int k) : v_(k * 2) {}
  int v_;
  int a[8];
};
int cpp_test_entry() {
  int r = 0;
  B::run(4, [&](B b) { r = b.v(); });
  return r;
}
'''),
    ('g50-11', 247507488, r'''
int n = 0;
int f(int k) {
  n++;
  return k * 2;
}
template <class T>
T v = f(sizeof(T));
template <class T>
static T s = f(3);
template <class T>
const int c = sizeof(T) * 2;
template <class T>
T arr[3] = {T(1), T(2), T(3)};
template <class T>
T w;
template <>
int v<int> = 5;
struct P {
  int a;
  P(int k) : a(k) { n += 10; }
  ~P() {}
};
template <class T>
P pp = P((int)sizeof(T));
template <class T>
const P qq{(int)sizeof(T)};
template <class T>
inline T iv = f(1);
int cpp_test_entry() {
  v<long> += 1;
  s<char> ++;
  char a[c<short>];
  arr<int>[1] = 7;
  w<int> = 4;
  return v<long> * 1000000 + v<int> * 100000 + s<char> * 1000 + (int)sizeof(a) * 100 + arr<int>[1] * 10 + w<int> +
         pp<int>.a + qq<long>.a + iv<int> + n * 10000000;
}
'''),
    ('g50-12', 8214, r'''
#include <string>
#include <vector>
#include <map>
template <class T>
std::vector<T> all;
template <class T>
std::map<std::string, T> named = {{"a", T(1)}, {"b", T(2)}};
template <class T>
void add(T t) {
  all<T>.push_back(t);
}
template <int N>
std::string str = std::string(N, 'x');
int cpp_test_entry() {
  add(1);
  add(2);
  add(3L);
  named<int>["c"] = 5;
  int s = 0;
  for (auto &e : named<int>) s += e.second;
  return s * 1000 + (int)all<int>.size() * 100 + (int)all<long>.size() * 10 + (int)str<4>.size();
}
'''),
    ('g50-13', 10701846, r'''
struct A {
  virtual A &operator=(const A &o) {
    v = o.v + 1;
    return *this;
  }
  virtual ~A() {}
  int v = 0;
};
struct B : A {
  int w = 5;
  B &operator=(const A &o) override {
    v = o.v + 100;
    w++;
    return *this;
  }
};
struct C {
  virtual operator int() const { return 1; }
  virtual int *operator->() { return &k; }
  int k = 3;
  virtual C &operator++() {
    k++;
    return *this;
  }
  virtual bool operator==(const C &o) const { return k == o.k; }
};
struct D : C {
  operator int() const override { return 2; }
  D &operator++() override {
    k += 10;
    return *this;
  }
  bool operator==(const C &) const override { return true; }
};
int go(A &a, const A &b) {
  a = b;
  return a.v;
}
int gc(C &c) {
  ++c;
  C z;
  return (int)c * 10 + c.k * 100 + (c == z);
}
int cpp_test_entry() {
  B b;
  A a;
  a.v = 7;
  int r = go(b, a);
  C c;
  D d;
  B e;
  e = b;
  return r * 100000 + gc(c) + gc(d) + b.w + d.C::operator int() + d.C::operator==(c) + e.v;
}
'''),
    ('g50-14', 1921, r'''
struct A {
  virtual int operator()(int k) const { return k; }
  virtual int operator[](int k) const = 0;
};
struct B final : A {
  int operator()(int k) const override final { return k * 2; }
  int operator[](int k) const override { return k * 3; }
};
template <class T>
int call(const T &t) {
  return t(3) + t[4];
}
int cpp_test_entry() {
  B b;
  const A &a = b;
  int (A::*p)(int) const = &A::operator();
  return call(b) * 100 + call(a) + (a.*p)(50) + (a.*&A::operator[])(1);
}
'''),
    ('g50-15', 9, r'''
struct G {
  G(int k) {
    goto l;
    {
      int t = 4;
      v = t;
    }
  l:
    v = k;
    enum E { a = 3 };
    enum class F : char { x = 'a' };
    v += a + (F::x == F::x);
  }
  ~G() {
    enum Q { q };
  }
  int v;
};
int cpp_test_entry() { return G(5).v; }
'''),
    ('g50-20', 2, r'''
template <class T>
int f(T);
template int f<int>(int);
template <class T>
int f(T t) {
  return (int)t + 1;
}
int cpp_test_entry() { return f(1); }
'''),
    ('g50-21', 443, r'''
template <class T>
struct C {
  int f();
  static int s;
  template <class U>
  int g(U);
};
template int C<int>::f();
template int C<int>::s;
template int C<int>::g(long);
template <class T>
int C<T>::f() {
  return sizeof(T);
}
template <class T>
int C<T>::s = 4;
template <class T>
template <class U>
int C<T>::g(U u) {
  return (int)u;
}
int cpp_test_entry() { return C<int>().f() * 100 + C<int>::s * 10 + C<int>().g(3L); }
'''),
    ('g50-26', 21, r'''
struct S {
  int v;
};
struct A {
  virtual operator S() const { return {1}; }
  virtual operator const char *() = 0;
};
struct B : A {
  operator S() const override { return {2}; }
  operator const char *() override { return "abc"; }
};
int cpp_test_entry() {
  B b;
  A &a = b;
  S s = a;
  const char *p = a;
  return s.v * 10 + (p[2] == 'c');
}
'''),
    ('g50-28', 4, r'''
struct C {
  int v;
};
struct D : C {
  int w;
};
int cpp_test_entry() {
  D d{{4}, 5};
  return C(d).v;
}
'''),
    ('g51-0', 145, r'''
#include <functional>
#include <map>
#include <memory>
#include <unordered_map>
struct K {
  std::map<int, int> m;
  bool operator==(const K &o) const { return m == o.m; }
  template <class H>
  friend H Hv(H h, const K &k) {
    return h + (int)k.m.size();
  }
};
template <class T>
struct HB {
  HB() = default;
  size_t operator()(const T &t) const { return Hv(size_t(3), t); }
};
template <class T, class = void>
struct HS : HB<T> {};
template <class T>
struct Ha : HS<T> {};
struct L {
 private:
  struct Key {
    std::map<int, int> m;
    bool operator==(const Key &o) const { return m == o.m; }
    template <class H>
    friend H Hv(H h, const Key &k) {
      return h + (int)k.m.size();
    }
  };
  std::unordered_map<Key, std::unique_ptr<int>, Ha<Key>> q;

 public:
  int go() {
    q[Key{{{1, 2}}}] = std::make_unique<int>(4);
    return (int)q.size() * 10 + *q[Key{{{1, 2}}}];
  }
};
int cpp_test_entry() {
  std::unordered_map<K, int, Ha<K>> u;
  u[K{}] = 5;
  L l;
  return l.go() * 10 + u[K{}];
}
'''),
    ('g51-1', 1211, r'''
#include <type_traits>
template <bool C>
struct Pb {
  template <class T>
  static std::enable_if_t<C, int> h(T t);
  template <class T>
  using H = decltype(h(T()));
};
struct M {
  template <class T>
  using Has = std::bool_constant<(sizeof(T) > 4)>;
  template <class T>
  struct In {
    static constexpr bool value = sizeof(T) > 1;
  };
};
struct R {
  template <
      class U, class V = std::remove_reference_t<U>,
      typename std::enable_if_t<(!std::is_same<V, R>::value && !M::Has<V>::value && M::In<V>::value)> * = nullptr>
  R(U &&u) : v(1) {}
  template <class U, class V = std::remove_reference_t<U>,
            typename std::enable_if_t<(!std::is_same<V, R>::value && M::Has<V>::value)> * = nullptr>
  R(U &&u) : v(2) {}
  R(const R &) = default;
  int v;
};
int cpp_test_entry() {
  R a(1);
  R b(2L);
  R c(short(3));
  R d = a;
  return a.v * 1000 + b.v * 100 + c.v * 10 + d.v;
}
'''),
)
VALID = (
    'template <class F> auto call(F f) { return f(); } struct A { auto get(int v) { return v + a; } struct '
    'Call { auto run(A *p) { return call([p] { return p->get(3); }); } }; int a = 4; }; int '
    'cpp_test_entry() { A a; return A::Call().run(&a); }',
    'struct A { auto get(int v) { return v + a; } struct Call { auto run(A *p) { return p->get(3); } }; '
    'int a = 4; }; int cpp_test_entry() { A a; return A::Call().run(&a); }',
    'struct A { auto get(int v) { return v + a; } struct Call { int run(A *p) { return p->get(3); } }; int '
    'a = 4; }; int cpp_test_entry() { A a; return A::Call().run(&a); }',
    'template <class T> struct C { static T make(int v); int k = 1; }; struct M : C<M> { int v; M(int x) : '
    'v(x) {} }; struct N : C<N> { int v; N(int x) : v(x) {} }; template <> M C<M>::make(int v) { return '
    'M(v + 1); } template <> N C<N>::make(int v) { return N(v * 2); } int cpp_test_entry() { return '
    'M::make(3).v * 10 + N::make(4).v; }',
    'template <class T> struct C { int get(int v) const { return v; } T *p; }; template <> int '
    'C<int>::get(int v) const { return v * 3; } int cpp_test_entry() { C<int> a; C<char> b; return '
    'a.get(5) * 10 + b.get(2); }',
    '#include <optional>\n'
    '#include <string>\n'
    "static std::optional<std::string> env(const char *n) { return n[0] == 'x' ? "
    'std::optional<std::string>("yes") : std::nullopt; }\n'
    'const bool flag = env("xyz").has_value(); const bool other = env("abc").has_value();\n'
    'int cpp_test_entry() { return flag * 10 + other; }',
    'struct T { int v; T(int x) : v(x) {} ~T() { v = 0; } bool has() const { return v > 2; } }; T make(int '
    'v) { return T(v); } namespace { const bool f = make(3).has(); const int g = make(5).v; } const bool h '
    '= make(1).has(); int cpp_test_entry() { return f * 100 + g * 10 + h; }',
    'struct B { virtual int f(int v) { return v; } virtual int g(int v) { return v + 1; } virtual ~B() {} '
    '}; struct D : B { int f(int v) override { return v * 2; } int g(int v) override { return v * 3; } }; '
    'int run(B *b, int (B::*m)(int)) { return (b->*m)(5); } int cpp_test_entry() { B b; D d; return '
    'run(&b, &B::f) * 1000000 + run(&b, &B::g) * 10000 + run(&d, &B::f) * 100 + run(&d, &B::g); }',
    'struct A { virtual int a() { return 1; } long x = 1; }; struct B { virtual int f() { return y; } '
    'virtual int h() { return 40; } int y = 3; }; struct D : A, B { int f() override { return y + 5; } int '
    'd() { return 7; } }; int cpp_test_entry() { D d; d.y = 20; int (D::*m)() = &B::f; int (D::*n)() = '
    '&D::h; int (D::*o)() = &D::d; int (D::*z)() = nullptr; int (B::*q)() = &B::f; int (D::*r)() = &D::a; '
    'return (d.*m)() * 100 + (d.*n)() + (d.*o)() + (m == n) + (z != nullptr) + (m == static_cast<int '
    '(D::*)()>(q)) * 2 + (d.*r)() * 1000; }',
    'struct B { virtual int f() = 0; int h() { auto m = &B::f; return (this->*m)(); } }; struct D : B { '
    'int f() override { return 9; } }; int cpp_test_entry() { D d; return d.h(); }',
    'struct B { virtual void w(int k) { t += k; } virtual void z(int k) { t += 2 * k; } template <class M> '
    'void generic(int k, M m) { (this->*m)(k); } void run() { generic(3, &B::w); generic(4, &B::z); } int '
    't = 0; }; struct D : B { void w(int k) override { t += 100 * k; } }; int cpp_test_entry() { B b; D d; '
    'b.run(); d.run(); return b.t * 1000 + d.t; }',
    'struct B { virtual int f() const { return 4; } int g() const { return 6; } }; constexpr int '
    '(B::*tab[])() const = {&B::f, &B::g}; int (B::*glob)() const = &B::f; int cpp_test_entry() { B b; int '
    's = 0; for (auto m : tab) s = s * 10 + (b.*m)(); return s * 10 + (b.*glob)(); }',
    'struct V { int v = 2; virtual int f() { return v; } }; struct A : virtual V { int f() override { '
    'return 5; } virtual int g() { return v + 20; } }; struct D : A { int a = 1; int g() override { return '
    'v + a; } }; int cpp_test_entry() { D d; A &a = d; int (A::*m)() = &A::f, (A::*n)() = &A::g; V &v = d; '
    'int (V::*k)() = &V::f; return (a.*m)() * 100 + (a.*n)() * 10 + (v.*k)(); }',
    '#include <string>\n'
    'template <class T> struct C { static T make(const char *s) { return T(1); } static T make(std::string '
    's); T get(int v) const { return T(v); } T get(int v) { return T(v + 1); } int get() { return 7; } };\n'
    'template <class T> T C<T>::make(std::string s) { return T(2); }\n'
    'template <> int C<int>::make(std::string s) { return (int)s.size() + 10; }\n'
    'template <> int C<int>::get(int v) const { return v * 5; }\n'
    'int cpp_test_entry() { C<int> c; const C<int> k{}; const C<long> l{}; return C<int>::make("abc") * '
    '10000 + C<int>::make(std::string("abcd")) * 100 + c.get(2) + k.get(2) + c.get() + '
    '(int)C<long>::make(std::string("q")) + (int)l.get(3); }',
    'struct A { auto c(int k) { struct L { int v; L(int x) : v(x) {} }; auto l = [k](int m) { return L(k + '
    'm); }; return l(4); } A() : t(0) { t = c(2).v; } int t; ~A() { t = c(1).v; } struct N { int q(A &a) { '
    'auto r = a.c(5); return r.v; } }; }; int cpp_test_entry() { A a; return a.t * 100 + A::N().q(a); }',
    'template <class T> struct O { struct A { auto c(T k) { return k + T(1); } struct N { auto q(A &a) { '
    'return a.c(T(5)); } }; }; }; int cpp_test_entry() { O<long>::A a; O<int>::A b; return '
    '(int)O<long>::A::N().q(a) + O<int>::A::N().q(b); }',
    'template <class T> auto deep(T v) { struct A { auto c(T k) { return k + T(1); } struct N { auto q(A '
    '&a) { return a.c(T(5)); } }; }; A a; return typename A::N().q(a) + v; } int cpp_test_entry() { return '
    'deep(3) * 100 + (int)deep(4L); }',
    'struct A { int f(); auto g() { return 1; } int h() { return g(); } }; int A::f() { return g() + 1; } '
    'int cpp_test_entry() { A a; return a.f() * 10 + a.h(); }',
    '#include <utility>\n'
    '#include <type_traits>\n'
    '#include <memory>\n'
    'template <typename T, typename I = void> struct Is { static constexpr bool value = false; }; template '
    '<typename F> struct Is<F, std::void_t<decltype(std::declval<F>()())>> { static constexpr bool value = '
    'true; };\n'
    'struct P { int operator()() { return 1; } }; struct Q { int operator()(int) { return 1; } }; struct R '
    '{ using F = int (*)(); operator F() const { return nullptr; } }; struct S { operator int() const { '
    'return 1; } }; struct E { explicit operator bool() const; };\n'
    'int cpp_test_entry() { return Is<P>::value + 2 * Is<Q>::value + 4 * Is<R>::value + 8 * Is<S>::value + '
    '16 * Is<std::unique_ptr<int>>::value + 32 * Is<E>::value + 64 * Is<const P>::value; }',
    '#include <optional>\n'
    '#include <variant>\n'
    '#include <string>\n'
    '#include <functional>\n'
    'template <typename T, typename I = void> struct Is { static constexpr bool value = false; }; template '
    '<typename F> struct Is<F, std::void_t<decltype(std::declval<F>()())>> { static constexpr bool value = '
    'true; };\n'
    'template <class T> struct Any { template <class U> operator U() const; };\n'
    'int cpp_test_entry() { return Is<std::optional<int>>::value + 2 * Is<std::variant<int, char>>::value '
    '+ 4 * Is<std::string>::value + 8 * Is<std::function<int()>>::value + 16 * '
    'Is<std::function<int(int)>>::value + 32 * Is<Any<int>>::value; }',
    '#include <type_traits>\n'
    'template <class T> struct Has { template <class V> static std::true_type test(decltype(&V::flag)); '
    'template <class V> static std::false_type test(...); static constexpr bool value = '
    'decltype(test<T>(nullptr))::value; };\n'
    'struct A { static constexpr bool flag = true; }; struct B { }; struct C { int flag; }; struct D { '
    'void flag(); }; struct E { private: int flag; };\n'
    'int cpp_test_entry() { return Has<A>::value + 2 * Has<B>::value + 4 * Has<C>::value + 8 * '
    'Has<D>::value + 16 * Has<E>::value; }',
    'struct No {}; template <class R, class I = void> struct H; template <> struct H<const No *> { static '
    'constexpr int v = 1; }; template <class T, class A0, class... As> struct H<A0 (T::*)(A0, As...)> { '
    'static constexpr int v = 2; }; template <class T, class... A> struct H<int (T::*)(A...)> { static '
    'constexpr int v = 4; }; template <class T, class... A> struct H<void (T::*)(A...)> { static constexpr '
    'int v = 8; }; template <class... I> inline constexpr int any(I...) { return (H<I>::v + ...); } '
    'template <class D> struct C { static constexpr int value = any(&D::Call::a, &D::Call::b, '
    '&D::Call::c); }; struct F { struct Call { void a(int); static const inline No b{}; char c(char, int); '
    '}; }; int cpp_test_entry() { return C<F>::value; }',
    'struct No {}; template <class R, class I = void> struct H; template <> struct H<const No *> { static '
    'constexpr int v = 1; }; template <class T, class A0, class... As> struct H<A0 (T::*)(A0, As...)> { '
    'static constexpr int v = 2; }; template <class T, class... A> struct H<int (T::*)(A...)> { static '
    'constexpr int v = 4; }; template <class R> static constexpr int one = H<R>::v; struct F { struct Call '
    '{ int a(char); static const No b; char c(char, int); void d(); }; }; int cpp_test_entry() { return '
    'H<decltype(&F::Call::a)>::v * 100 + one<decltype(&F::Call::b)> * 10 + one<decltype(&F::Call::c)>; }',
    'using F = int (*)(int, long); int add(int a, long b) { return a * 10 + (int)b; } struct R { operator '
    'F() const { return add; } }; struct S { int k; operator F() { k++; return add; } }; R make() { return '
    '{}; } int cpp_test_entry() { R r; const R c; S s{0}; int t = r(1, 2) + c(3, 4) + make()(5, 6) + s(7, '
    '8); return t * 10 + s.k; }',
    'template <class T> auto run(T t) -> decltype(t(2)) { return t(2); } int g(int v) { return v + 40; } '
    'struct R { using F = int (*)(int); operator F() const { return g; } }; int cpp_test_entry() { return '
    'run(R()) + run(g) + run([](int k) { return k; }); }',
    'struct L { struct P { virtual ~P() {} virtual int m() const = 0; }; static P *make(int v); private: '
    'template <class T> class SP; int x; }; template <class T> class L::SP : public L::P { public: SP(T v) '
    ': v_(v) {} int m() const override { return (int)v_ + 1; } static int t() { return 3; } private: T v_; '
    '}; L::P *L::make(int v) { return new SP<long>(v + SP<int>::t()); } int cpp_test_entry() { L::P *p = '
    'L::make(4); int r = p->m(); delete p; return r; }',
    '#include <atomic>\n'
    '#include <memory>\n'
    'template <class T> struct Hook { T v; Hook<T> *next; }; namespace { template <class T> '
    'std::atomic<Hook<T> *> hooks = nullptr; }\n'
    'template <class T> void reg(T v) { auto *h = new Hook<T>{v, '
    'hooks<T>.load(std::memory_order_acquire)}; while (!hooks<T>.compare_exchange_weak(h->next, h, '
    'std::memory_order_acq_rel)) {} }\n'
    'int cpp_test_entry() { reg(3); reg(4); reg(5L); int s = 0; for (auto *h = hooks<int>.load(); h; h = '
    'h->next) s = s * 10 + h->v; return s * 10 + (int)hooks<long>.load()->v; }',
    '#include <memory>\n'
    'struct Pol { int k; }; struct E { class N { public: explicit N(std::shared_ptr<E> l) : l_(l) {} '
    'template <class T> T *list() const { return static_cast<T *>(l_.get()); } template <class T> T '
    '*policy() const { return l_->policy<T>(); } template <class T> int two() const { return l_->template '
    'policy<T>()->k + (*l_).template policy<T>()->k; } private: std::shared_ptr<E> l_; }; template <class '
    'T> T *policy() const { return static_cast<T *>(p); } void *p; };\n'
    'int cpp_test_entry() { Pol q{7}; auto e = std::make_shared<E>(); e->p = &q; E::N n(e); return '
    'n.policy<Pol>()->k * 10 + (n.list<E>() == e.get()) + n.two<Pol>() * 100; }',
    'class C { protected: struct PC { int *p; ~PC() { *p += 5; } }; PC *pc() { return q; } PC *q; }; class '
    'F : public C { public: static void go(void *v) { auto *c = static_cast<F *>(v); PC *k = c->pc(); if '
    '(k != nullptr) { k->~PC(); } } int run() { int n = 1; alignas(PC) char b[sizeof(PC)]; q = '
    'reinterpret_cast<PC *>(b); q->p = &n; go(this); return n; } }; int cpp_test_entry() { F f; return '
    'f.run(); }',
    'struct I { virtual ~I() = default; virtual int size() const = 0; virtual int operator[](int i) const '
    '= 0; virtual int operator()(int a, int b) = 0; virtual I &operator+=(int k) = 0; virtual explicit '
    'operator bool() const { return true; } virtual int operator-() const { return -1; } }; struct A : I { '
    'int s; A(int k) : s(k) {} int size() const override { return s; } int operator[](int i) const '
    'override { return i * s; } int operator()(int a, int b) override { return a * b + s; } I '
    '&operator+=(int k) override { s += k; return *this; } int operator-() const override { return -s; } '
    '}; int go(I &i) { i += 2; return i[3] + i(4, 5) * 10 + i.size() * 1000 + (i ? 1 : 0) * 10000 + -i; } '
    'int cpp_test_entry() { A a(3); return go(a) + a[1]; }',
    '#include <string>\n'
    '#include <vector>\n'
    'struct R { struct G { G(int k); int v; }; struct H; }; R::G::G(int k) { struct W { std::string key; '
    'unsigned w = 1; double d; }; std::vector<W> l; int s = 0; for (int i = 0; i < k; i++) { W e; e.key = '
    "std::string(i, 'a'); e.d = i * 0.5; if (i > 1) e.w = i; l.push_back(std::move(e)); } for (const auto "
    '&e : l) s += (int)(e.key.size() + e.w * 10 + e.d * 2); v = s; }\n'
    'int cpp_test_entry() { return R::G(5).v; }',
    '#include <map>\n'
    '#include <unordered_map>\n'
    '#include <string>\n'
    '#include <memory>\n'
    '#include <list>\n'
    'struct L { private: struct Key { std::map<std::string, std::string> m; bool operator==(const Key &r) '
    'const { return m == r.m; } }; struct Ha { size_t operator()(const Key &k) const { return k.m.size(); '
    '} }; struct Entry { int v; }; struct Cache { explicit Cache(L *l) : l_(l) {} ~Cache() {} L *l_; '
    'std::list<Key> lru; std::unordered_map<Key, std::unique_ptr<Entry>, Ha> map_; int put(int v) { Key k; '
    'k.m["a"] = "b"; auto it = map_.find(k); if (it == map_.end()) { it = map_.emplace(k, '
    'std::make_unique<Entry>()).first; it->second->v = v; } map_.emplace(Key{}, std::unique_ptr<Entry>(new '
    'Entry{9})); return it->second->v + (int)map_.size() * 100; } }; Cache c; std::unordered_map<Key, '
    'std::unique_ptr<Entry>, Ha> rq; public: L() : c(this) {} int go() { return c.put(3) * 10 + c.put(4) + '
    '(int)rq.size(); } };\nint cpp_test_entry() { L l; return l.go(); }',
    'struct F { int v; }; struct M { enum class K { a, b }; template <K k> void put(F f, int s); template '
    '<K k> void put2(int s); template <K k> void put2(char c, int n); int r = 0; }; template <M::K k> void '
    'M::put2(int s) { r += s; } template void M::put2<M::K::a>(int s); template <M::K k> void M::put2(char '
    'c, int n) { r += n * 2; } template void M::put2<M::K::a>(char c, int n); template void '
    'M::put<M::K::a>(F f, int s); template void M::put<M::K::b>(F f, int s); template <M::K k> void '
    'M::put(F f, int s) { r += f.v + s + (k == K::a ? 100 : 1000); } int cpp_test_entry() { M m; '
    "m.put<M::K::a>(F{3}, 4); m.put<M::K::b>(F{3}, 4); m.put2<M::K::a>(1); m.put2<M::K::a>('c', 5); return "
    'm.r; }',
    '#include <type_traits>\n'
    '#include <utility>\n'
    'template <class T> struct Fwd : std::conditional<(!std::is_reference<T>::value && '
    'std::is_trivially_copyable<T>::value && sizeof(T) <= 16), T, T &&> {}; template <class R, class... A> '
    'using Inv = R (*)(void *, typename Fwd<A>::type...); template <class S> class FR; template <class R, '
    'class... A> class FR<R(A...)> { void *p; Inv<R, A...> i; template <class F> static R call(void *q, '
    'typename Fwd<A>::type... a) { return (*static_cast<F *>(q))(static_cast<A &&>(a)...); } public: '
    'template <class F, class = decltype(std::declval<F &>()(std::declval<A>()...))> FR(F &&f) : p((void '
    '*)&f), i(&call<std::remove_reference_t<F>>) {} R operator()(A... a) const { return i(p, '
    'std::forward<A>(a)...); } };\n'
    'class B { public: static void run(int v, FR<void(B)> f) { f(B(v)); } int v() const { return v_; } '
    'private: B(int k) : v_(k * 2) {} int v_; int a[8]; };\n'
    'int cpp_test_entry() { int r = 0; B::run(4, [&](B b) { r = b.v(); }); return r; }',
    'int n = 0; int f(int k) { n++; return k * 2; } template <class T> T v = f(sizeof(T)); template <class '
    'T> static T s = f(3); template <class T> const int c = sizeof(T) * 2; template <class T> T arr[3] = '
    '{T(1), T(2), T(3)}; template <class T> T w; template <> int v<int> = 5; struct P { int a; P(int k) : '
    'a(k) { n += 10; } ~P() {} }; template <class T> P pp = P((int)sizeof(T)); template <class T> const P '
    'qq{(int)sizeof(T)}; template <class T> inline T iv = f(1); int cpp_test_entry() { v<long> += 1; '
    's<char>++; char a[c<short>]; arr<int>[1] = 7; w<int> = 4; return v<long> * 1000000 + v<int> * 100000 '
    '+ s<char> * 1000 + (int)sizeof(a) * 100 + arr<int>[1] * 10 + w<int> + pp<int>.a + qq<long>.a + '
    'iv<int> + n * 10000000; }',
    '#include <string>\n'
    '#include <vector>\n'
    '#include <map>\n'
    'template <class T> std::vector<T> all; template <class T> std::map<std::string, T> named = {{"a", '
    'T(1)}, {"b", T(2)}}; template <class T> void add(T t) { all<T>.push_back(t); } template <int N> '
    "std::string str = std::string(N, 'x');\n"
    'int cpp_test_entry() { add(1); add(2); add(3L); named<int>["c"] = 5; int s = 0; for (auto &e : '
    'named<int>) s += e.second; return s * 1000 + (int)all<int>.size() * 100 + (int)all<long>.size() * 10 '
    '+ (int)str<4>.size(); }',
    'struct A { virtual A &operator=(const A &o) { v = o.v + 1; return *this; } virtual ~A() {} int v = 0; '
    '}; struct B : A { int w = 5; B &operator=(const A &o) override { v = o.v + 100; w++; return *this; } '
    '}; struct C { virtual operator int() const { return 1; } virtual int *operator->() { return &k; } int '
    'k = 3; virtual C &operator++() { k++; return *this; } virtual bool operator==(const C &o) const { '
    'return k == o.k; } }; struct D : C { operator int() const override { return 2; } D &operator++() '
    'override { k += 10; return *this; } bool operator==(const C &) const override { return true; } }; int '
    'go(A &a, const A &b) { a = b; return a.v; } int gc(C &c) { ++c; C z; return (int)c * 10 + c.k * 100 + '
    '(c == z); } int cpp_test_entry() { B b; A a; a.v = 7; int r = go(b, a); C c; D d; B e; e = b; return '
    'r * 100000 + gc(c) + gc(d) + b.w + d.C::operator int() + d.C::operator==(c) + e.v; }',
    'struct A { virtual int operator()(int k) const { return k; } virtual int operator[](int k) const = 0; '
    '}; struct B final : A { int operator()(int k) const override final { return k * 2; } int '
    'operator[](int k) const override { return k * 3; } }; template <class T> int call(const T &t) { '
    'return t(3) + t[4]; } int cpp_test_entry() { B b; const A &a = b; int (A::*p)(int) const = '
    '&A::operator(); return call(b) * 100 + call(a) + (a.*p)(50) + (a.*&A::operator[])(1); }',
    'struct G { G(int k) { goto l; { int t = 4; v = t; } l: v = k; enum E { a = 3 }; enum class F : char { '
    "x = 'a' }; v += a + (F::x == F::x); } ~G() { enum Q { q }; } int v; }; int cpp_test_entry() { return "
    'G(5).v; }',
    'template <class T> int f(T); template int f<int>(int); template <class T> int f(T t) { return (int)t '
    '+ 1; } int cpp_test_entry() { return f(1); }',
    'template <class T> struct C { int f(); static int s; template <class U> int g(U); }; template int '
    'C<int>::f(); template int C<int>::s; template int C<int>::g(long); template <class T> int C<T>::f() { '
    'return sizeof(T); } template <class T> int C<T>::s = 4; template <class T> template <class U> int '
    'C<T>::g(U u) { return (int)u; } int cpp_test_entry() { return C<int>().f() * 100 + C<int>::s * 10 + '
    'C<int>().g(3L); }',
    'struct S { int v; }; struct A { virtual operator S() const { return {1}; } virtual operator const '
    'char *() = 0; }; struct B : A { operator S() const override { return {2}; } operator const char *() '
    'override { return "abc"; } }; int cpp_test_entry() { B b; A &a = b; S s = a; const char *p = a; '
    "return s.v * 10 + (p[2] == 'c'); }",
    'struct C { int v; }; struct D : C { int w; }; int cpp_test_entry() { D d{{4}, 5}; return C(d).v; }',
    '#include <functional>\n'
    '#include <map>\n'
    '#include <memory>\n'
    '#include <unordered_map>\n'
    'struct K { std::map<int, int> m; bool operator==(const K &o) const { return m == o.m; } template '
    '<class H> friend H Hv(H h, const K &k) { return h + (int)k.m.size(); } }; template <class T> struct '
    'HB { HB() = default; size_t operator()(const T &t) const { return Hv(size_t(3), t); } }; template '
    '<class T, class = void> struct HS : HB<T> {}; template <class T> struct Ha : HS<T> {};\n'
    'struct L { private: struct Key { std::map<int, int> m; bool operator==(const Key &o) const { return m '
    '== o.m; } template <class H> friend H Hv(H h, const Key &k) { return h + (int)k.m.size(); } }; '
    'std::unordered_map<Key, std::unique_ptr<int>, Ha<Key>> q; public: int go() { q[Key{{{1, 2}}}] = '
    'std::make_unique<int>(4); return (int)q.size() * 10 + *q[Key{{{1, 2}}}]; } };\n'
    'int cpp_test_entry() { std::unordered_map<K, int, Ha<K>> u; u[K{}] = 5; L l; return l.go() * 10 + '
    'u[K{}]; }',
    '#include <type_traits>\n'
    'template <bool C> struct Pb { template <class T> static std::enable_if_t<C, int> h(T t); template '
    '<class T> using H = decltype(h(T())); }; struct M { template <class T> using Has = '
    'std::bool_constant<(sizeof(T) > 4)>; template <class T> struct In { static constexpr bool value = '
    'sizeof(T) > 1; }; }; struct R { template <class U, class V = std::remove_reference_t<U>, typename '
    'std::enable_if_t<(!std::is_same<V, R>::value && !M::Has<V>::value && M::In<V>::value)> * = nullptr> '
    'R(U &&u) : v(1) {} template <class U, class V = std::remove_reference_t<U>, typename '
    'std::enable_if_t<(!std::is_same<V, R>::value && M::Has<V>::value)> * = nullptr> R(U &&u) : v(2) {} '
    'R(const R &) = default; int v; };\n'
    'int cpp_test_entry() { R a(1); R b(2L); R c(short(3)); R d = a; return a.v * 1000 + b.v * 100 + c.v * '
    '10 + d.v; }',
    '#include <type_traits>\n'
    '#include <utility>\n'
    'template <class H, class T> auto pr(H h, const T &t) -> std::enable_if_t<std::is_same<H, '
    'decltype(Hv(std::move(h), t))>::value, H>; template <class T, class = void> struct Is : '
    'std::false_type {}; template <class T> struct Is<T, std::void_t<decltype(pr(3, std::declval<const T '
    '&>()))>> : std::true_type {};\n'
    'struct L { struct K { int a; template <class H> friend H Hv(H h, const K &k) { return h + k.a; } }; '
    '}; struct M { private: struct K { int a; template <class H> friend H Hv(H h, const K &k) { return h + '
    'k.a; } }; public: static int f() { return Is<K>::value; } }; struct N { struct K { int a; template '
    '<class H> friend H Hv(H h, const K &k) { return h + k.a; } }; static constexpr bool v = Is<K>::value; '
    '};\nint cpp_test_entry() { return Is<L::K>::value + 2 * M::f() + 4 * N::v; }',
    '#include <type_traits>\n'
    '#include <utility>\n'
    'template <class T, class = void> struct Is : std::false_type {}; template <class T> struct Is<T, '
    'std::void_t<decltype(Hv(3, std::declval<const T &>()))>> : std::true_type {};\n'
    'struct L { struct K { int a; template <class H> friend H Hv(H h, const K &k) { return h + k.a; } }; '
    '}; struct M { private: struct K { int a; template <class H> friend H Hv(H h, const K &k) { return h + '
    'k.a; } }; public: static int f() { return Is<K>::value; } }; struct N { struct K { int a; template '
    '<class H> friend H Hv(H h, const K &k) { return h + k.a; } }; static constexpr bool v = Is<K>::value; '
    '};\nint cpp_test_entry() { return Is<L::K>::value + 2 * M::f() + 4 * N::v; }',
    '#include <type_traits>\n'
    '#include <utility>\n'
    'template <class T, class = void> struct Is : std::false_type {}; template <class T> struct Is<T, '
    'std::void_t<decltype(Hv(3, std::declval<const T &>()))>> : std::true_type {};\n'
    'struct L { struct K { int a; friend int Hv(int h, const K &k) { return h + k.a; } }; }; struct M { '
    'private: struct K { int a; friend int Hv(int h, const K &k) { return h + k.a; } }; public: static int '
    'f() { return Is<K>::value; } }; struct N { struct K { int a; friend int Hv(int h, const K &k) { '
    'return h + k.a; } }; static constexpr bool v = Is<K>::value; };\n'
    'int cpp_test_entry() { return Is<L::K>::value + 2 * M::f() + 4 * N::v; }',
    '#include <type_traits>\n'
    '#include <utility>\n'
    'struct St { static St combine(St s, int v); template <class T> static St combine(St s, const T &v, '
    'int, int); }; struct Pv { template <class H, class T> static auto Invoke(H state, const T &value) -> '
    'std::enable_if_t<std::is_same<H, decltype(Hv(std::move(state), value))>::value, H> { return '
    'Hv(std::move(state), value); } }; template <class Hash, class T> struct Probe : Hash { private: '
    'template <class H, class = decltype(H::Invoke(std::declval<St>(), std::declval<const T &>()))> static '
    'std::true_type Test(int); template <class U> static std::false_type Test(char); public: static '
    'constexpr bool value = decltype(Test<Hash>(0))::value; };\n'
    'struct M { private: struct K { int a; template <class H> friend H Hv(H h, const K &k) { return '
    'H::combine(std::move(h), k.a); } }; public: static int f() { return Probe<Pv, K>::value; } }; struct '
    'N { struct K { int a; template <class H> friend H Hv(H h, const K &k) { return '
    'H::combine(std::move(h), k.a); } }; static constexpr bool v = Probe<Pv, K>::value; };\n'
    'int cpp_test_entry() { return 2 * M::f() + 4 * N::v; }',
    'struct A { virtual A &operator=(const A &o) { v = o.v + 1; return *this; } virtual ~A() {} int v = 0; '
    '}; struct B : A { int w = 5; B &operator=(const A &o) override { A::operator=(o); w = 9; return '
    '*this; } }; struct C : B { C &operator=(const C &o) { B::operator=(static_cast<const A &>(o)); '
    'this->A::operator=(o); return *this; } }; struct D { B b; A a[2]; }; int cpp_test_entry() { B x, y; '
    'x.v = 3; y = x; A &r = y; r = x; C c, d; c.v = 1; d = c; D e, f; e.b.v = 7; e.a[1].v = 4; f = e; '
    'return y.v * 100000 + y.w * 10000 + d.v * 1000 + f.b.v * 100 + f.a[1].v * 10 + f.b.w; }',
    'struct O { struct I { int v; friend I operator+(I a, I b) { return I{a.v + b.v}; } friend bool '
    'operator==(const I &a, const O &b); friend O mk(I i, O o); template <class T> friend T sm(I i, T t) { '
    'return (T)(i.v + t); } int two() const { return (*this + *this).v + sm(*this, 1); } }; I i; int j; '
    'static int go(I x) { return (x + x).v + sm(x, 2); } }; bool operator==(const O::I &a, const O &b) { '
    'return a.v == b.j; } O mk(O::I i, O o) { o.i = i; return o; } int cpp_test_entry() { O o{{4}, 5}; O p '
    '= mk(O::I{9}, o); return O::go(o.i) * 1000 + p.i.two() * 10 + (O::I{5} == o); }',
    'template <class T> struct Q { struct R { T v; friend bool operator<(const R &a, const R &b) { return '
    'a.v < b.v; } friend T get(R r) { return r.v; } }; static constexpr bool ok = sizeof(get(R{})) == '
    'sizeof(T); R r; bool less(R o) { return r < o && get(o) > 0; } }; int cpp_test_entry() { Q<int> '
    'q{{3}}; return Q<int>::ok * 10 + q.less({4}) + Q<char>::ok * 100; }',
)
INVALID = (
    ('struct A { auto a() { return b(); } auto b() { return 1; } }; int cpp_test_entry() { return A().a(); }',
     'cpp.undeduced-result'),
    ('struct A { auto b() { return c(3); } auto c(int k) { return k; } struct N { auto q(A &a) { return '
     'a.c(1); } }; auto z() { return N().q(*this) + b(); } }; int cpp_test_entry() { A a; return a.z(); }',
     'cpp.undeduced-result'),
    ('struct A { struct N { auto q(A &a) { return a.c(1); } }; auto c(int k) { return k; } }; int '
     'cpp_test_entry() { A a; return A::N().q(a); }',
     'cpp.undeduced-result'),
    ('struct A { int f() { return g(); } auto g() { return 1; } }; int cpp_test_entry() { A a; return a.f(); }',
     'cpp.undeduced-result'),
    ('struct A { auto g() { return 1; } int x = g(); A() {} static int s() { return A().g(); } }; int '
     'cpp_test_entry() { A a; return a.x + A::s(); }',
     'cpp.undeduced-result'),
    ('struct A { A() : x(g()) {} auto g() { return 1; } int x; }; int cpp_test_entry() { A a; return a.x; }',
     'cpp.undeduced-result'),
    ('struct R { using F = int (*)(int); explicit operator F() const; }; int f(R r) { return r(1); }',
     'cpp.not-callable'),
    ('struct R { template <class T> operator T() const; }; int f(R r) { return r(1); }',
     'cpp.not-callable'),
    ('struct R { }; int f(R r) { return r(1); }',
     'cpp.not-callable'),
    ('struct R { int operator()(int) const { return 3; } }; int f(R r) { return r("a"); }',
     'cpp.no-viable-overload'),
    ('struct G { G(int k) { goto l; int t = 4; l: v = k; } int v; };',
     'cpp.jump-bypasses-initialization'),
    ('struct G { G(int k) { goto l; v = k; } int v; };',
     'cpp.undeclared-label'),
    ('template <class T> int f(T); template int f<int>(int); int g() { return f(1); }',
     'cpp.template-definition'),
    ('template <class T> int f(T); template int f<int>(int); template <class T> int f(T t) { return (int)t '
     '+ 1; } template long f<long>(long);',
     'cpp.no-matching-function'),
    ('struct A { virtual A(int); };',
     'cpp.invalid-virtual'),
    ('struct A { virtual operator int() = 0; }; A a;',
     'cpp.abstract-class'),
    ('struct A { operator int() override; };',
     'cpp.invalid-override'),
    ('struct A { virtual operator int() final; }; struct B : A { operator int(); };',
     'cpp.override-final'),
    ('struct C { int v; }; C c = C(3, 4);',
     'cpp.no-viable-overload'),
    ('struct N { int v; struct M { friend int peek(const N &n) { return n.v + E; } enum { E = 3 }; friend '
     'int peek2(const N &, M m = M()) { return m.k; } int k = 6; }; }; int peek(const N &); int '
     'peek2(const N &, N::M); int cpp_test_entry() { N n{4}; return peek(n) * 10 + peek2(n, N::M()); }',
     'cpp.invalid-friend'),
)
GAPS = (
    ('struct A { virtual operator int() const { return 1; } }; struct B : A { operator int() const '
     'override { return 2; } int up() const { return A::operator int() + this->A::operator int() * 10; } '
     '}; struct D : B { }; int cpp_test_entry() { D d; D *p = &d; return p->operator int() * 1000 + '
     'p->A::operator int() * 100 + p->up(); }',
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
