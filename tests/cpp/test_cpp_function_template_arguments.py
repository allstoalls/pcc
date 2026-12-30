"""Functions as template arguments: `template<typename T, int (*f)(T) = nullptr>`.

N4659 [temp.param]/4,8, [temp.arg.nontype]/2, [over.over]. A parameter of
function type is a pointer. The argument is the address of one function or a
null pointer, and the body can call it directly. GAPS are valid C++17 that
stays diagnosed; INVALID must be rejected by both compilers.
"""
import re

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('member-functions', 450627, r'''
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
class Mutex {
 public:
  constexpr Mutex() = default;
  void lock();
  void unlock();
  int held() const { return state; }
  int shifted(int by) const { return state + by; }
  static int plain(int by) { return by * 2; }
 private:
  int state = 0;
};
void Mutex::lock() { state++; note(100 + state); }
void Mutex::unlock() { state--; note(200 + state); }
class Named : public Mutex { public: int id = 7; int own() { return ++id; } };
template <void (Mutex::*Acquire)(), void (Mutex::*Release)()>
class Guard {
 public:
  explicit Guard(Mutex *m) : m_(m) { (m_->*Acquire)(); }
  ~Guard() { (m_->*Release)(); }
  Guard(const Guard &) = delete;
 private:
  Mutex *const m_;
};
using Hold = Guard<&Mutex::lock, &Mutex::unlock>;
using Reverse = Guard<&Mutex::unlock, &Mutex::lock>;
template <int (Mutex::*Read)(int) const> int read(const Mutex &m, int by) { return (m.*Read)(by); }
template <class T, int (T::*Method)()> int invoke(T &object) { return (object.*Method)(); }
template <class T, int (T::*Method)() const> struct Reader {
  static int get(const T *object) { return (object->*Method)() * 3; }
  int (T::*held)() const = Method;
};
template <void (Mutex::*Action)() = nullptr> int optional(Mutex &m) {
  if (Action == nullptr) return -1;
  (m.*Action)();
  return m.held();
}
template <int (*Function)(int)> int apply(int v) { return Function(v); }
int cpp_test_entry() {
  Mutex m; Named n;
  { Hold hold(&m); note(m.held()); { Hold again(&m); note(m.held()); } }
  { Reverse other(&n); note(n.held()); }
  note(read<&Mutex::shifted>(m, 40));
  note(invoke<Named, &Named::own>(n)); note(n.id);
  Reader<Mutex, &Mutex::held> reader; note(Reader<Mutex, &Mutex::held>::get(&n)); note((m.*reader.held)());
  note(optional(m)); note(optional<&Mutex::lock>(m)); note(optional<nullptr>(m));
  note(apply<&Mutex::plain>(21)); note(apply<Mutex::plain>(4));
  return trace;
}
'''),
    ('callbacks-defaults-and-specializations', 41234928, r'''
extern "C" {
static int calls;
static int c_twice(int x) { ++calls; return 2 * x; }
int c_negate(int x) { ++calls; return -x; }
}
namespace lib {
long add(long a, int b) { return a + b; }
double half(double x) { return x / 2; }
float half(float x) { return x / 4; }
template <typename T> T cube(T x) { return x * x * x; }
}
struct Tool { static int triple(int x) { return 3 * x; } };

// The parameter's type depends on an earlier parameter; its default is null.
template <typename T, T (*map)(T), bool (*keep)(T) = nullptr>
static T sum(const T *first, int count) {
    T total = T(0);
    for (int i = 0; i < count; ++i) {
        if (keep != nullptr && !keep(first[i])) { continue; }
        total += map(first[i]);
    }
    return total;
}
template <typename T> static bool positive(T x) { return x > T(0); }

// A parameter of function type is adjusted to a pointer.
template <typename C, typename V, void set_real(C *, V), void set_imag(C *, V)>
static void store(C *out, double re, double im) {
    set_real(out, (V)re);
    (set_imag)(out, static_cast<V>(im));
}
struct Pair { float re, im; };
static void real_of(Pair *p, const float v) { p->re = v; }
static void imag_of(Pair *p, float v) { p->im = v; }

// The argument passes through a second template, and as an ordinary value.
template <int (*f)(int)> int apply(int x) { return f(x); }
template <int (*f)(int), int N> int apply_twice(int x) {
    int (*saved)(int) = f;
    return apply<f>(saved(x)) + N + (saved == f) + ((*f)(0) == 0);
}

// `checked<short, odd>` leaves one template: the other cannot take the argument.
template <typename T> static bool checked(T x) { return x == T(7); }
template <typename T, int (*test)(T)> static bool checked(T x) { return static_cast<bool>(test(x)); }
static int odd(short x) { return x & 1; }
template <typename T, bool (*one)(T), bool (*two)(double), T (*convert)(double) = nullptr>
static int classify(T x) {
    int result = one(x) * 1 + two((double)x) * 2;
    if constexpr (sizeof(T) == 2) { result += convert((double)x + 1.75) * 4; }
    return result;
}
template <typename T> static T narrow(double x) { return static_cast<T>(x); }

// Explicit specializations fill the other arguments from their defaults.
template <typename T, int N, T (*f)(T) = nullptr> int route(T x) { return (int)f(x) + N; }
template <> int route<int, 3>(int x) { return 1000 + x; }
template <> int route<int, 4, c_negate>(int x) { return 2000 + x; }

template <typename T> int outer(T x) { return apply<c_negate>((int)x) + apply<Tool::triple>((int)x); }

int cpp_test_entry() {
    const int values[5] = {3, -1, 4, -1, 5};
    const double reals[2] = {1.5, 2.5};
    long result = sum<int, c_twice>(values, 5) + 100 * sum<int, &c_twice, positive<int>>(values, 5);
    result = result * 3 + (long)(sum<double, lib::half>(reals, 2) * 8);
    result = result * 3 + (long)(sum<double, lib::cube<double>, positive<double>>(reals, 2) * 8);
    Pair pair = {0, 0};
    store<Pair, float, real_of, imag_of>(&pair, 1.5, 2.25);
    result = result * 5 + (long)(pair.re * 4 + pair.im * 4);
    result = result * 5 + apply<Tool::triple>(7) + apply<c_negate>(2) + apply_twice<c_twice, 10>(6);
    result = result * 5 + classify<short, checked<short, odd>, checked<double>, narrow<short>>(7)
             + classify<int, checked<int>, checked<double>>(7) + classify<int, checked<int>, checked<double>>(8);
    result = result * 5 + route<int, 3>(5) + route<int, 4, c_negate>(6) + route<int, 5, c_negate>(7)
             + route<int, 3, nullptr>(8) + route<long, 3, lib::cube<long>>(2);
    result = result * 3 + outer(5L) + (apply<c_negate> == apply<Tool::triple>) + calls;
    return (int)(result & 0x7fffffff);
}
'''),
    ('nested-names-and-scopes', 6981, r'''
extern "C" int c_negate(int x) { return -x; }
int plain(int x) { return x + 1; }
struct Big { int value; static Big *same(Big *b) { return b; } static int count(const Big *b, Big *c) { return b == c; } };
namespace lib {
struct Node { int value; };
int size(const Node *a, Node *b) { return a->value + b->value; }
Node *next(Node *n) { return n + 1; }
namespace deep { double half(double x) { return x / 2; } int walk(Node *a, Node *b, Big *c) { return a->value + b->value + c->value; } }
template <typename T> T cube(T x) { return x * x * x; }
template <typename T, int N> int count(T *x, const T *y) { return N + (x == y); }
template <int (*f)(const Node *, Node *)> int call(Node *n) { return f(n, n); }
template <typename T, T *(*f)(T *)> T *step(T *n) { return f(n); }
template <double (*f)(double)> double twice(double x) { return f(x) + f(x); }
}
namespace std { int inside(int x) { return x + 5; } namespace sub { int deeper(int x) { return x + 6; } } }
template <int (*f)(int)> int apply(int x) { return f(x); }
template <int (*f)(int), int (*g)(int)> int both(int x) { return f(x) * g(x); }
template <typename T, int N, T (*f)(T) = nullptr> int route(T x) { return (int)f(x) + N; }
template <typename T, int (*f)(T *, const T *)> int match(T *x) { return f(x, x); }
template <int (*f)(lib::Node *, lib::Node *, Big *)> int three(lib::Node *n, Big *b) { return f(n, n, b); }
template <int (*f)(const Big *, Big *)> int pair(Big *b) { return f(b, b); }
int cpp_test_entry() {
    lib::Node nodes[2] = {{3}, {4}};
    Big big = {9};
    int result = apply<c_negate>(2) + apply<plain>(3) + apply<apply<plain>>(4) + apply<both<plain, c_negate>>(5);
    result = result * 3 + apply<lib::cube<int>>(2) + both<lib::cube<int>, lib::cube<int>>(2);
    result = result * 3 + lib::call<lib::size>(nodes) + lib::step<lib::Node, lib::next>(nodes)->value;
    result = result * 3 + (int)lib::twice<lib::deep::half>(5) + three<lib::deep::walk>(nodes, &big);
    result = result * 3 + route<long, 3, lib::cube<long>>(2) + route<double, 4, lib::deep::half>(8);
    result = result * 3 + match<lib::Node, lib::count<lib::Node, 7>>(nodes) + match<Big, lib::count<Big, 8>>(&big);
    result = result * 3 + lib::step<Big, Big::same>(&big)->value + pair<Big::count>(&big);
    result = result * 3 + apply<std::inside>(1) + both<std::sub::deeper, std::inside>(1);
    return result;
}
'''),
    ('calls-through-converted-addresses', 75988, r'''
static int calls;
static int one(int x) { ++calls; return x + 1; }
static int ignore(const int *p) { return *p; }
static long wide(long x) { return x * 2; }
template <int (*f)(int)> static int through(int x) { return (calls += 10, f)(x) + (&*f)(x) + ((int (*)(int))f)(x); }
int cpp_test_entry() {
    int value = 41;
    int r = ((int (*)(void *))ignore)(&value);
    r = r * 3 + ((int (*)(int, int))one)(5, 6);
    r = r * 3 + (calls += 100, one)(7);
    r = r * 3 + (calls += 100, &one)(7) + ((calls += 3, true) ? &one : nullptr)(1);
    r = r * 3 + (int)((unsigned long (*)(unsigned long))wide)(9ul);
    r = r * 3 + through<one>(4);
    return r * 7 + calls;
}
'''),
)
ADMITTED = (
    'int w(int x){return x;} static int (*p)(int)=(0,w); int main(){ return p(0); }',
    'template<class T> void v(T){} template<void (*f)(int)> static int h(){ f(1); return 0;} int main(){ return h<v<int>>(); }',
    'int g(int x)noexcept{return x+1;} template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<g>(1)-2; }',
    'int g(int x){return x+1;} template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<g>(1)-2+h<&g>(2)-3; }',
    'int g(int x){return x+1;} template<int f(int)> int h(int x){return (f)(x);} int main(){ return h<g>(1)-2; }',
    'int g(int x){return x+1;} double g(double x){return x+2;} template<typename T, T (*f)(T)> T h(T x){return f(x);} int main(){ return h<int,g>(1)-2+(int)(h<double,g>(1.0)-3.0); }',
    'int g(int x){return x+1;} template<int (*f)(int)=nullptr> static int h(int x){return f?f(x):-1;} int main(){ return h(1)+1+h<g>(1)-2+h<nullptr>(0)+1; }',
    'int g(int x){return x+1;} template<typename T, T (*f)(T)=nullptr> static int h(T x){return f==nullptr?7:f(x);} int main(){ return h(1)-7+h<int>(1)-7+h<int,g>(1)-2; }',
    'int g(int x){return x+1;} template<int (*f)(int)=g> static int h(int x){return f(x);} int main(){ return h(1)-2+h<>(1)-2; }',
    'static int g(int x){return x+1;} template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<g>(1)-2; }',
    'static int g(int x){return x+1;} template<int (*f)(int)> static int h(int x){return f(x);} int main(){ return h<g>(1)-2; }',
    'extern "C" int abs(int); template<int (*f)(int)> static int h(int x){return f(x);} int main(){ return h<abs>(-1)-1; }',
    'template<typename T> static bool inf(T x){return x>T(100);} template<typename T,int (*f)(T)> static bool inf(T x){return static_cast<bool>(f(x));} static int k(short x){return x==5;} template<typename T, bool (*a)(T)=nullptr, bool (*b)(double)=nullptr> static int go(T x){ return a(x)*2+b((double)x); } int main(){ return go<short,inf<short,k>,inf<double>>(5)-2+go<int,inf<int>,inf<double>>(500)-3; }',
    'template<typename T> static T conv(double x){return static_cast<T>(x);} template<typename T, T (*c)(double)> static T go(double x){ return (c)(x); } int main(){ return go<int,conv<int>>(3.9)-3+(int)go<float,conv<float>>(2.0)-2; }',
    'template<typename C, typename F, void re(C*,F), void im(C*,F)> static int go(){ C c[2]; re(c,(F)1.5); im(c+1,(F)2.5); return c[0]==1.5f && c[1]==5.0f ? 0 : 1; } static void r(float*p,const float v){*p=v;} static void i(float*p,float v){*p=2*v;} int main(){ return go<float,float,r,i>(); }',
    'int g(int x){return x+1;} template<int (*f)(int)> static int h(int x){return f(x);} template<int (*f)(int)> static int k(int x){return h<f>(x);} int main(){ return k<g>(1)-2; }',
    'int g(int x){return x+1;} template<int (*f)(int)> static int h(int x){ int (*q)(int)=f; return q(x)+(*f)(x)+(q==f)+(f==g); } int main(){ return h<g>(1)-6; }',
    'int g(int x){return x+1;} int g2(int x){return x+2;} template<int (*f)(int)> static int h(int x){return f(x);} template<> int h<g2>(int x){return x*100;} int main(){ return h<g>(1)-2+h<g2>(1)-100; }',
    'int g(int x){return x+1;} template<typename T,int N,T (*f)(T)=nullptr> static int h(T x){return f(x)+N;} template<> int h<int,3>(int x){return x*100;} int main(){ return h<int,3>(1)-100+h<int,4,g>(1)-6+h<int,3,nullptr>(1)-100; }',
    'int g(int x){return x+1;} typedef int (*F)(int); template<F f> int h(int x){return f(x);} int main(){ return h<g>(1)-2; }',
    'typedef int F(int); int g(int x){return x+1;} template<F f> int h(int x){return f(x);} int main(){ return h<g>(1)-2; }',
    'typedef int F(int); int g(int x){return x+1;} template<F *f> int h(int x){return f(x);} int main(){ return h<g>(1)-2; }',
    'struct S{ static int g(int x){return x+1;} }; template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<S::g>(1)-2; }',
    'namespace n{ int g(int x){return x+1;} } template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<n::g>(1)-2; }',
    'template<typename T,int *(*f)(T*)> static T h(T x){return *f(&x);} int *g(int *p){*p+=1;return p;} int main(){ return h<int,g>(1)-2; }',
    'template<int (*f)(int)> int h(int x); int g(int x){return x;} int main(){ return sizeof(h<g>(1))-4; }',
    'template<int N, int (*f)(int)> static int h(){ return f(N);} int g(int x){return x;} int main(){ return h<(1>2),g>(); }',
    'int g(int x){return x;} template<int (*f)(int)> static int h(){ return f(0);} template<class T> T w(T x){ return x+h<g>(); } int main(){ return w(0); }',
    'int g(int x){return x;} template<class T,T (*f)(T)> static T h(){ return f(0);} template<class T> T w(T x){ return x+h<T,g>(); } int main(){ return w(0); }',
    'template<class T, int (*f)(const T&)> static int h(T x){ return f(x);} int g(const int &p){return p;} int main(){ return h<int,g>(0); }',
    'template<class T,class U> static U f(T x){return x;} int main(){ int (*p)(int)=f<int,int>; return p(0); }',
    'template<class T,class U=long> static T f(T x){return x+sizeof(U);} template<int (*g)(int)> static int h(int x){return g(x);} int main(){ return h<f<int>>(0)-8; }',
    'template<class T> static T f(T x){return x;} template<int N> static int f(int x){return x+N;} int main(){ int (*p)(int)=f<int>; int (*q)(int)=&f<3>; return p(0)+q(1)-4; }',
    'template<class T> static T f(T x){return x;} static int g(int x){return x;} template<class T,T (*a)(T),T (*b)(T)=nullptr> static T h(T x){ return b?b(x):a(x);} int main(){ void *p=(void*)&h<int,f<int>>; void *q=(void*)&h<int,f<int>,g>; return (p==q)+((int(*)(int))q)(0); }',
    'int w(int x){return x;} template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<(int(*)(int))w>(0); }',
    'int w(int x){return x;} template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<(w)>(0); }',
    'int w(int x){return x;} template<int (*f)(int)> int h(int x){return f(x);} template<int (*f)(int)> int k(int x){ return h<f>(x)+h<(int(*)(int))f>(x); } int main(){ return k<w>(0); }',
    'int w(int x){return x;} static void (*p)(long)=(void(*)(long))w; int main(){ return p==nullptr; }',
)
INVALID = (
    ('struct S { void f(); void f2() const; int g(); }; struct U { void f(); }; template <void (S::*M)()> void call(S &s) { (s.*M)(); } S s; void h() { call<&U::f>(s); }', 'cpp.invalid-template-argument'),
    ('struct S { void f(); void f2() const; int g(); }; struct U { void f(); }; template <void (S::*M)()> void call(S &s) { (s.*M)(); } S s; void h() { call<&S::f2>(s); }', 'cpp.invalid-template-argument'),
    ('struct S { void f(); void f2() const; int g(); }; struct U { void f(); }; template <void (S::*M)()> void call(S &s) { (s.*M)(); } S s; void (S::*p)() = &S::f; void h() { call<p>(s); }', 'cpp.nonconstant-template-argument'),
    ('template <class T, int (T::*M)()> int h() { return 1; } int k() { return h<int, nullptr>(); }', 'cpp.no-viable-overload'),
    ('int g(int x){return x+1;} template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<0>(1); }', 'cpp.unsupported.non-type-template-parameters'),
    ('int g(int x){return x+1;} template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<int>(1); }', 'cpp.template-argument-kind'),
    ('int g(long x){return x+1;} template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<g>(1); }', 'cpp.invalid-template-argument'),
    ('int g(long x){return x+1;} template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<&g>(1); }', 'cpp.invalid-template-argument'),
    ('int g(int x){return x+1;} int (*p)(int)=g; template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<p>(1); }', 'cpp.nonconstant-template-argument'),
    ('template<typename T> static T conv(double x){return static_cast<T>(x);} template<typename T, T (*c)(double)> static T go(double x){ return (c)(x); } int main(){ return go<int,conv<float>>(3.9)-3; }', 'cpp.invalid-template-argument'),
    ('int g(int x){return x+1;} template<int (*f)(int)> static int h(int x){f=nullptr;return f(x);} int main(){ return h<g>(1)-2; }', 'cpp.not-lvalue'),
    ('int g(int x){return x+1;} template<int (*f)(int)> static int h(int x){return (&f)!=nullptr;} int main(){ return h<g>(1)-1; }', 'cpp.not-lvalue'),
    ('int g(int x,...); template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<g>(1)-2; }', 'cpp.unsupported.function-pointers'),
    ('int g(int x){return x+1;} template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h((1)); }', 'cpp.no-viable-overload'),
    ('int g(int x)=delete; template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<g>(1); }', 'cpp.use-of-deleted-function'),
    ('template<class T,class U> static T f(T x){return x;} template<int (*g)(int)> static int h(int x){return g(x);} int main(){ return h<f<int>>(0); }', 'cpp.no-matching-function'),
    ('template<class T, int N> static T f(T x){return x;} int main(){ int (*p)(int)=f<int>; return p(0); }', 'cpp.no-matching-function'),
    ('long w(long x){return x;} template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<(int(*)(int))w>(0); }', 'cpp.invalid-template-argument'),
    ('int w(int x){return x;} template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<(int(*)(int))(void*)w>(0); }', 'cpp.unsupported.non-type-template-parameters'),
    ('int w(int x){return x;} int (*p)(int)=w; template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<p>(0); }', 'cpp.nonconstant-template-argument'),
    ('int w(int x){return x;} int (*const p)(int)=w; template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<p>(0); }', 'cpp.nonconstant-template-argument'),
)
GAPS = (
    ('struct S { void f(); void f(int); }; template <void (S::*M)()> void call(S &s) { (s.*M)(); } S s; void h() { call<&S::f>(s); }', 'cpp.unsupported.member-pointers'),
    ('struct S { virtual void f(); }; template <void (S::*M)()> void call(S &s) { (s.*M)(); } void h(S &s) { call<&S::f>(s); }', 'cpp.unsupported.member-pointers'),
    ('struct S { int v; }; template <int S::*M> int get(S &s) { return s.*M; } S s; int h() { return get<&S::v>(s); }', 'cpp.unsupported.syntax'),
    ('int g(int x){return x+1;} template<typename T, T (*f)(T)=g> static int h(T x){return f(x);} int main(){ return h(1)-2; }', 'cpp.unsupported.template-default-arguments'),
    ('template<int *p> int h(){return *p;} int x; int main(){return h<&x>();}', 'cpp.unsupported.non-type-template-parameters'),
    ('template<int &p> int h(){return p;} int x; int main(){return h<x>();}', 'cpp.unsupported.non-type-template-parameters'),
    ('template<int (&p)(int)> int h(){return p(1);} int x(int a){return a-1;} int main(){return h<x>();}', 'cpp.unsupported.non-type-template-parameters'),
    ('template<int (*)(int)> int h(){return 0;} int x(int a){return a-1;} int main(){return h<x>();}', 'cpp.unsupported.non-type-template-parameters'),
    ('template<int (*f)(int), int (*k)(int)=f> static int h(int x){return k(x);} int g(int x){return x;} int main(){ return h<g>(0); }', 'cpp.unsupported.template-default-arguments'),
    ('template<class T> void v(T){} template<void (*f)(int)> static int h(){ f(1); return 0;} int main(){ return h<v>(); }', 'cpp.unsupported.non-type-template-parameters'),
    ('template<class T> void v(T){} template<class T> void v(T*){} template<void (*f)(int)> static int h(){ f(1); return 0;} int main(){ return h<v<int>>(); }', 'cpp.unsupported.template-id-values'),
    ('template<void (*f)(int[2])> static int h(){ int a[2]={1,2}; f(a); return a[1];} void g(int *p){p[1]=0;} int main(){ return h<g>(); }', 'cpp.unsupported.arrays-or-lambdas'),
    ('template<class T,class U> static U f(T x){return x;} template<int (*g)(int)> static int h(int x){return g(x);} int main(){ return h<f<int>>(0); }', 'cpp.unsupported.template-id-values'),
    ('template<class T,class U=long> static U f(T x){return x;} int main(){ long (*p)(int)=f<int>; return p(0); }', 'cpp.unsupported.template-id-values'),
    ('template<class T,class U=long> static U f(T x){return x;} int main(){ int (*p)(int)=f<int>; return p(0); }', 'cpp.unsupported.template-id-values'),
    ('int w(int x){return x;} template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<(0,w)>(0); }', 'cpp.unsupported.non-type-template-parameters'),
    ('int w(int x){return x;} template<int (*f)(int)> int h(int x){return f(x);} int main(){ return h<true?w:nullptr>(0); }', 'cpp.unsupported.non-type-template-parameters'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(linux) == compile_host_cpp(linux)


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


@pytest.mark.parametrize('source', ADMITTED)
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, output


def test_a_function_argument_shares_the_substitutions_of_its_template():
    """Itanium C++ ABI 5.1.5.4 and 5.1.10; these are Apple clang's names."""
    source = next(row[2] for row in PROGRAMS if row[0] == 'nested-names-and-scopes')
    ir = compile_host_cpp(units(source)).ir[0]
    names = (
        '_Z4bothIXadL_ZN3lib4cubeIiEET_S2_EEXadL_ZNS1_IiEES2_S2_EEEii',
        '_Z4bothIXadL_ZNSt3sub6deeperEiEEXadL_ZSt6insideiEEEii',
        '_Z4pairIXadL_ZN3Big5countEPKS0_PS0_EEEiS3_',
        '_Z5applyIXadL_ZS_IXadL_Z5plainiEEEiiEEEii',
        '_Z5matchIN3lib4NodeETnPFiPT_PKS2_EXadL_ZNS0_5countIS1_Li7EEEiS3_S5_EEEiS3_',
        '_Z5routeIlLi3ETnPFT_S0_EXadL_ZN3lib4cubeIlEES0_S0_EEEiS0_',
        '_Z5threeIXadL_ZN3lib4deep4walkEPNS0_4NodeES3_P3BigEEEiS3_S5_',
        '_ZN3lib4callIXadL_ZNS_4sizeEPKNS_4NodeEPS1_EEEEiS4_',
        '_ZN3lib4stepINS_4NodeETnPFPT_S3_EXadL_ZNS_4nextEPS1_EEEES3_S3_',
    )
    defined = set(re.findall(r"define [^@]*@(_Z\w+)", ir))
    assert [name for name in names if name not in defined] == []


def test_the_names_of_member_function_arguments():
    # The reference compiler gives these names. The const function type is a substitution candidate.
    source = '''struct Mutex { void lock(); int held() const; };
template <void (Mutex::*A)()> void f() {}
template <class T, int (T::*M)() const> void g() {}
template <class T, int (T::*M)() const> struct G { static void h() {} };
template <void (Mutex::*A)() = nullptr> void n() {}
void use() { f<&Mutex::lock>(); g<Mutex, &Mutex::held>(); G<Mutex, &Mutex::held>::h(); n(); }
int cpp_test_entry() { use(); return 0; }'''
    ir = compile_host_cpp(units(source)).ir[0]
    defined = set(re.findall(r"define [^@]*@(_Z\w+)", ir))
    for name in ('_Z1fIXadL_ZN5Mutex4lockEvEEEvv', '_Z1gI5MutexTnMT_KFivEXadL_ZNKS0_4heldEvEEEvv',
                 '_ZN1GI5MutexXadL_ZNKS0_4heldEvEEE1hEv', '_Z1nILM5MutexFvvE0EEvv'):
        assert name in defined
