"""Friend functions, friend templates and friends that name a class declared later.

N4659 [class.friend], [namespace.memdef]/3, [basic.lookup.argdep]/4, [temp.friend],
[class.access.base]/5, [class.protected].

GAPS are valid C++17 that is not implemented; INVALID must be rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

MIX = '''
static int state = 17;
static void mix(long value) { state = int((state * 31L + value + 7) % 65521); }
'''
PROGRAMS = (
    ('friend-functions', r'''
namespace geo {
class Point {
    int x, y;
public:
    Point(int a, int b) : x(a), y(b) {}
    friend Point operator+(const Point &a, const Point &b) { return Point(a.x + b.x, a.y + b.y); }
    friend bool operator==(const Point &a, const Point &b) { return a.x == b.x && a.y == b.y; }
    friend bool operator<(const Point &a, const Point &b);
    friend Point &operator+=(Point &a, const Point &b) { a.x += b.x; a.y += b.y; return a; }
    friend int norm(const Point &p) { return p.x * p.x + p.y * p.y; }
    friend void swap(Point &a, Point &b) noexcept { Point t = a; a = b; b = t; }
    friend void show(Point p);
};
bool operator<(const Point &a, const Point &b) { return a.x < b.x || (a.x == b.x && a.y < b.y); }
void show(Point p) { mix(p.x); mix(p.y); }
}
struct Counted {
    static int alive;
    int id;
    Counted(int i) : id(i) { ++alive; }
    Counted(const Counted &o) : id(o.id) { ++alive; }
    ~Counted() { --alive; }
    friend Counted merge(const Counted &a, const Counted &b) { Counted r(a.id * 10 + b.id); return r; }
};
int Counted::alive = 0;
class Later;
class Vault {
    int secret = 41;
    friend class Keeper;
    friend int audit(const Vault &);
};
class Keeper { public: static int open(Vault &v) { return ++v.secret; } };
int audit(const Vault &v) { return v.secret; }
int cpp_test_entry() {
    using namespace geo;
    Point a(1, 2), b(3, 4);
    show(a + b);
    mix(a == b); mix(a < b); mix(b < a);
    a += b;
    show(a);
    swap(a, b);
    show(a);
    mix(norm(a)); mix(norm(b));
    {
        Counted c(1), d(2);
        Counted e = merge(c, d);
        mix(e.id); mix(Counted::alive);
    }
    mix(Counted::alive);
    Vault v;
    mix(Keeper::open(v)); mix(audit(v));
    return state;
}
'''),
    ('friend-templates', r'''
template<class T> class Box {
    T v;
public:
    Box(T x) : v(x) {}
    friend T unbox(const Box &b) { return b.v; }
    friend Box operator*(Box a, Box b) { return Box(a.v * b.v); }
    template<class U> friend class Box;
    template<class U> friend U mixed(const Box &a, const Box<U> &b) { return a.v + b.v; }
    template<class U> bool same(const Box<U> &o) const { return v == o.v; }
};
template<class T> struct Tag { friend constexpr int size(Tag) { return sizeof(T) + 1; } };
template<class T> class Pair;
template<class T> int first(const Pair<T> &);
template<class T> class Pair {
    T a, b;
    friend int first<>(const Pair &);
    template<class F, class... R> friend int apply(F &f, R &&... rest);
public:
    Pair(T x, T y) : a(x), b(y) {}
};
template<class T> int first(const Pair<T> &p) { return p.a; }
template<class F, class... R> int apply(F &f, R &&... rest) { return f.b + (0 + ... + rest); }
template<class T> struct Equal { friend bool operator!=(const T &a, const T &b) { return !(a == b); } };
struct Id : Equal<Id> { int n; friend bool operator==(const Id &a, const Id &b) { return a.n == b.n; } };
class Counter;
namespace raw { namespace count { inline void incref(Counter *c); } }
class Counter { int n = 0; friend inline void raw::count::incref(Counter *c); public: int get() const { return n; } };
namespace raw { namespace count { inline void incref(Counter *c) { c->n++; } } }
int cpp_test_entry() {
    Box<int> p(6), q(7);
    Box<double> r(0.5);
    mix(unbox(p)); mix(unbox(p * q)); mix(p.same(q)); mix(long(mixed(p, r) * 10));
    static_assert(size(Tag<int>()) == 5, "");
    mix(size(Tag<char>()));
    Pair<int> pair(3, 4);
    mix(first(pair)); mix(apply(pair)); mix(apply(pair, 5, 6L));
    Id x, y;
    x.n = 1; y.n = 2;
    mix(x != y); mix(x != x);
    Counter c;
    raw::count::incref(&c); raw::count::incref(&c);
    mix(c.get());
    return state;
}
'''),
)
EXPECTED = {'friend-functions': 21645, 'friend-templates': 6192}
ADMITTED = (
    'struct A { int v; friend bool operator>(A a, A b) { return a.v > b.v; } friend int operator>>(A a, int n) { return a.v >> n; } friend bool operator<(A a, A b) { return a.v < b.v; } friend int operator<<(A a, int n); template<class T> friend bool operator>=(A a, T b) { return a.v >= b; } }; int operator<<(A a, int n) { return a.v << n; } int main() { A a{4}, b{2}; return (a > b) + (a >> 1) + (a < b) + (a << 1) + (a >= 3); }',
    'class A; class B { int v = 1; friend int peek(B&); friend class A; }; int peek(B& b) { return b.v; } int main() { B b; return peek(b); }',
    'class B { int v = 1; friend int peek(B&); }; int peek(int); int peek(B& b) { return b.v; } int peek(int) { return 2; } int main() { B b; return peek(b) + peek(3); }',
    'namespace n { class B { int v = 1; friend int peek(B& b) { return b.v; } }; } int main() { n::B b; return peek(b); }',
    'namespace n { class B { int v = 1; friend int peek(B& b) { return b.v; } }; int peek(B&); } int main() { n::B b; return n::peek(b); }',
    'namespace n { class B; int peek(B&); class B { int v = 1; friend int peek(B& b) { return b.v; } }; } int main() { n::B b; return n::peek(b); }',
    'namespace n { class B; int peek(B&); } class C { int v; friend int n::peek(n::B&); }; int main() { return 0; }',
    'namespace n { class C; int peek(C&); class C { int v = 3; friend int n::peek(C&); }; int peek(C& c) { return c.v; } } int main() { n::C c; return peek(c); }',
    'class C; namespace n { int peek(C&); } class C { int v = 1; friend int n::peek(C&); }; int n::peek(C& c) { return c.v; } int main() { C c; return n::peek(c); }',
    'class C; int peek(C&); namespace n { class D { int v; friend int ::peek(C&); }; } int main() { return 0; }',
    'class X { public: int f(int); int g(); }; class C { int v = 1; friend int X::f(int); }; int X::f(int a) { C c; return c.v + a; } int main() { X x; return x.f(1); }',
    'class X { public: int f(int) const; }; class C { int v = 1; friend int X::f(int) const; }; int X::f(int a) const { C c; return c.v; } int main() { return X().f(1); }',
    'template<class T> int get(T& t); class C { int v = 1; friend int get<C>(C&); }; template<class T> int get(T& t) { return t.v; } int main() { C c; return get(c); }',
    'template<class T> int get(T& t) { return t.v; } class C { int v = 1; friend int get<>(C&); }; int main() { C c; return get(c); }',
    'template<class T> int get(T& t) { return t.v; } class C { int v = 1; template<class T> friend int get(T&); }; int main() { C c; return get(c); }',
    'class C { int v = 1; template<class T> friend int get(T& t); }; template<class T> int get(T& t) { return t.v; } int main() { C c; return get(c); }',
    'template<class T> class V; template<class T> bool operator==(const V<T>& a, const V<T>& b); template<class T> class V { T v; public: V(T x) : v(x) {} friend bool operator==<>(const V&, const V&); }; template<class T> bool operator==(const V<T>& a, const V<T>& b) { return a.v == b.v; } int main() { V<int> a(1), b(2); return a == b; }',
    'template<class T> class V { T v; public: V(T x) : v(x) {} template<class U> friend class V; template<class U> bool same(const V<U>& o) const { return v == o.v; } }; int main() { V<int> a(1); V<long> b(2); return a.same(b); }',
    'template<class T> class W; template<class T> class V { T v = 1; friend class W<T>; }; template<class T> class W { public: int f(V<int>& v) { return v.v; } }; int main() { V<int> v; W<int> w; return w.f(v); }',
    'template<class T> class W; template<class T> class V { T v = 1; friend W<T>; }; template<class T> class W { public: int f(V<int>& v) { return v.v; } }; int main() { V<int> v; W<int> w; return w.f(v); }',
    'template<class T> class V { T v = 1; friend T; public: V() {} }; struct S { int f(V<S>& v); }; int main() { V<int> v; return 0; }',
    'class V { int v = 1; friend class Later; }; class Later { public: int f(V& v) { return v.v; } }; int main() { V v; return Later().f(v); }',
    'namespace n { class V { int v = 1; friend class Later; }; class Later { public: int f(n::V& v) { return v.v; } }; } int main() { n::V v; return n::Later().f(v); }',
    'class V { int v = 1; template<class T> friend class Later; }; template<class T> class Later { public: int f(V& v) { return v.v; } }; int main() { V v; return Later<int>().f(v); }',
    'class V { int v = 1; template<class T> friend struct Later; }; template<class T> struct Later { static int f(V& v) { return v.v; } }; int main() { V v; return Later<int>::f(v); }',
    'template<class T, class... U> struct Later; class V { int v = 1; template<class, class...> friend struct Later; }; template<class T, class... U> struct Later { static int f(V& v) { return v.v; } }; int main() { V v; return Later<int, long>::f(v); }',
    'class B { protected: int v; static int s; }; int B::s = 2; class D : public B { friend int f(D&); friend int g(B&); friend int h(); }; int f(D& d) { return d.v; } int main() { D d; return f(d); }',
    'class B { public: int v; }; class D : B { friend int f(D&); }; int f(D& d) { return d.v; } int main() { D d; return f(d); }',
    'class B { public: int v; }; class D : B { friend int f(D&); }; int f(D& d) { B& b = d; return b.v; } int main() { D d; return f(d); }',
    'class A { struct P { int z; }; friend P make(int); friend int take(P); }; A::P make(int a) { return A::P{a}; } int take(A::P p) { return p.z; } int main() { return take(make(3)); }',
    'class A { friend int f(A&, int x = 3) { return x; } }; int main() { A a; return f(a); }',
    'class A { friend int f(A&) { return 1; } friend int f(A&); }; int f(A&); int main() { A a; return f(a); }',
    'template<class T> class A { friend int f(int) { return 1; } }; int main() { A<int> a; return 0; }',
    'template<class T> class A { friend int f(int) { return T::nothing; } }; int main() { A<int> a; return 0; }',
    'template<class T> class A { friend int f(A) { return T::nothing; } }; int main() { A<int> a; return 0; }',
    'struct A { int v; friend A operator+(A a, A b) { return A{a.v + b.v}; } friend A& operator+=(A& a, A b) { a.v += b.v; return a; } friend A operator-(A a) { return A{-a.v}; } friend A& operator++(A& a) { ++a.v; return a; } friend A operator++(A& a, int) { A r = a; ++a.v; return r; } }; int main() { A a{1}, b{2}; a += b; ++a; a++; return (a + -b).v; }',
    'struct A { int v; friend int f(A a) { return a.v; } struct B { int w; friend int g(B b, A a) { return b.w + a.v; } }; }; int main() { A::B b{1}; return g(b, A{2}); }',
    'struct A { struct B { int w; }; friend int g(B b) { return b.w; } }; int main() { A::B b{1}; return g(b); }',
    'struct A { enum E { x, y }; friend int g(E e) { return e; } }; int main() { return g(A::y); }',
    'struct A { int v; friend int f(const A* a) { return a->v; } }; int main() { A a{3}; return f(&a); }',
    'struct A { static constexpr int k = 4; typedef int I; friend I f(A) { I x = k; return x; } }; int main() { return f(A()); }',
    'struct A { static int k() { return 4; } friend int f(A) { return k(); } }; int main() { return f(A()); }',
    'struct A { friend constexpr int f(A); }; constexpr int f(A) { return 3; } int main() { constexpr int x = f(A()); return x; }',
    'inline int f(int); int f(int a) { return a; } int main() { return f(2); }',
    'constexpr int f(int); int main() { return f(2); } constexpr int f(int a) { return a; }',
    'struct A { friend inline int f(A); }; int f(A) { return 3; } int main() { return f(A()); }',
    'class A { int v = 1; friend int main(); }; int main() { A a; return a.v; }',
    'class A { int v = 1; friend int f(A&); }; int f(A& a) { auto g = [&] { return a.v; }; return g(); } int main() { A a; return f(a); }',
    'template<class T> struct A { template<class U> friend int f(A, U u) { return sizeof(T) + sizeof(U) + u; } }; int main() { return f(A<char>(), 1) + f(A<long>(), 1); }',
    'template<class T> struct A { template<class... U> friend int f(A, U... u) { return sizeof(T) + sizeof...(U) + (0 + ... + u); } }; int main() { return f(A<char>(), 1, 2) + f(A<long>()); }',
    'class A { int v = 2; template<class F, class... U> friend int f(F& a, U&&... u); }; template<class F, class... U> int f(F& a, U&&... u) { return a.v + sizeof...(U); } int main() { A a; return f(a, 1, 2) + f(a); }',
    'template<class F, class... U> int f(F& a, U&&... u); class A { int v = 2; template<class F, class... U> friend int f(F& a, U&&... u); };  template<class F, class... U> int f(F& a, U&&... u) { return a.v + sizeof...(U); } int main() { A a; return f(a, 1, 2) + f(a); }',
    'namespace n { template<class T> int f(T&); } class A { int v = 2; template<class T> friend int n::f(T&); }; namespace n { template<class T> int f(T& t) { return t.v; } } int main() { A a; return n::f(a); }',
    'namespace n { template<class T> int f(T&); } class A { int v = 2; friend int n::f<A>(A&); }; namespace n { template<class T> int f(T& t) { return t.v; } } int main() { A a; return n::f(a); }',
    'namespace n { template<class T> int f(T&); } class A { int v = 2; friend int n::f(A&); }; namespace n { template<class T> int f(T& t) { return t.v; } } int main() { A a; return n::f(a); }',
    'template<class T> struct V { T v; friend V operator+(V a, V b) { return V{T(a.v + b.v)}; } struct I { int w; friend bool operator==(I a, I b) { return a.w == b.w; } }; }; int main() { V<int> a{1}; V<int>::I i{2}; return (a + a).v + (i == i); }',
    'template<class T> struct V { T v; friend void swap(V& a, V& b) noexcept(noexcept(T(a.v))) { T t = a.v; a.v = b.v; b.v = t; } }; int main() { V<int> a{1}, b{2}; swap(a, b); return noexcept(swap(a, b)) + a.v; }',
    'template<class T> struct V { T v; friend void swap(V& a, V& b) noexcept(T::nothing) { } }; int main() { V<int> a{1}; return a.v; }',
    'template<class T> struct V { T v; [[nodiscard]] friend constexpr T& value_of(V& t) noexcept { return t.v; } [[nodiscard]] friend constexpr const T& value_of(const V& t) noexcept { return t.v; } }; int main() { V<int> a{1}; const V<int> b{2}; value_of(a) = 5; return value_of(a) + value_of(b); }',
    'namespace n { template<class T> struct B { friend int id(const T& t) { return t.v; } }; struct D : B<D> { int v; }; } int main() { n::D d; d.v = 3; return id(d); }',
    'template<class T> struct B { friend bool operator!=(const T& a, const T& b) { return !(a == b); } }; struct D : B<D> { int v; friend bool operator==(const D& a, const D& b) { return a.v == b.v; } }; int main() { D d, e; d.v = 3; e.v = 4; return d != e; }',
    'template<class T> struct V; template<class T> int f(const V<T>& v); template<class T> struct V { friend int f<T>(const V<T>& v); friend int f<>(const V<T>& v); private: T v = 2; }; template<class T> int f(const V<T>& v) { return v.v; } int main() { V<int> v; return f(v); }',
    'template<class T> struct V { friend int f(const V& v); private: T v = 2; }; int f(const V<int>& v) { return v.v; } int main() { V<int> v; return f(v); }',
    'template<class T> struct V { friend int f(const V& v); private: T v = 2; }; int f(const V<int>& v) { return v.v; } int main() { V<long> w; V<int> v; return f(v); }',
    'template<class T> class P { T* p; friend struct Helper; public: P(T* q) : p(q) {} }; struct Helper { template<class T> static T* get(P<T>& p) { return p.p; } }; int main() { int i = 3; P<int> p(&i); return *Helper::get(p); }',
    'struct Node; template<class T> class P { T* p; friend Node; }; struct Node { P<int> q; int* f() { return q.p; } }; int main() { return 0; }',
    'class A { friend class B; int v = 1; }; class B { class C { int f(A& a) { return a.v; } }; }; int main() { return 0; }',
    'class A { class N { int v = 1; friend class A; }; int f(N& n) { return n.v; } }; int main() { return 0; }',
    'class A { int v = 1; class N { friend int g(A& a, N&) { return a.v; } }; }; int main() { return 0; }',
    'class A { int v = 1; class N { friend int g(A& a, N&); int w; }; friend int g(A& a, N&); }; int g(A& a, A::N& n) { return a.v + n.w; } int main() { return 0; }',
    'namespace { class A { int v = 1; friend int g(A& a) { return a.v; } friend int h(A& a); }; int h(A& a) { return a.v; } } int main() { A a; return g(a) + h(a); }',
    'namespace { struct T1 {}; } template<class T> class A { int v = 1; friend int g(A& a) { return a.v; } }; int main() { A<T1> a; return g(a); }',
    'namespace n { inline namespace v1 { class A { int v = 1; friend int g(A& a) { return a.v; } }; } int g(int); } int main() { n::A a; return g(a); }',
    'class A { friend void operator delete(void*) noexcept; }; int main() { return 0; }',
    'class A { explicit A(int x) : v(x) {} int v; friend A make(int); public: int get() { return v; } }; A make(int x) { return A(x); } int main() { return make(3).get(); }',
    'class A { ~A() {} public: A() {} friend void f(); }; void f() { A a; } int main() { f(); }',
    'class A { typedef int I; enum { k = 3 }; static int s; static int m() { return 1; } friend int f(); }; int A::s = 4; int f() { A::I i = A::k; return i + A::s + A::m(); } int main() { return f(); }',
    'class A { typedef int I; friend I f(I); friend void h(A::I); }; A::I f(A::I x) { return x; } void h(A::I) {} int main() { return f(2); }',
    'class A { typedef int I; friend int f(I); }; int f(A::I x); int f(A::I x) { return x; } int main() { return f(2); }',
    'struct A { friend int; friend unsigned long; }; int main() { return 0; }',
    'struct A { friend A; friend struct A; }; int main() { return 0; }',
    'template<class T> struct A { friend A; friend struct A; friend A<T*>; friend struct A<int>; int f(A<T*>& a) { return a.v; } private: int v = 1; }; int main() { A<int> a; A<int*> b; return a.f(b); }',
    'template<class T> struct A { template<class U> friend struct A; int f(A<T*>& a) { return a.v; } private: int v = 1; }; int main() { A<int> a; A<int*> b; return a.f(b); }',
    'struct A { friend void f(A) = delete; }; int main() { return 0; }',
    'struct A { int v; bool friend operator<(A a, A b) { return a.v < b.v; } }; int main() { A a{1}; return a < a; }',
    'struct S { friend int f(S, int a = 1, int b = 2) { return a + b; } }; int main() { S s; return f(s) + f(s, 3) + f(s, 3, 4); }',
    'int f(int, int = 2); struct S { friend int f(int, int); }; int main() { return f(1); }',
    'struct S { friend int f(int, int); }; int f(int a, int b = 5) { return a + b; } int main() { return f(1); }',
    'template<class T> struct S { template<class U> friend int f(S, U u) { return u.nothing; } }; int main() { S<int> s; return 0; }',
    'template<class T> struct S { T t; template<class U> friend int f(S s, U u) { return s.t + T(u); } }; int main() { S<int> s{3}; S<char> c{1}; return f(s, 2) + f(c, \'a\'); }',
    'template<class T> struct S { T t; template<class U> friend int f(S<U>); }; template<class U> int f(S<U> s) { return s.t; } int main() { S<int> s{3}; S<char> c{1}; return f(s) + f(c); }',
    'class A { int v = 3; public: int g() { return f(*this); } friend int f(A& a) { return a.v; } }; int main() { A a; return a.g(); }',
    'struct A {}; struct B { friend int f(B, A) { return 1; } }; struct C { friend int f(C, A) { return 2; } }; int main() { return f(B(), A()) + f(C(), A()); }',
    'struct A { friend int f(A*) { return 1; } }; int main() { A* p = 0; A* q[1] = {p}; return f(q[0]) + f((A*)0); }',
    'struct A { int v; A(int x) : v(x) {} }; struct S { A a; S() : a(1) {} friend A f(const S& s) { return s.a; } }; int main() { S s; return f(s).v; }',
    'struct R { int v; R(int x) : v(x) {} R(const R& r) : v(r.v + 1) {} ~R() {} }; template<class T> struct S { T t; friend R f(const S& s) { return R(s.t); } }; int main() { S<int> s{2}; return f(s).v; }',
    'struct Out {}; Out& operator<<(Out& o, int) { return o; } template<class T> struct S { T t; friend Out& operator<<(Out& o, const S& s) { return o << s.t; } }; int main() { S<int> s{2}; Out o; o << s << 1 << s; return 0; }',
    'namespace raw { namespace ip { inline void incref(class T*); } } int main() { return 0; }',
    'class T; namespace raw { namespace ip { inline void incref(T* t); } } class T { int n = 0; friend inline void raw::ip::incref(T* t); public: int get() { return n; } }; namespace raw { namespace ip { inline void incref(T* t) { t->n++; } } } int main() { T t; raw::ip::incref(&t); return t.get(); }',
    'class T; namespace raw { inline int get(T& t); } class T { int n = 2; friend int raw::get(T& t); public: int g() { return raw::get(*this); } }; namespace raw { inline int get(T& t) { return t.n; } } int main() { T t; return t.g(); }',
    'template<class T, class N> class weak; template<class T, class N> class intr { T* p; template<class T2, class N2> friend class intr; friend class weak<T, N>; public: intr(T* q) : p(q) {} template<class U> intr(const intr<U, N>& o) : p(o.p) {} T* get() { return p; } }; template<class T, class N> class weak { public: static T* peek(intr<T, N>& i) { return i.p; } }; int main() { int i = 4; intr<int, int> a(&i); intr<const int, int> b(a); return *weak<int, int>::peek(a) + *b.get(); }',
    'template<class T> struct Traits; template<class T> class Own { T t; friend Traits<T>; public: Own(T x) : t(x) {} int g() { return Traits<T>::get(*this); } }; template<class T> struct Traits { static T get(Own<T>& o) { return o.t; } }; int main() { Own<int> o(3); return o.g(); }',
    'class B { protected: static int s; typedef int T; }; int B::s = 2; class D : public B { friend int h(); }; int h() { return D::s; } int main() { return h(); }',
    'class B { protected: static int s; typedef int T; }; int B::s = 2; class D : public B { friend int h(); }; int h() { D::T x = 1; return x; } int main() { return h(); }',
    'class B { protected: static int s; typedef int T; }; int B::s = 2; class D : public B { friend class F; }; class F { int h() { return D::s; } }; int main() { return 0; }',
    'class B { protected: static int s; static int m() { return 1; } }; int B::s = 2; class D : public B { friend class F; }; class F { int h() { return D::m(); } }; int main() { return 0; }',
    'class B { protected: static int s; static int m() { return 1; } }; int B::s = 2; class D : public B { friend class F; }; class F { int h(D& d) { return d.m() + d.s; } }; int main() { return 0; }',
    'class B { protected: static int s; static int m() { return 1; } }; int B::s = 2; class D : public B { int h() { return B::s + D::s; } }; int main() { return 0; }',
    'class B { protected: int f() { return 1; } }; class D : public B { friend int h(D&); }; int h(D& d) { return d.f(); } int main() { D d; return h(d); }',
    'class B { protected: enum { k = 3 }; }; class D : public B { friend int h(); }; int h() { return D::k; } int main() { return h(); }',
    'class B { protected: enum { k = 3 }; }; class D : private B { friend int h(); }; int h() { return D::k; } int main() { return h(); }',
    'class B { public: enum { k = 3 }; }; class D : private B { friend int h(); }; int h() { return D::k; } int main() { return h(); }',
    'class B { protected: enum { k = 3 }; }; class D : public B { }; class E : public D { friend int h(); }; int h() { return E::k; } int main() { return h(); }',
)
INVALID = (
    ('class B { int v = 1; friend int peek(B&); }; int other(B& b) { return b.v; } int main() { return 0; }', 'cpp.member-access'),
    ('class B { int v = 1; friend int peek(B&); }; int peek(B& b, int) { return b.v; } int main() { return 0; }', 'cpp.member-access'),
    ('namespace n { class B { int v = 1; friend int peek(B& b) { return b.v; } }; } int main() { n::B b; return n::peek(b); }', 'cpp.undeclared'),
    ('namespace n {} class C { int v; friend int n::peek(C&); }; int main() { return 0; }', 'cpp.undeclared'),
    ('namespace n { int peek(int); } class C { int v; friend int n::peek(C&); }; int main() { return 0; }', 'cpp.namespace-member-not-found'),
    ('class C { int v; friend int ::peek(C&); }; int main() { return 0; }', 'cpp.undeclared'),
    ('class X { public: int f(int); int g(); }; class C { int v = 1; friend int X::f(int); }; int X::g() { C c; return c.v; } int main() { return 0; }', 'cpp.member-access'),
    ('class X { public: int f(int); int g(); }; class C { int v = 1; friend int X::h(int); }; int main() { return 0; }', 'cpp.undeclared'),
    ('class X { public: int f(int); int g(); }; class C { int v = 1; friend int X::f(); }; int main() { return 0; }', 'cpp.no-matching-member'),
    ('class X { public: int f(int) const; }; class C { int v = 1; friend int X::f(int); }; int main() { return 0; }', 'cpp.no-matching-member'),
    ('class X { int f(int); }; class C { int v = 1; friend int X::f(int); }; int main() { return 0; }', 'cpp.member-access'),
    ('template<class T> int get(T& t) { return t.v; } class D { int v = 1; }; class C { int v = 1; friend int get<>(C&); friend int get<D>(D&); }; int main() { D c; return get(c); }', 'cpp.member-access'),
    ('class C { int v = 1; template<class T> friend int get(T& t); }; template<class T> int got(T& t) { return t.v; } int main() { C c; return got(c); }', 'cpp.member-access'),
    ('template<class T> class V { T v; public: V(T x) : v(x) {} template<class U> bool same(const V<U>& o) const { return v == o.v; } }; int main() { V<int> a(1); V<long> b(2); return a.same(b); }', 'cpp.member-access'),
    ('template<class T> class W; template<class T> class V { T v = 1; friend class W<T>; }; template<class T> class W { public: int f(V<int>& v) { return v.v; } }; int main() { V<int> v; W<long> w; return w.f(v); }', 'cpp.member-access'),
    ('class V { int v = 1; friend class Later; }; class Other { public: int f(V& v) { return v.v; } }; int main() { return 0; }', 'cpp.member-access'),
    ('namespace n { class V { int v = 1; friend class Later; }; } class Later { public: int f(n::V& v) { return v.v; } }; int main() { return 0; }', 'cpp.member-access'),
    ('class V { int v = 1; template<class T, class U> friend struct Later; }; template<class T> struct Other { static int f(V& v) { return v.v; } }; int main() { V v; return Other<int>::f(v); }', 'cpp.member-access'),
    ('template<class T> struct Later; class V { int v = 1; template<class T, class U> friend struct Later; }; int main() { return 0; }', 'cpp.redeclaration'),
    ('class B { protected: int v; static int s; }; int B::s = 2; class D : public B { friend int f(D&); friend int g(B&); friend int h(); }; int g(B& d) { return d.v; } int main() { D d; return g(d); }', 'cpp.member-access'),
    ('class B { protected: int v; static int s; }; int B::s = 2; class D : public B { friend int f(D&); friend int g(B&); friend int h(); }; int h() { return B::s + D::s; } int main() { return h(); }', 'cpp.member-access'),
    ('class B { public: int v; }; class D : B { friend int g(D&); }; int f(D& d) { return d.v; } int main() { D d; return f(d); }', 'cpp.member-access'),
    ('class A { int v = 1; friend int f(A&); friend class B; }; class B { friend int g(A&); }; int g(A& a) { return a.v; } int main() { return 0; }', 'cpp.member-access'),
    ('class A { struct P { int z; }; friend P make(int); }; A::P made(int a) { return A::P{a}; } int main() { return 0; }', 'cpp.member-access'),
    ('class A { struct P { int z; }; friend P make(int); }; int made(A::P p) { return 0; } int main() { return 0; }', 'cpp.member-access'),
    ('class A { static friend int f(A&); }; int main() { return 0; }', 'cpp.invalid-friend'),
    ('class A { friend static int f(A&); }; int main() { return 0; }', 'cpp.invalid-friend'),
    ('class A { friend virtual int f(A&); }; int main() { return 0; }', 'cpp.invalid-friend'),
    ('class A { friend int f(A&, int = 3); }; int main() { return 0; }', 'cpp.invalid-friend'),
    ('class A { friend int n; }; int main() { return 0; }', 'cpp.invalid-friend'),
    ('class A { friend int f(A&) { return 1; } }; int f(A&) { return 2; } int main() { return 0; }', 'cpp.redefinition'),
    ('class A { friend int f(A&) { return 1; } friend int f(A&) { return 2; } }; int main() { return 0; }', 'cpp.redefinition'),
    ('class A { friend int f(A&); friend long f(A&); }; int main() { return 0; }', 'cpp.return-type-overload'),
    ('template<class T> class A { friend int f(int) { return 1; } }; int main() { A<int> a; A<long> b; return 0; }', 'cpp.redefinition'),
    ('template<class T> class A { friend int f(A) { return T::nothing; } }; int main() { A<int> a; return f(a); }', 'cpp.not-a-namespace'),
    ('struct A { int k() { return 4; } friend int f(A) { return k(); } }; int main() { return f(A()); }', 'cpp.nonstatic-member-without-object'),
    ('struct A { int k; friend int f(A) { return k; } }; int main() { return f(A()); }', 'cpp.nonstatic-member-without-object'),
    ('struct A { friend int f(A) { return this != 0; } }; int main() { return f(A()); }', 'cpp.this-outside-member'),
    ('void f(int); struct A { friend void f(int) noexcept; }; int main() { return 0; }', 'cpp.conflicting-exception-specification'),
    ('struct A { friend constexpr int f(A); }; int f(A) { return 3; } int main() { return 0; }', 'cpp.conflicting-constexpr'),
    ('namespace n { template<class T> int f(T&); } class A { int v = 2; template<class T> friend int n::f(T*); }; int main() { return 0; }', 'cpp.namespace-member-not-found'),
    ('class A { class N { int v = 1; }; int f(N& n) { return n.v; } }; int main() { return 0; }', 'cpp.member-access'),
    ('class A { int v = 1; class N { friend int g(A& a, N&); }; }; int g(A& a, A::N& n) { return a.v; } int main() { return 0; }', 'cpp.member-access'),
    ('class A { explicit A(int x) : v(x) {} int v; friend A make(int); public: int get() { return v; } }; A other(int x) { return A(x); } int main() { return 0; }', 'cpp.member-access'),
    ('class A { ~A() {} public: A() {} friend void f(); }; void g() { A a; } int main() { g(); }', 'cpp.member-access'),
    ('class A { typedef int I; enum { k = 3 }; static int s; static int m() { return 1; } friend int f(); }; int A::s = 4; int g() { A::I i = A::k; return i + A::s + A::m(); } int main() { return g(); }', 'cpp.member-access'),
    ('class A { typedef int I; friend int f(I); }; int f(A::I x, A::I y) { return x; } int main() { return f(2, 3); }', 'cpp.member-access'),
    ('struct A { friend struct B* p; }; int main() { return 0; }', 'cpp.invalid-friend'),
    ('struct A { friend struct B { int x; }; }; int main() { return 0; }', 'cpp.invalid-friend'),
    ('struct A { friend void n::f(); }; int main() { return 0; }', 'cpp.not-a-namespace'),
    ('template<class T> struct A { friend A<T*>; int f(A<T*>& a) { return a.v; } private: int v = 1; }; int main() { A<int> a; A<int*> b; return a.f(b); }', 'cpp.member-access'),
    ('template<class T> struct A { template<class U, class V> friend struct A; int f(A<T*>& a) { return a.v; } private: int v = 1; }; int main() { A<int> a; A<int*> b; return a.f(b); }', 'cpp.redeclaration'),
    ('struct A { friend void f(A) = delete; }; int main() { f(A()); }', 'cpp.use-of-deleted-function'),
    ('struct A { int v; friend int operator<<(A a, int n) { return a.v << n; } friend int operator[](A, int); }; int main() { return 0; }', 'cpp.invalid-subscript-operator'),
    ('struct A { int v; friend A operator=(A, A); }; int main() { return 0; }', 'cpp.invalid-assignment-operator'),
    ('int f(int, int = 2); struct S { friend int f(int, int = 3) { return 1; } }; int main() { return f(1); }', 'cpp.invalid-friend'),
    ('class A { int v = 3; friend int f(int) { return 1; } public: int g() { return f(3); } }; int main() { A a; return a.g(); }', 'cpp.undeclared'),
    ('struct A {}; struct B { friend int f(A) { return 1; } }; int main() { return f(A()); }', 'cpp.undeclared'),
    ('class B { protected: static int s; typedef int T; }; int B::s = 2; class D : public B { friend int h(); }; int h() { return B::s; } int main() { return h(); }', 'cpp.member-access'),
    ('class B { protected: static int s; typedef int T; }; int B::s = 2; class D : public B { friend int h(); }; int h() { B::T x = 1; return x; } int main() { return h(); }', 'cpp.member-access'),
    ('class B { protected: static int s; typedef int T; }; int B::s = 2; class D : public B { friend class F; }; class F { int h() { return B::s; } }; int main() { return 0; }', 'cpp.member-access'),
    ('class B { protected: static int s; static int m() { return 1; } }; int B::s = 2; class D : public B { friend class F; }; class F { int h(B& d) { return d.m() + d.s; } }; int main() { return 0; }', 'cpp.member-access'),
    ('class B { protected: B() {} int w; }; class D : public B { friend int mk(); D() {} }; int mk() { B b; return 0; } int main() { return 0; }', 'cpp.member-access'),
    ('class B { protected: int f() { return 1; } }; class D : public B { friend int h(B&); }; int h(B& d) { return d.f(); } int main() { D d; return h(d); }', 'cpp.member-access'),
    ('class B { protected: enum { k = 3 }; }; class D : private B { }; int h() { return D::k; } int main() { return h(); }', 'cpp.member-access'),
    ('class B { public: enum { k = 3 }; }; class D : private B { }; int h() { return D::k; } int main() { return h(); }', 'cpp.member-access'),
    ('class B { protected: enum { k = 3 }; }; class D : public B { }; class E : public D { friend int h(); }; int h() { return D::k; } int main() { return h(); }', 'cpp.member-access'),
)
GAPS = (
    ('class A { int v = 1; template<class T> friend int T::get(A&); }; int main() { return 0; }', 'cpp.unsupported.classes'),
    ('struct A { friend int f(...) { return 1; } }; int main() { return f(A()); }', 'cpp.unsupported.variadic-functions'),
    ('union U { int v; friend int f(U u) { return u.v; } }; int main() { return 0; }', 'cpp.unsupported.classes'),
    ('template<class T> struct A { int f(); }; struct B { friend int A<int>::f(); }; int main() { return 0; }', 'cpp.unsupported.classes'),
    ('struct A { template<class T> int f(T); }; struct B { template<class T> friend int A::f(T); }; int main() { return 0; }', 'cpp.unsupported.classes'),
)


@pytest.mark.parametrize('name,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, source):
    units = (('unit.cpp', MIX + source),)
    assert compile_host_cpp(units) == compile_host_cpp(units)


@pytest.mark.parametrize('name,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, source, tmp_path, monkeypatch):
    assert run_owned_cpp((('unit.cpp', MIX + source),), tmp_path, monkeypatch) == EXPECTED[name]


@pytest.mark.parametrize('name,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, source, tmp_path):
    assert run_reference_cpp((('unit.cpp', MIX + source),), tmp_path) == EXPECTED[name]


@pytest.mark.parametrize('source', ADMITTED)
def test_valid_programs_are_admitted(source):
    CppParser(target_triple=TARGET).parse(source, 'unit.cpp')


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_other_programs_are_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple=TARGET).parse(source, 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, output
