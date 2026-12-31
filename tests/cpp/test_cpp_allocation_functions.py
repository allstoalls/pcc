"""Allocation functions of classes, placement arguments and aligned storage.

N4659 [class.free], [expr.new], [expr.delete], [new.delete].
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
    ('class-allocation-functions', 78495, r'''
// Class allocation functions, N4659 [class.free], [expr.new], [expr.delete].
using size_t = decltype(sizeof(0));
extern "C" void *malloc(size_t);
extern "C" void free(void *);
long log_ = 0;
void note(long v) { log_ = log_ * 7 % 1000003 + v; }
struct Arena {
  char room[512];
  size_t used = 0;
  int calls = 0;
  void *take(size_t n) {
    void *p = room + used;
    used += (n + 15) / 16 * 16;
    ++calls;
    return p;
  }
};

struct A {
  int v;
  A(int x) : v(x) { note(1); }
  ~A() { note(2); }
  static void *operator new(size_t n) {
    note(long(n));
    return malloc(n);
  }
  static void operator delete(void *p) {
    note(3);
    free(p);
  }
};
struct B : A {
  long w;
  B(int x) : A(x), w(x + 1) {}
}; // Inherited functions, another size.
struct C {
  long v[3];
  void *operator new(size_t n) {
    note(n);
    return malloc(n);
  } // Static without the word.
  void operator delete(void *p, size_t n) {
    note(100 + n);
    free(p);
  }
};
struct D {
  int v = 5;
  ~D() {}
  static void *operator new[](size_t n) {
    note(n);
    return malloc(n);
  }
  static void operator delete[](void *p, size_t n) {
    note(200 + n);
    free(p);
  }
};
struct E {
  int v;
  static void *operator new[](size_t n) {
    note(n);
    return malloc(n);
  }
  static void operator delete[](void *p, size_t n) {
    note(300 + n);
    free(p);
  }
}; // A count without a destructor.
struct F {
  int v;
  F(int x) : v(x) {
    if (x < 0) throw x;
  }
  static void *operator new(size_t n, Arena &a) {
    note(4);
    return a.take(n);
  }
  static void operator delete(void *, Arena &a) {
    note(5);
    a.calls += 10;
  }
  static void *operator new(size_t n, Arena *a, int extra = 6) {
    note(extra);
    return a->take(n + extra);
  }
  static void operator delete(void *, Arena *a, int extra) {
    note(extra + 1);
    a->calls += 100;
  }
  static void operator delete(void *p) { note(8); }
};
struct G {
  static int live;
  int v = 1;
  virtual ~G() { note(9); }
  static void operator delete(void *p, size_t n) {
    note(400 + n);
    ::operator delete(p);
  }
};
struct H : G {
  long more[4] = {1, 2, 3, 4};
  ~H() override { note(10); }
};
struct I : H {
  char tail = 'x';
  static void operator delete(void *p) {
    note(11);
    ::operator delete(p);
  }
};
struct J {
  virtual ~J() { note(12); }
  int j = 1;
};
struct K : J {
  static void *operator new(size_t n) {
    note(500 + n);
    return malloc(n);
  }
  static void operator delete(void *p) {
    note(13);
    free(p);
  }
};
struct L {
  int v = 3;
  static void *operator new(size_t n) noexcept {
    note(14);
    return n > 1000 ? malloc(n) : nullptr;
  }
  static void operator delete(void *p) {
    note(15);
    free(p);
  }
};
struct M {
  int v = 3;
  static void *operator new(size_t, void *p) {
    note(16);
    return p;
  }
};
struct N {
  int v = 1;
  N() { throw 5; }
  static void *operator new(size_t n) {
    note(17);
    return malloc(n);
  }
  static void operator delete(void *p) {
    note(18);
    free(p);
  }
};
struct O {
  int v = 1;
  N n;
  ~O() {}
};
template <class T>
struct P {
  T v = 2;
  static void *operator new(size_t n) {
    note(sizeof(T));
    return malloc(n);
  }
  static void operator delete(void *p) {
    note(19);
    free(p);
  }
  P *next() {
    P *p = new P;
    p->v = 7;
    return p;
  }
};
struct Q {
  int v;
  template <class... R>
  static void *operator new(size_t n, R... r) {
    note(sizeof...(R));
    return malloc(n);
  }
  static void operator delete(void *p) {
    note(20);
    free(p);
  }
};
void *operator new(size_t n, Arena &a, int) {
  note(21);
  return a.take(n);
}
void operator delete(void *, Arena &, int) { note(22); }
void *operator new[](size_t n, Arena &a, int) {
  note(23);
  return a.take(n);
}
struct R {
  int v;
  R(int x) : v(x) {
    if (x > 5) throw x;
  }
};
struct S {
  S() = default;
  ~S() { note(24); }
  void suicide() { delete this; }
  static void *operator new(size_t n) { return malloc(n); }
  static void operator delete(void *p) {
    note(25);
    free(p);
  }
};

int run() {
  {
    A *a = new A(4);
    note(a->v);
    delete a;
    B *b = new B(5);
    note(b->w);
    delete b;
    delete (B *)nullptr;
  }
  {
    C *c = new C();
    note(c->v[2]);
    delete c;
    C *d = ::new C{{1, 2, 3}};
    note(d->v[1]);
    ::delete d;
  }
  {
    D *d = new D[3];
    note(d[2].v);
    delete[] d;
    E *e = new E[4]{{1}, {2}};
    note(e[1].v + e[3].v);
    delete[] e;
  }
  {
    Arena a;
    F *f = new (a) F(3);
    note(f->v);
    f = new (&a) F(4);
    note(f->v);
    f = new (&a, 9) F(5);
    note(a.used);
    delete f;
    try {
      new (a) F(-1);
    } catch (int x) { note(-x); }
    try {
      new (&a, 20) F(-2);
    } catch (int x) { note(-x); }
    note(a.calls);
  }
  {
    G *g = new G;
    delete g;
    g = new H;
    note(static_cast<H *>(g)->more[3]);
    delete g;
    g = new I;
    delete g;
  }
  {
    J *j = new K;
    delete j;
    j = new J;
    delete j;
    j = new K;
    ::delete j;
  }
  {
    L *l = new L;
    note(l == nullptr);
    delete l;
  }
  {
    alignas(M) char room[sizeof(M)];
    M *m = new (room) M;
    note(m->v);
    note((void *)m == room);
  }
  {
    try {
      new N;
    } catch (int x) { note(x); }
  }
  {
    P<char> *p = new P<char>;
    P<char> *q = p->next();
    note(q->v);
    delete p;
    delete q;
    P<long> *r = new P<long>();
    delete r;
  }
  {
    Q *q = new Q;
    delete q;
    q = new (1, 2.0, 'c') Q{4};
    note(q->v);
    delete q;
  }
  {
    Arena a;
    int *i = new (a, 1) int(6);
    note(*i);
    R *r = new (a, 1) R(5);
    note(r->v);
    try {
      new (a, 1) R(6);
    } catch (int x) { note(x); }
    long *l = new (a, 1) long[3]{1, 2};
    note(l[1] + l[2]);
    note(a.calls);
  }
  {
    S *s = new S;
    s->suicide();
  }
  {
    void *p = A::operator new(40);
    A::operator delete(p);
    p = B::operator new(41);
    B::operator delete(p);
  }
  return log_;
}
int cpp_test_entry() { return run(); }
'''),
    ('aligned-objects', 297780, r'''
#include <new>
#include <vector>
#include <memory>
int live = 0, odd = 0;
template <class T>
int off(T *p) {
  return int(reinterpret_cast<unsigned long>(p) % alignof(T));
}
struct alignas(64) A {
  int v;
  A(int k = 7) : v(k) {
    ++live;
    odd += off(this);
  }
  A(const A &o) : v(o.v) {
    ++live;
    odd += off(this);
  }
  ~A() { --live; }
};
struct alignas(128) V {
  int v = 5;
  virtual ~V() { live += 100; }
  virtual int f() { return v; }
};
struct W : V {
  A a;
  int f() override { return a.v + v; }
};
struct T {
  int k;
  T(int n) : k(n) { ++live; }
  ~T() { live -= 1; }
  int get() const { return k; }
};
struct alignas(32) Bad {
  Bad(int n) {
    if (n) throw n;
  }
};
int dflt(int a = T(3).get() + T(4).get()) { return a * 2 + live; }
struct M {
  int f(int a = T(6).get()) const { return a + live; }
};
int cpp_test_entry() {
  int r = 0;
  A *p = new A;
  r += p->v;
  delete p;
  A *q = new A[5];
  r = r * 3 + q[4].v;
  delete[] q;
  V *w = new W;
  odd += off(w);
  r = r * 3 + w->f();
  delete w;
  A *n = new (std::nothrow) A(9);
  r = r * 3 + n->v;
  delete n;
  A *m = new (std::nothrow) A[3];
  r = r * 3 + m[2].v;
  delete[] m;
  try {
    delete new Bad(3);
  } catch (int e) { r = r * 3 + e; }
  {
    std::vector<A> v;
    for (int i = 0; i < 20; ++i) v.emplace_back(i);
    r = r * 3 + v[19].v + live;
  }
  {
    auto u = std::make_unique<A>(3);
    auto s = std::make_shared<A>(4);
    odd += off(s.get());
    r = r * 3 + u->v + s->v;
  }
  void *raw = ::operator new(10, std::align_val_t(256));
  odd += int(reinterpret_cast<unsigned long>(raw) % 256);
  ::operator delete(raw, std::align_val_t(256));
  r = r * 3 + dflt() + dflt(1) + M().f();
  return r * 4 + live + odd * 1000;
}
'''),
    ('array-counts', 7504, r'''
#include <new>
#include <cstdlib>
extern "C" void *memset(void *, int, unsigned long);
void *last;
unsigned long asked, released;
struct alignas(64) A {
  int v;
  A() : v(1) {}
  ~A() {}
  static void *operator new[](unsigned long n, std::align_val_t a) {
    asked = n + (unsigned long)a;
    last = ::operator new(n, a);
    return last;
  }
  static void operator delete[](void *p, unsigned long n, std::align_val_t a) {
    released = n + (unsigned long)a + (p == last ? 0 : 1000000);
    ::operator delete(p, a);
  }
};
struct B {
  int v;
  B() : v(1) {}
  ~B() {}
  static void *operator new[](unsigned long n) {
    asked = n;
    return last = malloc(n);
  }
  static void operator delete[](void *p, unsigned long n) {
    released = n;
    free(p);
  }
};
int cpp_test_entry() {
  A *a = new A[3];
  unsigned long *h = (unsigned long *)last;
  int r = int((char *)a - (char *)last) + int(h[0] * 3 + h[1] * 7) * 0;
  bool arm = h[0] == sizeof(A) && h[1] == 3, plain = ((unsigned long *)a)[-1] == 3;
  r += arm ? 1000 : plain ? 1000 : 0;
  delete[] a;
  r += int(asked) * 3 + int(released) * 5;
  B *b = new B[4];
  r = r * 2 + int(asked);
  delete[] b;
  return r + int(released) * 7;
}
'''),
    ('aligned-placement', 0, r'''
#include <new>
int cpp_test_entry() {
  int r = 0;
  for (unsigned long a = 32; a <= 1024; a *= 2) {
    void *raw = ::operator new(10, std::align_val_t(a));
    r = r * 2 + (reinterpret_cast<unsigned long>(raw) % a != 0);
    ::operator delete(raw, std::align_val_t(a));
  }
  return r;
}
'''),
)
VALID = (
    'using size_t = decltype(sizeof(0)); struct Q { template <class... R> static int f(size_t, R... r) { '
    "return sizeof...(R); } }; int g() { return Q::f(sizeof(int)) + Q::f(sizeof(int), 1, 'c'); }",
    'using size_t = decltype(sizeof(0)); struct Q { template <class... R> static void *operator '
    'new(size_t, R... r) { return nullptr; } }; int g() { new Q; return 0; }',
    'using size_t = decltype(sizeof(0)); struct Q { template <class... R> static void *operator '
    "new(size_t, R... r) { return nullptr; } }; int g() { new (1, 'c') Q; return 0; }",
    'using size_t = decltype(sizeof(0)); struct Q { template <class R> static void *operator new(size_t, R '
    'r) { return nullptr; } }; int g() { new (1) Q; return 0; }',
    'using size_t = decltype(sizeof(0)); struct Q { Q(); template <class R> static void *operator '
    'new(size_t, const R &r) { return nullptr; } template <class R> static void operator delete(void *, '
    'const R &r) {} }; int g() { new (1) Q; return 0; }',
    'using size_t = decltype(sizeof(0)); struct S { static void *operator new(size_t) = delete; }; void '
    'f() { ::new S; }',
    'struct S { static void operator delete(void *) = delete; }; void f(S *s) { ::delete s; }',
    'class S { static void *operator new(decltype(sizeof(0))); friend void f(); }; void f() { new S; }',
    'struct S { protected: static void operator delete(void *); }; struct T : S { void g(T *t) { delete t; } };',
    'struct S { virtual ~S(); static void operator delete(void *) = delete; };',
    'struct S { virtual ~S() {} protected: static void operator delete(void *); }; struct T : S { ~T() {} '
    '}; T t;',
    'struct A { static void operator delete(void *); }; struct B { static void operator delete(void *); }; '
    'struct C : A, B { using A::operator delete; }; void f(C *c) { delete c; }',
    'using size_t = decltype(sizeof(0)); struct S { static void operator delete(void *, int); }; void f() '
    '{ new S; }',
    'using size_t = decltype(sizeof(0)); struct S { S(); static void *operator new(size_t, size_t); static '
    'void operator delete(void *); static void operator delete(void *, size_t); }; void f() { new (4) S; }',
    'using size_t = decltype(sizeof(0)); struct S { static void *operator new(size_t); }; void f() { new '
    'S[2]; }',
    'using size_t = decltype(sizeof(0)); struct S { void *operator new(size_t); }; void *S::operator '
    'new(size_t n) { return nullptr; } void f() { new S; }',
    'using size_t = decltype(sizeof(0)); struct alignas(32) S { int v; void *operator new(size_t); void '
    'operator delete(void *); }; void f() { delete new S; }',
    'namespace std { enum class align_val_t : decltype(sizeof(0)) {}; } using size_t = '
    'decltype(sizeof(0)); struct S { int v; void *operator new(size_t); void *operator new(size_t, '
    'std::align_val_t) = delete; }; void f() { new S; }',
    'namespace std { enum class align_val_t : decltype(sizeof(0)) {}; } using size_t = '
    'decltype(sizeof(0)); struct S { void operator delete(void *, std::align_val_t) = delete; void '
    'operator delete(void *, size_t); }; void f(S *s) { delete s; }',
    'using size_t = decltype(sizeof(0)); struct S { static void *operator new(size_t) noexcept; S(); }; '
    'static_assert(!noexcept(new S), "");',
    'using size_t = decltype(sizeof(0)); struct S { static void *operator new(size_t) noexcept; S() '
    'noexcept; }; static_assert(noexcept(new S), "");',
    'struct S { static void operator delete(void *); ~S() {} }; static_assert(noexcept(delete '
    'static_cast<S *>(nullptr)), "");',
    'struct S { static void operator delete(void *) noexcept(false); }; static_assert(!noexcept(delete '
    'static_cast<S *>(nullptr)), "");',
    'struct S { static void operator delete(void *) noexcept(false); static void operator delete(void *, '
    'int); }; static_assert(!noexcept(S::operator delete(nullptr)) && noexcept(S::operator delete(nullptr, '
    '1)), "");',
    'template <class T> struct S { virtual ~S() {} T v; static void operator delete(void *p) { ::operator '
    'delete(p); } }; struct U : S<int> { ~U() override {} }; void f() { delete new S<int>; delete new U; '
    'S<char> c; }',
    'template <class T> void f(T *p) { delete p; new T; new T[3]; ::delete p; } struct S { static void '
    'operator delete(void *); static void *operator new[](decltype(sizeof(0))); }; void g(S *s) { f(s); }',
    'struct S { template <class T> void f(T *p) { delete p; new T; } }; struct T { static void operator '
    'delete(void *); static void *operator new(decltype(sizeof(0))); }; void g(T *t) { S().f(t); }',
    'struct S { virtual ~S(); static void operator delete(void *) = delete; }; int g(S *s) { return '
    'sizeof(S); }',
    'struct S { S(); virtual ~S(); static void operator delete(void *); }; S::~S() {} void f() { delete '
    'new S; }',
    'struct B { int b; }; struct S : B { ~S() = delete; }; int f(S *s) { return s->b; }',
    'struct B { int b; ~B() {} }; struct S : B { S(int); ~S() = delete; int v; }; S *f() { return new S(3); }',
    'struct B { int b; ~B() {} }; struct S : B { S(int) {} ~S() = delete; int v; };',
    'struct B { int b; ~B() {} }; struct S : B { S(int) noexcept {} ~S() = delete; int v; }; S *f() { '
    'return new S(3); }',
    'struct B { int b; }; struct S : B { ~S() = delete; }; struct T : S { }; T *t; int g() { return '
    'sizeof(T); }',
    'struct B { virtual int f() = 0; protected: ~B() = default; }; struct S : B { S() { } int f() override '
    '{ return 3; } private: ~S() = delete; }; int g() { static B *s = new S(); return s->f(); }',
    'struct B { virtual int f() = 0; protected: ~B() = default; }; template <class T> struct S final : B { '
    'S(T t) : v(t) { } int f() override { return v; } T v; private: ~S() = delete; }; int g() { static B '
    '*s = new S<int>(4); return s->f(); }',
    'struct M { ~M() = delete; M(); }; struct S { S(); M m; }; S *f() { return new S; }',
    'struct S { S() = default; ~S() = delete; int v; }; S *f() { return new S(); } '
    'static_assert(!__is_trivially_destructible(S), "");',
    'struct S { ~S() = delete; }; S f();',
    'struct A { int v; }; struct F { static A Create(int, A); }; struct W { typedef int value_type; }; '
    'struct G { static W Create(int, A); }; template <class T> using C = typename decltype(T::Create(1, '
    '{}))::value_type; C<G> x = 3;',
    'template <class T> using C = decltype(T{}); C<int> x = 3;',
    'template <int N> struct B { int k; }; template <class T> using C = B<int{3}>; C<int> x;',
    'struct alignas(64) A { int v; A(); }; A *f() { return new A; } void g(A *p) { delete p; }',
    'struct alignas(64) A { int v; A(); ~A(); }; A *f(int n) { return new A[n]; } void g(A *p) { delete[] p; }',
    'struct alignas(64) A { int v; virtual ~A(); }; A::~A() {}',
    '#include <new>\n'
    'struct alignas(64) A { int v; A(); ~A(); }; A *f(int n) { return new (std::nothrow) A[n]; } A *f() { '
    'return new (std::nothrow) A; }',
    '#include <vector>\n'
    'struct alignas(64) A { int v; A(int k) : v(k) {} }; int f() { std::vector<A> v; v.push_back(A(3)); '
    'return v[0].v; }',
    '#include <memory>\n'
    'struct alignas(64) A { int v; A(int k) : v(k) {} }; int f() { return std::make_unique<A>(3)->v + '
    'std::make_shared<A>(4)->v; }',
    '#include <new>\n'
    'void *f(unsigned long n) { return ::operator new(n, std::align_val_t(64)); } void g(void *p) { '
    '::operator delete(p, std::align_val_t(64)); }',
    'struct S { int v; S(int); ~S(); int get() const; }; int f(int a = S(3).get()) { return a; } int g() { '
    'return f() + f(1); }',
    'struct S { int v; S(int); ~S(); int get() const; }; struct W { int f(int a = S(3).get(), int *p = '
    'nullptr) const { return a; } int g() { return f(); } };',
    'struct S { int v; S(int); ~S(); int get() const; }; template <class T> T f(T a = S(3).get()) { return '
    'a; } int g() { return f<int>() + f(1); }',
    'struct S { int v; S(int); ~S(); operator int() const; }; int f(int a = S(3)); int g() { return f(); }',
)
INVALID = (
    ('using size_t = decltype(sizeof(0)); struct Q { template <class R> static void *operator new(size_t, '
     'R r) { return nullptr; } }; int g() { new Q; return 0; }',
     'cpp.no-viable-overload'),
    ('using size_t = decltype(sizeof(0)); struct Q { template <class R> static void *operator new(size_t); '
     '}; int g() { return 0; }',
     'cpp.invalid-allocation-function'),
    ('using size_t = decltype(sizeof(0)); struct S { static void *operator new(size_t) = delete; }; void '
     'f() { new S; }',
     'cpp.use-of-deleted-function'),
    ('struct S { static void operator delete(void *) = delete; }; void f(S *s) { delete s; }',
     'cpp.use-of-deleted-function'),
    ('struct S { static void operator delete(void *) = delete; }; void f() { new S; }',
     'cpp.use-of-deleted-function'),
    ('struct S { S(); private: static void operator delete(void *); }; void f() { new S; }',
     'cpp.member-access'),
    ('struct S { S(); private: static void operator delete(void *); }; void f(S *s) { delete s; }',
     'cpp.member-access'),
    ('class S { static void *operator new(decltype(sizeof(0))); }; void f() { new S; }',
     'cpp.member-access'),
    ('struct S { protected: static void operator delete(void *); }; struct T : S { }; void g(T *t) { '
     'delete t; }',
     'cpp.member-access'),
    ('struct S { virtual ~S() {} static void operator delete(void *) = delete; };',
     'cpp.use-of-deleted-function'),
    ('struct S { virtual ~S() {} private: static void operator delete(void *); }; struct T : S { ~T() {} };',
     'cpp.member-access'),
    ('struct S { virtual ~S() {} private: static void operator delete(void *); }; struct T : S { }; T t;',
     'cpp.member-access'),
    ('struct S { virtual ~S() {} protected: static void operator delete(void *); }; void f(S *s) { delete s; }',
     'cpp.member-access'),
    ('struct A { static void operator delete(void *); }; struct B { static void operator delete(void *); '
     '}; struct C : A, B {}; void f(C *c) { delete c; }',
     'cpp.ambiguous-member'),
    ('using size_t = decltype(sizeof(0)); struct S { static void operator delete(void *, int); }; void f(S '
     '*s) { delete s; }',
     'cpp.no-viable-overload'),
    ('using size_t = decltype(sizeof(0)); struct S { S(); static void *operator new(size_t, size_t); '
     'static void operator delete(void *, size_t); }; void f() { new (4) S; }',
     'cpp.invalid-placement-function'),
    ('using size_t = decltype(sizeof(0)); struct S { static void *operator new(size_t, int); }; void f() { '
     'new S; }',
     'cpp.no-viable-overload'),
    ('using size_t = decltype(sizeof(0)); struct S { static void *operator new(size_t); }; void f(void *p) '
     '{ new (p) S; }',
     'cpp.no-viable-overload'),
    ('using size_t = decltype(sizeof(0)); struct S { static int operator new(size_t); };',
     'cpp.invalid-allocation-function'),
    ('struct S { static void *operator new(int); };',
     'cpp.invalid-allocation-function'),
    ('struct S { static int operator delete(void *); };',
     'cpp.invalid-allocation-function'),
    ('struct S { static void operator delete(S *); };',
     'cpp.invalid-allocation-function'),
    ('struct S { static void operator delete(int *); };',
     'cpp.invalid-allocation-function'),
    ('struct S { virtual void operator delete(void *); };',
     'cpp.invalid-virtual'),
    ('struct S { void operator delete(void *) const; };',
     'cpp.static-member-cv'),
    ('struct S { void operator delete(void *) { v = 1; } int v; };',
     'cpp.nonstatic-member-without-object'),
    ('struct S { void operator delete(void *) { this; } };',
     'cpp.this-outside-member'),
    ('using size_t = decltype(sizeof(0)); struct S { void *operator new(size_t); void *operator new(size_t); };',
     'cpp.redeclaration'),
    ('using size_t = decltype(sizeof(0)); struct S { void *operator new(size_t); }; static void '
     '*S::operator new(size_t n) { return nullptr; }',
     'cpp.invalid-member-storage'),
    ('namespace std { enum class align_val_t : decltype(sizeof(0)) {}; } using size_t = '
     'decltype(sizeof(0)); struct alignas(32) S { int v; void *operator new(size_t); void *operator '
     'new(size_t, std::align_val_t) = delete; }; void f() { new S; }',
     'cpp.use-of-deleted-function'),
    ('namespace std { enum class align_val_t : decltype(sizeof(0)) {}; } using size_t = '
     'decltype(sizeof(0)); struct alignas(64) S { void operator delete(void *, std::align_val_t) = delete; '
     'void operator delete(void *, size_t); }; void f(S *s) { delete s; }',
     'cpp.use-of-deleted-function'),
    ('void f() { void *q = operator new(4, 5); }',
     'cpp.no-viable-overload'),
    ('struct S { virtual ~S(); static void operator delete(void *) = delete; }; S::~S() {}',
     'cpp.use-of-deleted-function'),
    ('struct S { virtual ~S(); static void operator delete(void *) = delete; }; S::~S() = default;',
     'cpp.use-of-deleted-function'),
    ('struct B { int b; }; struct S : B { ~S() = delete; }; void f(S *s) { delete s; }',
     'cpp.invalid-destructor'),
    ('struct B { int b; }; struct S : B { ~S() = delete; }; struct T : S { T(); }; T::T() {}',
     'cpp.invalid-destructor'),
    ('struct B { virtual ~B(); }; struct S : B { ~S() = delete; };',
     'cpp.invalid-override'),
    ('struct M { ~M() = delete; M(); }; struct S { S(); M m; }; S::S() {}',
     'cpp.invalid-destructor'),
    ('struct M { ~M() = delete; M() noexcept; }; struct S { S(); M m; }; S::S() {}',
     'cpp.invalid-destructor'),
    ('struct S { ~S() = delete; }; S s;',
     'cpp.invalid-destructor'),
    ('struct S { ~S() = delete; }; void f() { S s; }',
     'cpp.invalid-destructor'),
    ('struct S { ~S() = delete; }; void f() { new S[3]; }',
     'cpp.invalid-destructor'),
    ('template <class T> using C = struct S { T x; };',
     'cpp.invalid-alias'),
    ('template <class T> using C = struct { T x; };',
     'cpp.invalid-alias'),
    ('template <class T> using C = enum E { a };',
     'cpp.invalid-alias'),
    ('template <class T> using C = enum E : int { a };',
     'cpp.invalid-alias'),
)
GAPS = (
    ('struct B { virtual ~B() = delete; }; struct S : B { ~S() = delete; };',
     'cpp.unsupported.inline-member-functions'),
    ('struct B { virtual ~B() = delete; }; struct S : B { ~S() {} };',
     'cpp.unsupported.inline-member-functions'),
    ('struct B { virtual ~B() = delete; }; struct S : B { }; int g() { return sizeof(S); }',
     'cpp.unsupported.inline-member-functions'),
    ('struct S { virtual ~S() = delete; virtual int f() { return 1; } }; int g(S *s) { return s->f(); }',
     'cpp.unsupported.inline-member-functions'),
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
