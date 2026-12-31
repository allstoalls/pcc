"""Signatures that name a class which is not complete yet.

N4659 [dcl.fct]/9, [temp.inst]/2, [class.mem]/6: a class passed or returned by value
has to be complete only where the function is defined or called, and inside a
class its member functions wait for the end of the outermost class.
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
    ('virtual-functions-with-later-member-classes', 21951025, r'''
struct Counter {
  static int live;
  int v;
  Counter(int a) : v(a) { ++live; }
  Counter(const Counter &o) : v(o.v) { ++live; }
  ~Counter() { --live; }
};
int Counter::live = 0;
struct S {
  struct L;
  struct M;
  virtual L get(int a) { return {a}; }
  virtual int take(L a) const { return a.v; }
  virtual M held(int a) = 0;
  virtual int both(M a, L b) { return a.c.v * 10 + b.v; }
  virtual ~S() {}
  struct L {
    int v;
  };
  struct M {
    Counter c;
    M(int a) : c(a) {}
  };
};
struct D : S {
  L get(int a) override { return {a * 2}; }
  M held(int a) override { return M(a + 1); }
  int take(L a) const override { return S::take(a) + 100; }
};
struct E : D {
  int both(M a, L b) override { return D::both(a, b) + 1000; }
};
template <class T>
struct Later;
template <class T>
struct Base {
  virtual int f(Later<T> s) { return s.v; }
  virtual Later<T> g(int a) {
    Later<T> r;
    r.v = a;
    return r;
  }
};
template <class T>
struct Later : Base<T> {
  int v = 4;
  int f(Later<T> s) override { return s.v * 3 + v; }
};
int cpp_test_entry() {
  D d;
  E e;
  S &s = e, &t = d;
  int r = t.get(3).v + t.take({5});
  {
    S::M m = s.held(6);
    r = r * 10 + m.c.v;
    r += s.both(m, {8});
    r = r * 10 + Counter::live;
  }
  Later<int> l;
  Base<int> &b = l;
  Later<int> m = b.g(7);
  return (r * 10 + Counter::live) * 100 + b.f(m);
}
'''),
    ('undefined-class-in-a-substitution', 7211321, r'''
#include <type_traits>
template <class T, class = void>
struct Impl {
  static constexpr int value = 1;
};
template <class T>
struct Impl<T, std::enable_if_t<T::kUnique>> {
  static constexpr int value = 2;
};
template <class T>
struct Impl<T, std::enable_if_t<T::kCounted>> {
  static constexpr int value = 3;
};
struct opaque;
struct A {
  static constexpr bool kUnique = true;
};
struct B {
  static constexpr bool kCounted = true;
};
struct C {
  static constexpr bool kUnique = false;
};
template <class T, class = typename T::type>
int pick(T *) {
  return 1;
}
template <class T>
int pick(const T *) {
  return 2;
}
template <class T>
decltype(T::make()) make(T *) {
  return 5;
}
int make(void *) { return 7; }
int cpp_test_entry() {
  opaque *p = nullptr;
  return Impl<opaque>::value + Impl<A>::value * 10 + Impl<B>::value * 100 + Impl<C>::value * 1000 +
         Impl<int>::value * 10000 + pick(p) * 100000 + make(p) * 1000000;
}
'''),
    ('partial-specialization-chosen-later', 4034242, r'''
#include <type_traits>
#include <memory>
template <class T, class = void>
struct Impl {
  static int value() { return 1; }
  int pad;
};
template <class T>
struct Impl<T, std::enable_if_t<T::kUnique>> {
  static int value() { return 2; }
  double pad[3];
};
struct opaque;
struct never;
using Later = Impl<opaque>;
extern Impl<opaque> *pointer;
Impl<never> *other;
int use(Impl<opaque> *p);
struct opaque {
  static constexpr bool kUnique = true;
};
int use(Impl<opaque> *p) { return p->value(); }
struct bio_st;
template <class T, class E = void>
struct DeleterImpl {};
template <class T>
struct Deleter {
  void operator()(T *p) { DeleterImpl<T>::Free(p); }
};
template <>
struct DeleterImpl<bio_st> {
  static void Free(bio_st *p);
};
template <class T>
struct DeleterImpl<T, std::enable_if_t<T::kDelete>> {
  static void Free(T *t) { t->~T(); }
};
template <class T>
using Ptr = std::unique_ptr<T, Deleter<T>>;
static int freed = 0;
struct key_st;
Ptr<key_st> make_key();
struct key_st {
  static constexpr bool kDelete = true;
  ~key_st() { freed += 4; }
};
static key_st one;
struct bio_st {
  int n;
};
void DeleterImpl<bio_st>::Free(bio_st *p) { freed += p->n; }
static bio_st bio = {30};
Ptr<key_st> make_key() { return Ptr<key_st>(&one); }
int cpp_test_entry() {
  Later l;
  int before = use(&l) + int(sizeof(Impl<opaque>)) * 10;
  {
    Ptr<bio_st> b(&bio);
    make_key();
  }
  return before + freed * 1000 + int(sizeof(*other)) * 1000000;
}
'''),
    ('base-that-returns-the-deriving-class', 4553, r'''
#include <string>
#include <cstring>
#include <string_view>
struct raw {
  const char *p;
  unsigned long n;
};
template <class Out>
struct Copy {
  static Out from(const char *s) { return buffer(s, strlen(s)); }
  static Out from(std::string_view s) { return buffer(s.data(), s.size()); }
  static Out from(std::string s);
  static Out buffer(const char *p, unsigned long n) { return Out(raw{p, n}); }
  template <class B>
  static Out buffer(const B &b) {
    return buffer(b.data(), b.size());
  }
};
class Slice : public Copy<Slice> {
  raw r_;

 public:
  Slice() = default;
  explicit Slice(const raw &r) : r_(r) {}
  ~Slice() {}
  Slice(Slice &&o) : r_(o.r_) {}
  Slice(const Slice &) = delete;
  int size() const { return int(r_.n); }
};
template <class Out>
Out Copy<Out>::from(std::string s) {
  return Out(raw{"zz", s.size() + 1});
}
int cpp_test_entry() {
  std::string s = "four";
  return Slice::from("abc").size() + Slice::from(std::string_view("12345")).size() * 10 +
         Slice::from(s).size() * 100 + Slice::buffer(s).size() * 1000;
}
'''),
    ('class-values-in-declarations', 10341815, r'''
struct U;
struct V {
  int v;
  V(U u);
  V(U u, int k);
  V(const V &) = default;
  V(int) = delete;
};
struct D;
template <int N>
constexpr D from(long v, char (&)[N]);
template <class T>
D make(T t);
template <class T>
int take(D d, T t);
constexpr D plain(long v);
struct F {
  ~F();
  int w;
  F(int);
  F(const F &);
};
struct G;
struct H : virtual F {
  int h;
  H(G g);
};
struct U {
  int a, b;
};
struct D {
  long lo;
  constexpr D(long l) : lo(l) {}
  constexpr long twice() const { return lo * 2; }
};
struct G {
  F f;
  int z;
  G(int n) : f(n), z(n + 1) {}
};
template <int N>
constexpr D from(long v, char (&)[N]) {
  return D(v * N);
}
template <class T>
D make(T t) {
  return D(t + 1);
}
template <class T>
int take(D d, T t) {
  return d.lo * t;
}
constexpr D plain(long v) { return D(v); }
V::V(U u) : v(u.a * 10 + u.b) {}
V::V(U u, int k) : v(u.a * k) {}
int gone;
F::~F() { gone += w; }
F::F(int n) : w(n) {}
F::F(const F &f) : w(f.w) {}
H::H(G g) : F(g.f), h(g.z) {}
int cpp_test_entry() {
  U u = {3, 4};
  V v(u), w(u, 5), x = u;
  char three[3];
  int r = v.v + w.v * 100 + x.v * 10000 + from(7, three).twice() * 3 + make(5L).lo + take(D(6), 2);
  {
    H h(G(9));
    r += h.h * 1000000 + h.w;
  }
  return r + gone * 7 + plain(2).lo;
}
'''),
    ('outside-definitions-that-await-a-class', 11341, r'''
struct Late;
template <class H>
struct State {
  int v;
  State(H s);
  State();
  operator H() const;
  H twice(H s) const;
  static H make(int k);
  int late(Late l) const;
  H self(int k);
};
struct Mine : State<Mine> {
  int w;
  Mine(int k) {
    v = k;
    w = k * 2;
  }
  int all() const { return v * 100 + w; }
};
template <class H>
State<H>::State(H s) : v(s.v + 1) {}
template <class H>
State<H>::State() : v(0) {}
template <class H>
State<H>::operator H() const {
  return H(v + 1);
}
template <class H>
H State<H>::twice(H s) const {
  return H(s.v * 2 + v);
}
template <class H>
H State<H>::make(int k) {
  return H(k);
}
struct Late {
  int k;
};
template <class H>
int State<H>::late(Late l) const {
  return l.k * v;
}
template <class H>
H State<H>::self(int k) {
  return static_cast<H &>(*this);
}
struct Again : State<Again> {
  int w;
  Again(int k) {
    v = k;
    w = k * 3;
  }
  int all() const { return v * 100 + w; }
};
int cpp_test_entry() {
  Mine m(3);
  Again a(4);
  Late l = {5};
  State<Again> s(a);
  State<Mine> t(m);
  Again b = s;
  return m.twice(m).all() * 3 + a.twice(a).all() * 5 + Mine::make(6).all() + Again::make(7).all() + a.late(l) +
         m.late(l) + s.v + t.v + b.all() + a.self(1).all();
}
'''),
    ('function-types-with-later-classes', 51015805, r'''
template <class S>
struct Ref;
template <class R, class... A>
struct Ref<R(A...)> {
  void *o;
  R (*f)(void *, A...);
  R operator()(A... a) const { return f(o, static_cast<A &&>(a)...); }
};
struct State {
  int v;
  State(State &&) = default;
  State &operator=(State &&) = default;
  State(const State &) = delete;
  State() : v(1), next(nullptr), run(nullptr), all(nullptr), mem(nullptr) {}
  State (*next)(State);
  State (*run)(State s, Ref<void(State, Ref<void(State &)>)>);
  int (*all)(State &&, const State *);
  State (State::*mem)(int);
  State add(int k) {
    State r;
    r.v = v + k;
    return r;
  }
};
struct Big {
  long a, b, c;
  Big (*f)(Big, int);
  Big *self;
};
struct Dtor {
  int v;
  Dtor(int k) : v(k), f(nullptr) {}
  Dtor(const Dtor &o) : v(o.v + 1), f(o.f) {}
  ~Dtor() {}
  int (*f)(Dtor);
};
State twice(State s) {
  State r;
  r.v = s.v * 2;
  return r;
}
void inner(void *o, State &s) { s.v += *(int *)o; }
void outer(void *o, State s, Ref<void(State &)> f) {
  f(s);
  *(int *)o = s.v;
}
State run(State s, Ref<void(State, Ref<void(State &)>)> f) {
  int k = 40;
  State c;
  c.v = s.v;
  f(static_cast<State &&>(c), Ref<void(State &)>{&k, inner});
  return static_cast<State &&>(s);
}
int all(State &&a, const State *b) { return a.v * b->v; }
Big big(Big b, int k) {
  b.a += k;
  b.c = b.a * b.b;
  return b;
}
int dtor(Dtor d) { return d.v; }
int cpp_test_entry() {
  State s;
  s.next = twice;
  s.v = 5;
  State t = s.next(static_cast<State &&>(s));
  t.run = run;
  int got = 0;
  t.v += 1;
  State u = t.run(static_cast<State &&>(t), Ref<void(State, Ref<void(State &)>)>{&got, outer});
  u.all = all;
  u.mem = &State::add;
  State w = (u.*u.mem)(3);
  int r = u.all(static_cast<State &&>(w), &u);
  Big b = {1, 2, 3, big, nullptr};
  b.self = &b;
  Big c = b.f(b, 4);
  Big d = c.self->f(c, 5);
  Dtor x(7);
  x.f = dtor;
  return got * 1000003 + r * 101 + (int)(c.c * 7 + d.c) + x.f(x);
}
'''),
    ('virtual-functions-with-later-classes', 67113611, r'''
extern "C" int printf(const char *, ...);
class Dur;
int log_ = 0;
class Stamp {
 public:
  class Source {
   public:
    virtual Stamp now() = 0;
    virtual void clear() { log_ += 1; }
    virtual Dur since(Stamp s, int k) = 0;
    virtual Stamp *self(Stamp *p) { return p; }

   protected:
    ~Source() = default;
  };
  class Fixed : public Source {
   public:
    explicit Fixed(long v) : v_(v) {}
    Stamp now() override { return Stamp(v_); }
    Dur since(Stamp s, int k) override;
    Stamp twice() { return Stamp(now().v + v_); }

   private:
    long v_;
  };
  class Name {
   public:
    static Name make(long k) { return Name(k); }
    class Factory {
     public:
      Factory(long k) : k(k) {}
      Name create() { return Name(k); }
      Stamp stamp(Name n) const { return Stamp(n.k + k); }
      long k;
    };
    long k;

   private:
    explicit Name(long k) : k(k) {}
  };
  constexpr Stamp(long v) : v(v) {}
  long v;
};
class Dur {
 public:
  Dur(long a, long b, long c) : a(a), b(b), c(c) {}
  Dur(const Dur &o) : a(o.a + 1), b(o.b), c(o.c) {}
  ~Dur() { log_ += 10; }
  long a, b, c;
};
Dur Stamp::Fixed::since(Stamp s, int k) { return Dur(s.v, v_, k); }
struct Big;
struct Tiny;
struct Base {
  virtual Big big(Tiny t, Big *b);
  virtual int n(Big, Tiny) = 0;
  virtual ~Base() {}
  Big *b0(Big *b) { return b; }
  int plain(int x) { return other(x) + 1; }
  virtual int other(int x) { return x * 2; }
};
struct Big {
  long v[5];
};
struct Tiny {
  char c;
};
Big Base::big(Tiny t, Big *b) {
  (void)t;
  return *b0(b);
}
struct Der : Base {
  int n(Big b, Tiny t) override { return b.v[2] + t.c; }
  Big big(Tiny t, Big *b) override {
    Big r = Base::big(t, b);
    r.v[2] += t.c;
    return r;
  }
  int other(int x) override { return x * 3; }
};
template <class T>
struct W {
  struct V {
    virtual W get(T t) const { return W(t + d); }
    virtual ~V() {}
    T d;
    V(T d) : d(d) {}
  };
  T t;
  explicit W(T t) : t(t) {}
};
template <class T>
struct Node;
template <class T>
struct Shape {
  virtual Node<T> node(T t) = 0;
  virtual T area(Node<T> n) { return n.t * 2; }
};
template <class T>
struct Node {
  T t;
  Node(T t) : t(t) {}
  Node(const Node &o) : t(o.t + 1) {}
};
template <class T>
struct Sq : Shape<T> {
  Node<T> node(T t) override { return Node<T>(t * t); }
};
int use(Stamp::Source &s) {
  s.clear();
  Dur d = s.since(s.now(), 7);
  return s.now().v * 100 + d.a * 10 + d.b + d.c;
}
int use(Base &b) {
  Big x = {{1, 2, 3, 4, 5}};
  Tiny t = {4};
  Big y = b.big(t, &x);
  return b.n(y, t) * 10 + b.plain(5);
}
int cpp_test_entry() {
  int r;
  {
    Stamp::Fixed f(12);
    r = use(f) + f.twice().v;
    Stamp::Name::Factory k(5);
    r += k.create().k * 1000 + k.stamp(k.create()).v;
  }
  Der d;
  r = r * 7 + use(d);
  W<int>::V v(8);
  const W<int>::V &q = v;
  r = r * 3 + q.get(4).t;
  Sq<long> s;
  Shape<long> &p = s;
  r = r * 5 + p.node(3).t + p.area(Node<long>(6));
  return r * 100 + log_;
}
'''),
    ('specializations-with-the-class-itself', 199070, r'''
#include <new>
template <class T>
struct Maybe {
  bool set;
  union {
    T value;
    char none;
  };
  Maybe() : set(false), none(0) {}
  Maybe(const T &v) : set(true), value(v) {}
  Maybe(const Maybe &o) : set(o.set), none(0) {
    if (set) new (&value) T(o.value);
  }
  ~Maybe() {
    if (set) value.~T();
  }
};
int live;
template <class T>
struct Pair {
  T first, second;
};
struct Node {
  int key;
  explicit Node(int k) : key(k) { ++live; }
  Node(const Node &o) : key(o.key) { ++live; }
  Node(Pair<Node> *p, int) : key(p->first.key + p->second.key) { ++live; }
  Node(Pair<Node> p, long) : key(p.first.key * p.second.key) { ++live; }
  ~Node() { --live; }
  static Maybe<Node> make(int k) {
    if (k > 0) return Node(k);
    return {};
  }
  Maybe<Node> next() const { return Node(key + 1); }
  int sum(Maybe<Node> other) const { return other.set ? key + other.value.key : key; }
  Pair<Node> twice() const { return {*this, Node(key * 2)}; }
  operator Pair<Node>() const { return {*this, Node(key + 9)}; }
  Maybe<Node> later(int);
  struct Inner {
    Maybe<Node> hold(const Node &n) { return n; }
    int plus(Pair<Node> p) { return p.first.key + p.second.key; }
  };
  friend int peek(Maybe<Node> m) { return m.set ? m.value.key : -1; }
};
Maybe<Node> Node::later(int d) { return Node(key + d); }
struct Shape {
  int k;
  virtual Pair<Shape> both(int d) {
    Shape s;
    s.k = k + d;
    return {*this, s};
  }
  virtual int take(Pair<Shape> p) { return p.first.k + p.second.k; }
};
template <class T>
struct Tree {
  T key;
  explicit Tree(T k) : key(k) {}
  Tree(Pair<Tree> p, int) : key(p.first.key - p.second.key) {}
  Maybe<Tree> up() { return Tree(key + 5); }
  virtual Pair<Tree> two() { return {Tree(key), Tree(key + 1)}; }
  int count(Pair<Tree> p) { return p.first.key + p.second.key; }
};
int cpp_test_entry() {
  int r = 0;
  {
    Node n(4);
    r = n.sum(Node::make(3)) + n.sum(Node::make(-3)) + n.next().value.key;
    Maybe<Node> m = n;
    r = r * 3 + peek(m) + peek(n.later(6)) + peek(Node::make(0));
    Pair<Node> p = n.twice();
    r = r * 3 + p.first.key + p.second.key + Node(&p, 1).key + Node(p, 1L).key;
    Pair<Node> q = n;
    r = r * 3 + q.second.key;
    Node::Inner in;
    r = r * 3 + in.hold(n).value.key + in.plus(p);
  }
  Shape s;
  s.k = 2;
  r = r * 3 + s.take(s.both(5));
  Tree<int> t(7);
  r = r * 3 + t.up().value.key + t.count(t.two()) + Tree<int>(t.two(), 1).key;
  return r * 10 + live;
}
'''),
    ('results-used-in-default-values', 31360, r'''
int live = 0;
struct Str {
  const char *p;
  Str(const char *q) : p(q) { ++live; }
  Str(const Str &o) : p(o.p) { ++live; }
  Str(Str &&o) : p(o.p) {
    o.p = "z";
    ++live;
  }
  ~Str() { --live; }
};
struct B {
  static Str unknown() { return "unknown"; }
  Str named() const { return Str(n); }
  static Str later();
  const char *const n;
  Str t{unknown()};
  Str u = named();
  int k = unknown().p[2] + later().p[1];
  B(const char *p) : n(p) {}
  int def(const Str &s = unknown(), int w = later().p[0]) const { return s.p[1] + w; }
  static B make() { return B("made"); }
};
Str B::later() { return "later"; }
template <class T>
struct P {
  T *p;
  int j;
  explicit P(T *q, int i) : p(q), j(i) { ++live; }
  P(P &&o) : p(o.p), j(o.j + 1) {
    o.p = 0;
    ++live;
  }
  ~P() { --live; }
};
template <class T, class U = int>
struct R {
  int v = 4;
  P<T> Ref() { return P<T>(static_cast<T *>(this), 1); }
  template <class S>
  P<S> As() {
    return P<S>(static_cast<S *>(this), 2);
  }
};
struct Tr : R<Tr> {
  virtual int f() = 0;
  P<Tr> Ref() { return R<Tr>::Ref(); }
  template <typename T>
  P<T> As() {
    return R<Tr>::As<T>();
  }
  template <typename T>
  P<T> Decl();
};
template <typename T>
P<T> Tr::Decl() {
  return P<T>(static_cast<T *>(this), 5);
}
struct Sub : Tr {
  int f() override { return v * 3; }
  int g() { return 100; }
};
int cpp_test_entry() {
  int r = 0;
  {
    B b("abc");
    r = b.t.p[0] + b.u.p[1] * 2 + b.k * 3 + b.def() + b.def("xyz", 1) * 2 + B::make().n[1];
  }
  Sub s;
  {
    auto p = s.As<Sub>();
    auto q = s.Ref();
    auto d = s.Decl<Sub>();
    r = r * 2 + p.p->g() + p.j * 10 + q.p->f() + q.j + d.j * 7;
  }
  return r * 10 + live;
}
'''),
    ('pointers-to-undefined-classes-in-constants', 1001, r'''
#include <type_traits>
#include <atomic>
#include <pthread.h>
#include <stdint.h>
extern "C" int printf(const char *, ...);
class SM {
 public:
  constexpr SM() = default;
  SM(const SM &) = delete;
  SM &operator=(const SM &) = delete;
  int lock() { return pthread_rwlock_wrlock(&lock_); }

 protected:
  pthread_rwlock_t lock_ = PTHREAD_RWLOCK_INITIALIZER;
};
template <typename T>
class Atomic {
 public:
  static_assert(std::is_integral_v<T> || std::is_pointer_v<T>);
  constexpr Atomic() = default;
  constexpr Atomic(T t) : v_(t) {}
  Atomic(const Atomic &) = delete;
  Atomic &operator=(const Atomic &) = delete;
  T load() const { return v_.load(std::memory_order_acquire); }

 private:
  std::atomic<T> v_;
};
struct Funcs;
struct Ex {
  explicit constexpr Ex(bool w = false) : num_reserved(w ? 1 : 0) {}
  SM lock;
  Funcs *funcs = nullptr, *last = nullptr;
  Atomic<uint32_t> num_funcs = 0;
  uint8_t num_reserved = 0;
};
static Ex a(true);
static Ex b(/*with=*/false);
Ex c;
int cpp_test_entry() {
  return a.num_reserved * 1000 + b.num_reserved * 100 + c.num_funcs.load() * 10 + (a.funcs == nullptr) +
         a.lock.lock() + c.lock.lock();
}
'''),
    ('calls-of-members-with-later-classes', 3751, r'''
template <class T> struct Shared { T *at; Shared(T *p) : at(p) {} Shared(const Shared &o) : at(o.at) {} ~Shared() {} };
template <class T> struct Weak { T *at; Weak() : at(0) {} Weak(const Shared<T> &s) : at(s.at) {} Weak(const Weak &o) : at(o.at) {} ~Weak() { } };
struct View { const char *text; long size; };
class Holder {
 public:
  struct Result {  int value; int tail[1]; };
  struct Context; typedef Result (*Sign)(View data, int kind, void *user, Weak<Context> context);
  typedef int (*Cancel)(Weak<Context>);
  Holder(Sign s) : sign(s) {}
  struct Context { int k; };
  int run();
 private:
  Sign sign;
};
int Holder::run() {
  Context c{5};
  Shared<Context> shared(&c);
  Result r = sign(View{"abc", 3}, 7, &c, shared);
  return r.value;
}
Holder::Result real(View d, int k, void *u, Weak<Holder::Context> w) {
  Holder::Result r{}; r.value = d.size * 1000 + k * 100 + w.at->k * 10 + (u == w.at); return r;
}
int cpp_test_entry() { return Holder(real).run(); }
'''),
)
VALID = (
    'struct S; typedef S (*F)(S); struct H { F f; }; int g(H *h) { return h->f != nullptr; }',
    'struct S; void g(S (*f)(S)); struct S { int a; long b, c; }; void g(S (*f)(S)) { S s = f(S{1, 2, 3}); }',
    'struct S; void g(S (*f)(S)); struct S { int a; long b, c; }; S h(S s) { return s; } void k() { g(h); }',
    'struct S; extern S (*p)(S); struct S { int a; long b, c; }; S (*p)(S) = nullptr; int k() { return '
    'p(S{1, 2, 3}).a; }',
    'struct S { S(S &&); int (*f)(S); }; int k(S &s) { return s.f(static_cast<S &&>(s)); }',
    'template <class T> struct S { T v; T (*f)(S); S (*g)(S, S *); }; int k(S<int> s) { return s.f(s) + '
    's.g(s, &s).v; }',
    'template <class T> struct S { T v; S (*g)(S); struct In { In (*h)(In, S); int z; } i; }; int k(S<int> '
    's) { return s.i.h(s.i, s).z; }',
    'struct S { int (*f)(S) = nullptr; int g() { return f(*this); } }; int k() { return S().g(); }',
    'struct A { virtual ~A(); struct B { int (*f)(A, B); } b; }; int k(A &a) { return a.b.f(a, a.b); }',
    'struct B; struct A { virtual B f(); virtual int h(B) = 0; }; int g(A *a) { return a != 0; }',
    'struct B; struct A { A(); virtual B f(); }; A::A() {} struct B { int x; }; B A::f() { return B(); }',
    'struct B; struct A { A() {} virtual B f(); }; struct B { int x; ~B(); }; B A::f() { return B(); } int '
    'g() { A a; return a.f().x; }',
    'struct B; struct A { virtual int f(B) = 0; }; struct D : A { int f(B) final; }; struct B { int v; }; '
    'int D::f(B b) { return b.v; } int g() { D d; B b = {3}; A &a = d; return a.f(b); }',
    'struct B; struct A { virtual B f(); }; A *p;',
    'struct B; struct A { A() {} virtual B f(); }; A a;',
    'struct U { struct V { virtual U u() { return U(); } }; int x = 4; }; int g() { return U::V().u().x; }',
    'struct U { struct V { U u() { return U(); } }; int x = 4; }; int g() { return U::V().u().x; }',
    'struct U { struct V { U u(U a, int k) { a.x += k; return a; } }; int x = 4; ~U() {} }; int g() { U u; '
    'return U::V().u(u, 3).x; }',
    'struct U { struct V { virtual U u(U a, int k) = 0; }; struct W : V { U u(U a, int k) { a.x += k; '
    'return a; } }; int x = 4; ~U() {} U(const U &); U(); }; int g(U::V &v) { U u; return v.u(u, 3).x; }',
    'struct F { int (*p)(); void *q; }; struct S { int v; S(); S(S &&); ~S(); }; template <class T> struct '
    'P { template <S (*M)(S, bool, F)> static int f(S *s, F e) { return M(static_cast<S &&>(*s), true, '
    'e).v; } template <class W> static int g(S *s, F e) { return f<W::m>(s, e); } }; struct W { static S '
    'm(S, bool, F); }; int h(S *s, F e) { return P<int>::g<W>(s, e); }',
    'struct F { int (*p)(); void *q; }; struct S { int v; S(); S(S &&); ~S(); }; template <class T> struct '
    'P { template <class U, U (*M)(S, bool, F)> static int f(S *s, F e) { U u = M(static_cast<S &&>(*s), '
    'true, e); return sizeof(u); } }; long m(S, bool, F); int h(S *s, F e) { return P<int>::f<long, m>(s, e); }',
    'struct F { int (*p)(); void *q; }; template <F (*M)(F)> int f(F e) { return M(e).p(); } F m(F); int '
    'h(F e) { return f<m>(e); }',
    'struct F { int (*p)(); void *q; }; template <class T> int f(F (*M)(F, T), F e) { return M(e, 1).p(); '
    '} F m(F, int); int h(F e) { return f<int>(m, e); }',
    'struct F { int (*p)(); void *q; }; template <class T> struct A { typedef F (*M)(F, T); template <M X> '
    'static int f(F e) { return X(e, 1).p(); } }; F m(F, int); int h(F e) { return A<int>::f<m>(e); }',
    'template <class T> struct P { T v; }; struct S { int k; P<S> f(int); }; P<S> S::f(int) { return '
    '{*this}; } int g(S &s) { return s.f(3).v.k; }',
    'template <class T> struct P { T v; }; struct S { int k; P<S> f(int) { return {*this}; } }; int g(S '
    '&s) { return s.f(3).v.k; }',
    'template <class T> struct P { T v; }; struct S { int k; int f(P<S> p) { return p.v.k; } }; int g(S '
    '&s) { return s.f({s}); }',
    'template <class T> struct P { T v; }; struct S { int k; static P<S> f(int) { return {S{3}}; } }; int '
    'g() { return S::f(3).v.k; }',
    'template <class T> struct P { T v; }; struct S { int k; friend P<S> f(S s) { return {s}; } }; int g(S '
    '&s) { return f(s).v.k; }',
    'template <class T> struct P { T v; }; struct S { int k; friend int f(P<S> s) { return s.v.k; } }; int '
    'g(S &s) { P<S> p{s}; return f(p); }',
    'template <class T> struct P { T v; }; struct S { int k; virtual P<S> f(int) { return {*this}; } }; '
    'int g(S &s) { return s.f(3).v.k; }',
    'template <class T> struct P { T v; }; template <class T> struct S { T k; P<S> f(int) { return '
    '{*this}; } int h(P<S> p) { return p.v.k; } }; int g(S<int> &s) { return s.h(s.f(3)); }',
    'template <class T> struct P { T v; }; struct S { int k; struct N { P<S> f(S &s) { return {s}; } }; }; '
    'int g(S &s, S::N &n) { return n.f(s).v.k; }',
    'template <class T> struct P { T v; }; struct S { int k; S(P<S> *p); explicit S(P<S> p, int) : '
    'k(p.v.k) {} }; int g(P<S> &p) { return S(p, 3).k; }',
    'template <class T> struct P { T v; }; struct S { int k; operator P<S>() { return {*this}; } }; int '
    'g(S &s) { P<S> p = s; return p.v.k; }',
    'template <class T> struct P { T v; }; struct S { int k; P<S> operator+(P<S> p) { p.v.k += k; return '
    'p; } }; int g(S &s, P<S> &p) { return (s + p).v.k; }',
    'template <class T> struct P { T v; ~P() {} }; struct S { int k; P<S> f(int) { return {*this}; } P<S> '
    'h() { return f(3); } }; int g(S &s) { return s.h().v.k; }',
    'template <class T> struct P { T v; }; struct S { int k; S(P<S> *p); }; int g(P<S> &p) { return p.v.k; }',
    'struct S { int k; virtual int f(int) { return 3; } }; template <class T> struct P { T v; }; P<S> h(S '
    '&s) { return {s}; }',
    'struct S { int k; S(int); }; template <class T> struct P { T v; }; int h(P<S> s) { return s.v.k; } '
    'int g(P<S> &s) { return h(s); }',
    'struct S { int k; S(int); S(struct P p, int); }; struct P { S v; }; S::S(P p, int) : k(p.v.k) {} ',
    'struct S { int k; virtual int f(int) { return 3; } }; struct P { S v; }; P h(S &s) { return {s}; }',
    'struct S { int k; virtual int f(int) { return 3; } }; struct P { S v[2]; }; int h(P p) { return '
    'p.v[1].k; } int g(P &p) { return h(p); }',
    'struct B {}; struct S : virtual B { int k; }; struct P { S v; }; int h(P p) { return p.v.k; } int g(P '
    '&p) { return h(p); }',
    'struct S { int k; virtual int f(int) { return 3; } }; struct P : S { int m; }; int h(P p) { return '
    'p.m; } int g(P &p) { return h(p); }',
    'struct S { int k; virtual int f(int) { return 3; } }; struct Q { S s; }; struct P : Q { int m; }; int '
    'h(P p) { return p.m; } int g(P &p) { return h(p); } P make() { return P(); }',
    'template <class T> struct P { T v; }; struct T0; P<T0> f(); struct T0 { int a; }; int g() { return '
    'f().v.a; }',
    'template <class T> struct P { T v; }; struct T0; int f(P<T0>); struct T0 { int a; }; int g(P<T0> &p) '
    '{ return f(p); }',
    'template <class T> struct P { T v; }; struct S { struct N; P<N> f() { return {{3}}; } struct N { int '
    'a; }; }; int g(S &s) { return s.f().v.a; }',
    'template <class T> struct P { T v; }; template <class T> struct S { T k; virtual P<S> f(int) { return '
    '{*this}; } }; int g(S<int> &s) { return s.f(3).v.k; }',
    'template <class T> struct P { T v; }; template <class T> struct S { T k; explicit S(int a) : k(a) {} '
    'S(P<S> p, int) : k(p.v.k) {} }; int g() { S<int> a(3); P<S<int>> p{a}; return S<int>(p, 3).k; }',
    'template <class T> struct P { typename T::none v; }; template <class T> struct S { T k; P<S> f() { '
    'return {}; } }; int g() { S<int> a{3}; return a.k; }',
    'template <class T> struct P { T v; }; struct S { int k; P<S> f(int a = 3) noexcept { return {S{a}}; } '
    'int h() { return f().v.k; } int m = f(4).v.k; };',
    'template <class T> struct P { T v; }; struct S { int k; static constexpr P<S> f(int a) { return '
    '{S{a}}; } }; static_assert(S::f(3).v.k == 3, "");',
    'struct Str { char *p; Str(const char *); Str(const Str &); Str(Str &&); ~Str(); }; struct B { static '
    'Str u() { return "x"; } Str t{u()}; B(); }; B::B() {}',
    'struct Str { char *p; Str(const char *); Str(const Str &); Str(Str &&); ~Str(); }; struct B { static '
    'Str u() { return "x"; } Str t = u(); B() {} }; B b;',
    'struct Str { char *p; Str(const char *); Str(const Str &); Str(Str &&); ~Str(); }; struct B { Str u() '
    '{ return "x"; } Str t = u(); B() {} }; B b;',
    'struct Str { char *p; Str(const char *); Str(const Str &); Str(Str &&); ~Str(); }; struct B { B(int) '
    '{} static Str u() { return "x"; } int k = u().p == nullptr; B() {} }; B b;',
    'struct Str { char *p; Str(const char *); Str(const Str &); Str(Str &&); ~Str(); }; struct B { void '
    'f(const Str &s = u()) {} static Str u() { return "x"; } }; void f(B b) { b.f(); }',
    'struct Str { char *p; Str(const char *); Str(const Str &); Str(Str &&); ~Str(); }; struct B { virtual '
    '~B() = 0; virtual int f() = 0; protected: static Str u() { return "x"; } const char *const n; Str '
    't{u()}; B(const char *p) : n(p) {} }; struct C : B { int f() override { return 3; } C() : B("a") {} };',
    'template <class T> struct P { T *p; P() : p(0) {} ~P() {} }; template <class T, class U = int> struct '
    'R { P<T> Ref() { return P<T>(); } template <class S> P<S> As() { return P<S>(); } }; struct Tr : '
    'R<Tr> { P<Tr> Ref() { return R<Tr>::Ref(); } template <class T> P<T> As() { return R<Tr>::As<T>(); } '
    '}; int f(Tr &t) { return t.As<int>().p == 0; }',
    'template <class T> struct P { T *p; P() : p(0) {} ~P() {} }; template <class T, class U = int> struct '
    'R { protected: P<T> Ref() { return P<T>(); } template <class S> P<S> As() { return P<S>(); } }; '
    'struct Tr : R<Tr> { using R<Tr>::R; struct Tag {}; static int n() { return 3; } P<Tr> Ref() { return '
    'R<Tr>::Ref(); } template <class T> P<T> As() { return R<Tr>::As<T>(); } virtual int k() = 0; }; int '
    'f(Tr &t) { return t.As<int>().p == 0; }',
    'template <class T> struct P; struct Tr { P<Tr> Ref(); template <class T> P<T> As(); }; template '
    '<class T> struct P { T *p; P() : p(0) {} ~P() {} }; int f(Tr &t) { return t.As<int>().p == 0; }',
    'template <class T> struct P { T *p; P() : p(0) {} ~P() {} }; struct Tr { template <typename T> P<T> '
    'As() { return P<T>(); } virtual int k() = 0; }; int f(Tr &t) { return t.As<int>().p == 0; }',
    '#include <memory>\n'
    'namespace n { template <class T> struct Del { void operator()(T *p); }; template <class T> using UP = '
    'std::unique_ptr<T, Del<T>>; } typedef struct bio B; extern "C" int bfree(B *); extern "C" int bup(B '
    '*); extern "C++" { namespace n { inline UP<B> Up(B *b) { if (b != nullptr) bup(b); return UP<B>(b); } } }',
    '#include <memory>\n'
    'namespace n { namespace internal { template <class T, class E = void> struct DeleterImpl {}; struct '
    'Deleter { template <class T> void operator()(T *p) { DeleterImpl<T>::Free(p); } }; } template <class '
    'T> using UP = std::unique_ptr<T, internal::Deleter>; } typedef struct bio B; extern "C" int bup(B *); '
    'extern "C" int bfree(B *); extern "C++" { namespace n { namespace internal { template <> struct '
    'DeleterImpl<B> { static void Free(B *p) { bfree(p); } }; } inline UP<B> Up(B *b) { if (b != nullptr) '
    'bup(b); return UP<B>(b); } } }',
    'struct D { ~D(); D(int); D(const D &); }; inline D up(int b) { return D(b); }',
    'struct D { ~D(); D(int); D(const D &); }; extern "C++" { inline D up(int b) { return D(b); } }',
    'struct D { ~D(); D(int); D(const D &); }; extern "C++" { namespace n { inline D up(int b) { return '
    'D(b); } } }',
    'struct D { ~D(); D(int); D(const D &); }; extern "C" { inline D up(int b) { return D(b); } }',
    'struct D { ~D(); D(int); D(const D &); }; extern "C" { extern "C++" { inline D up(int b) { return '
    'D(b); } } }',
    'struct D { ~D(); D(int); D(const D &); }; extern "C" { extern "C++" { inline D up(const D &b) { '
    'return b; } } }',
    'struct D { ~D(); D(int); D(D &&); }; extern "C++" { inline D up(int b) { return D(b); } }',
    'template <class T> struct D { ~D(); D(T); D(D &&); }; extern "C++" { inline D<int> up(int b) { return '
    'D<int>(b); } }',
    'template <class T> struct D { ~D(); explicit D(T); D(D &&); D(const D &) = delete; template <class U> '
    'D(D<U> &&); }; inline D<int> up(int b) { return D<int>(b); }',
    '#include <memory>\n'
    'template <class T> struct Del { void operator()(T *p); }; inline std::unique_ptr<int, Del<int>> '
    'up(int *b) { return std::unique_ptr<int, Del<int>>(b); }',
    '#include <memory>\n'
    'template <class T> struct Del { void operator()(T *p); }; std::unique_ptr<int, Del<int>> up(int *b);',
    '#include <memory>\n'
    'template <class T> struct Del { void operator()(T *p); }; std::unique_ptr<int, Del<int>> up(int *b) { '
    'return std::unique_ptr<int, Del<int>>(b); }',
    '#include <memory>\nstd::unique_ptr<int> up(int *b) { return std::unique_ptr<int>(b); }',
    '#include <memory>\n'
    'typedef struct bio B; template <class T> struct Del { void operator()(T *p); }; std::unique_ptr<B, '
    'Del<B>> up(int *b);',
    '#include <memory>\n'
    'typedef struct bio B; template <class T> struct Del { void operator()(T *p); }; inline '
    'std::unique_ptr<B, Del<B>> up(B *b) { return std::unique_ptr<B, Del<B>>(b); }',
    '#include <memory>\n'
    'template <class T> struct Del { void operator()(T *p); }; template <class T> using UP = '
    'std::unique_ptr<T, Del<T>>; inline UP<int> up(int *b) { return UP<int>(b); }',
    '#include <memory>\n'
    'template <class T> struct Del { void operator()(T *p); }; template <class T> using UP = '
    'std::unique_ptr<T, Del<T>>; namespace n { inline UP<int> up(int *b) { return UP<int>(b); } }',
    '#include <memory>\n'
    'struct Del { void operator()(int *p); }; namespace n { inline std::unique_ptr<int, Del> Up(int *b) { '
    'return std::unique_ptr<int, Del>(b); } }',
    'template <class T> struct D { ~D(); D(T); D(D &&); }; namespace n { inline D<int> up(int b) { return '
    'D<int>(b); } }',
    'template <class T> struct D { ~D(); D(T); D(D &&); }; namespace n { D<int> up(int b); }',
    'struct Q {}; template <class T> struct D { T t; D(int); D(D &&); }; namespace n { D<Q> up(int b) { '
    'return D<Q>(b); } }',
    'struct B; template <class T> struct Del { void operator()(T *p); }; template <class T, class D> '
    'struct UP { T *p; UP(T *); ~UP(); }; UP<B, Del<B>> up(B *b) { return UP<B, Del<B>>(b); }',
    'struct B; template <class T> struct Del { void operator()(T *p); }; template <class T, class D> '
    'struct UP { T *p; UP(T *); ~UP(); }; UP<B, Del<B>> up(B *b); int f(B *b) { return up(b).p != nullptr; }',
    'struct B; template <class T> struct Del { void operator()(T *p); }; template <class T, class D> '
    'struct UP { T *p; UP(T *); ~UP(); }; int up(UP<B, Del<B>> b) { return b.p != nullptr; }',
    'struct B; template <class T> struct Del { void operator()(T *p); }; template <class T, class D> '
    'struct UP { T *p; UP(T *); ~UP(); }; struct S { UP<B, Del<B>> up(B *b) { return UP<B, Del<B>>(b); } '
    'S(UP<B, Del<B>> q) : p(q.p) {} S(int, UP<B, Del<B>> q); B *p; };',
    'struct B; template <class T> struct Del { void operator()(T *p); }; template <class T, class D> '
    'struct UP { T *p; UP(T *); ~UP(); }; struct S { S(UP<B, Del<B>> q); int g(UP<B, Del<B>> q) { return '
    'q.p != nullptr; } }; S::S(UP<B, Del<B>> q) {} S h(B *b) { return S(b); }',
    'struct S { struct L; virtual L get(int a) { return {a}; } struct L { int v; }; };',
    'template<class T>struct S;template<class T>struct B{virtual int f(S<T>s){return 0;}};template<class '
    'T>struct S:B<T>{T*p;};int f(){S<int>s;return 0;}',
    'struct S { struct L; virtual L get(int a) = 0; virtual ~S(); struct L { int v; }; }; struct D : S { L '
    'get(int a) override { return {a}; } }; int f() { D d; return d.get(3).v; }',
    'struct S { struct L; virtual int get(L a) const { return a.v; } struct L { int v; }; }; int f() { S '
    's; return s.get({4}); }',
    'struct S{int x;};bool f(){return &S::x == 0;}',
    'struct S; template<class J> struct T { void f(J j, S s); };',
    'struct S; struct T { template<class J> void f(J j, S s); };',
    'struct T { struct S; template<class J> void f(J j, S s) {} struct S {}; };',
    'struct T { struct S; template<class J> S f(J j) { return {j}; } struct S { int a; }; };',
    'template <class U> struct T { struct S; template<class J> void f(J j, S s) {} struct S {}; }; T<int> t;',
    'struct S { template<class J> void f(J j, S s) {} };',
    'struct S { template<class J> S f(J j) { return *this; } friend S g(S s) { return s; } template <class '
    'J> friend S h(J, S s) { return s; } };',
    'struct O { struct T { template<class J> void f(J j, O s) {} template <class J> T(J, O) {} }; };',
    'struct O { struct Q; struct T { template<class J> void f(J j, Q s) {} template <class J> T(J, Q) {} '
    'template <class J> Q g(J) { return Q(); } }; struct Q {}; };',
    'template <class U> struct O { struct Q; struct T { template<class J> void f(J j, Q s) {} template '
    '<class J> T(J, Q) {} template <class J> Q g(J) { return Q(); } }; struct Q {}; }; O<int> o;',
    'template <class U> struct O { struct Q; template <class J> static Q g(J, O) { return Q(); } struct Q '
    '{}; }; O<int> o; int f() { O<int>::g(1, o); return 0; }',
)
INVALID = (
    ('struct U; template <class T> U f(T); void g() { f(1); }',
     'cpp.incomplete-class'),
    ('struct U; template <class T> U f(T) { throw 1; } void g() { f(1); }',
     'cpp.incomplete-class'),
    ('struct S; typedef S (*F)(S &); int g(F f, S &s) { f(s); return 1; }',
     'cpp.incomplete-class'),
    ('struct S; typedef int (*F)(S); int g(F f, S &s) { return f(s); }',
     'cpp.incomplete-class'),
    ('struct S { S(S &&) = delete; int (*f)(S); }; int k(S &s) { return s.f(static_cast<S &&>(s)); }',
     'cpp.use-of-deleted-function'),
    ('struct B; struct A { virtual B f(); }; int g(A &a) { a.f(); return 0; }',
     'cpp.incomplete-class'),
    ('struct B; struct A { virtual B f() = 0; int g() { f(); return 1; } }; struct B {};',
     'cpp.incomplete-class'),
    ('struct B; struct A { virtual B f(); }; struct C : A { B f() override; }; struct D : A { int f() '
     'override; };',
     'cpp.invalid-override-return'),
    ('template <class T> struct P { T v; }; struct S { int k; P<S> v; };',
     'cpp.incomplete-class'),
    ('template <class T> struct P { T v; }; struct S { int k; P<S> f() { return {}; } int a[sizeof(P<S>)]; };',
     'cpp.incomplete-class'),
    ('template <class T> struct P { T v; }; struct T0; P<T0> f() { return {}; } struct T0 { int a; };',
     'cpp.incomplete-class'),
    ('template <class T> struct P { typename T::none v; }; template <class T> struct S { T k; P<S> f() { '
     'return {}; } }; int g() { S<int> a{3}; a.f(); return a.k; }',
     'cpp.no-member'),
    ('struct S{int x;};int f(){return sizeof(&S::x + 1);}',
     'cpp.invalid-operands'),
    ('struct S{int x;};bool f(){return &S::x == 1;}',
     'cpp.invalid-operands'),
    ('struct S{int x;};bool f(int *p){return &S::x == p;}',
     'cpp.invalid-operands'),
    ('struct S; struct T { template<class J> void f(J j, S s) {} };',
     'cpp.incomplete-class'),
    ('struct S; template<class J> void f(J j, S s) {}',
     'cpp.incomplete-class'),
    ('struct S; template<class J> S f(J j) { throw 1; }',
     'cpp.incomplete-class'),
    ('struct S; struct T { template<class J> S f(J j) { return j; } };',
     'cpp.incomplete-class'),
    ('struct S; struct T { template<class J> friend void f(J j, S s) {} };',
     'cpp.incomplete-class'),
    ('struct S; struct T { template<class J> T(J j, S s) {} };',
     'cpp.incomplete-class'),
    ('struct S; struct T { template<class J> T(J j, S s); }; template <class J> T::T(J j, S s) {}',
     'cpp.incomplete-class'),
    ('struct S; struct T { template<class J> void f(J j, S s); }; template <class J> void T::f(J j, S s) {}',
     'cpp.incomplete-class'),
    ('struct S; auto l = [](auto j, S s) {};',
     'cpp.incomplete-class'),
    ('struct S; template <class J> void f(J j) { S s; }',
     'cpp.incomplete-class'),
    ('struct S; template <class J> void f(J j) { sizeof(S); }',
     'cpp.incomplete-class'),
)
GAPS = (
    ('struct U; struct V { V(U u) {} };',
     'cpp.unsupported.class-value-abi'),
    ('struct U; struct V { V(U u); }; V::V(U u) {}',
     'cpp.unsupported.class-value-abi'),
    ('struct U; struct V { V(U u); }; void f(U &u) { V v(u); }',
     'cpp.unsupported.class-value-abi'),
    ('struct V { V(V v); };',
     'cpp.unsupported.class-value-abi'),
    ('struct S; S f(S); struct T { S (*p)(S); }; T t = {f}; struct S { int a; };',
     'cpp.unsupported.function-pointers'),
    ('struct B; struct A { virtual B f() { return B(); } }; struct B {};',
     'cpp.unsupported.class-value-abi'),
    ('struct B; struct X { virtual int x(); int v; }; struct A { virtual int f(B); int w; }; struct D : X, '
     'A { int f(B) override; }; struct B { int v; };',
     'cpp.unsupported.virtual-functions'),
    ('struct S{int x;};bool f(){return &S::x < &S::x;}',
     'cpp.unsupported.member-pointers'),
    ('struct S; template <class J> auto l = [](J j, S s) {}; struct S {}; void g() { l<int>(1, S{}); }',
     'cpp.unsupported.placeholder-types'),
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
