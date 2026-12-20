"""Class templates bound per instance, operator functions and placeholder types.

N4659 [temp.class.spec], [temp.expl.spec], [temp.param]/4, [over.oper],
[over.match.oper], [dcl.spec.auto], [namespace.udecl], [temp.variadic]. NumPy's
selection.cpp and binsearch.cpp index through partial specializations with a
call operator and read comparison functions from `static constexpr auto`
members; string_buffer.h writes its cursor as `Buffer<enc>` with operators.
GAPS are valid C++17 that stays diagnosed; INVALID must be rejected by both
compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('repeated-using-keeps-first-visibility', 42, r'''
namespace common { using Size = unsigned long; }
namespace owner {
    using common::Size;
    template<class T> struct View {
        typedef T value_type;
        Size count;
        int size() const { return int(count); }
    };
    using common::Size;
}
int cpp_test_entry() {
    owner::View<int> view;
    view.count = 42;
    return view.size();
}
'''),
    ('member-arrow-chain', 42, r'''
struct Item { int n; int read() const { return n; } };
struct Cursor {
    Item *p;
    int *calls;
    Item *operator->() const { ++*calls; return p; }
};
struct View {
    Cursor *cursor;
    Cursor &operator->() const { return *cursor; }
};
View &select(View &view, int *hits) { ++*hits; return view; }
int cpp_test_entry() {
    int calls=0;
    int hits=0;
    Item item{37};
    Cursor cursor{&item, &calls};
    View view{&cursor};
    select(view, &hits)->n += 2;
    int n = view->read();
    return n + hits + calls;
}
'''),
    ('member-arrow-const', 42, r'''
struct Item { int n; };
template<class T> struct Ptr {
    T *first;
    T *second;
    T* operator->() { return first; }
    const T* operator->() const { return second; }
};
int read(const Ptr<Item>& src) { return src->n; }
int cpp_test_entry() {
    Item a{40};
    Item b{2};
    Ptr<Item> ptr{&a, &b};
    return ptr->n + read(ptr);
}
'''),
    ('partial-and-full-specializations', 5409, r'''
template <typename T, bool arg> struct Box { T *v; explicit Box(T *v, long *) : v(v) {} T &at(long i) const { return v[i]; } };
template <typename T> struct Box<T, true> { long *t; Box(T *, long *t) : t(t) {} long &at(long i) const { return t[i]; } };
template <> struct Box<char, true> { int k; Box(char *, long *) : k(7) {} int at(long i) const { return k + (int)i; } };
int cpp_test_entry() {
    int v[3] = {1, 2, 3}; long t[3] = {10, 20, 30}; char c[1] = {0};
    Box<int, false> a(v, t); Box<int, true> b(v, t); Box<char, true> d(c, t);
    a.at(1) = 5; b.at(2) = 40;
    return v[1] * 1000 + (int)t[2] * 10 + d.at(2);
}
'''),
    ('enum-template-parameters', 12934, r'''
enum side_t { left, right };
enum class Enc : unsigned char { A, B = 200 };
template <side_t side> int which() { return side == left ? 1 : 2; }
template <Enc e, class T> int size_of(T const &v) { return e == Enc::B ? (int)sizeof(T) + v : v; }
template <Enc e> struct Buf { char *p; int kind() const { switch (e) { case Enc::A: return 3; case Enc::B: return 4; } return 0; } };
int cpp_test_entry() {
    char c = 0; Buf<Enc::A> a; Buf<Enc::B> b; a.p = &c; b.p = &c;
    return which<left>() * 10000 + which<right>() * 1000 + size_of<Enc::B>(5) * 100 + a.kind() * 10 + b.kind();
}
'''),
    ('operator-functions', 811301, r'''
struct V { int x;
  V &operator+=(int n) { x += n; return *this; }
  V &operator-=(int n) { x -= n; return *this; }
  V &operator++() { x++; return *this; }
  V operator++(int) { V old = *this; x++; return old; }
  V &operator--() { --x; return *this; }
  V operator--(int) { V old = *this; x--; return old; }
  int operator*() const { return x; }
  int operator-() const { return -x; }
  bool operator!() const { return x == 0; }
  int operator()(int a, int b) const { return x * a + b; }
  int operator()() { return x; }
};
V operator+(V a, int n) { a += n; return a; }
int operator-(V const &a, V const &b) { return a.x - b.x; }
bool operator==(V a, V b) { return a.x == b.x; }
bool operator<(V const &a, V const &b) { return a.x < b.x; }
namespace n { struct W { int v; }; W operator*(W a, W b) { W r; r.v = a.v * b.v; return r; } }
int cpp_test_entry() {
  V a; a.x = 3; V b = a;
  a += 4; a -= 1; ++a; a++; --b; b--;                 // a 8, b 1
  V c = a + 5;                                        // 13
  n::W w; w.v = 7; n::W y = w * w;                    // 49
  int s = *a * 100 + (c - b) + -b;                    // 800 + 12 - 1 = 811
  s = s * 10 + (a == b) + (b < a) * 2 + (!b) * 4;     // 8112
  V old = a++;
  return s * 100 + a(2, 3) + c() + y.v + *(a + 1) + old.x;
}
'''),
    ('class-template-operators', 719222, r'''
enum class ENC { A, U };
template <ENC enc> struct Buf {
  char *buf; char *after;
  inline Buf() { buf = after = 0; }
  inline Buf(char *b, long n) { buf = b; after = b + n; }
  inline Buf<enc> &operator+=(long n) { switch (enc) { case ENC::A: buf += n; break; case ENC::U: buf += 4 * n; break; } return *this; }
  inline Buf<enc> &operator-=(long n) { buf -= enc == ENC::A ? n : 4 * n; return *this; }
  inline Buf<enc> &operator++() { *this += 1; return *this; }
  inline Buf<enc> operator++(int) { Buf<enc> old = *this; *this += 1; return old; }
  inline Buf<enc> &operator--() { *this -= 1; return *this; }
  inline int operator*() { return *buf; }
  inline long left() { Buf tmp(buf, 0); long n = 0; while (tmp.buf < after) { ++tmp; n++; } return n; }
};
template <ENC enc> inline Buf<enc> operator+(Buf<enc> lhs, long rhs) { return lhs += rhs; }
template <ENC enc> inline long operator-(Buf<enc> lhs, Buf<enc> rhs) { return enc == ENC::A ? lhs.buf - rhs.buf : (lhs.buf - rhs.buf) / 4; }
template <ENC enc> inline Buf<enc> operator-(Buf<enc> lhs, long rhs) { return lhs -= rhs; }
template <ENC enc> inline bool operator<(Buf<enc> a, Buf<enc> b) { return a.buf < b.buf; }
template <ENC enc> inline bool operator==(Buf<enc> a, Buf<enc> b) { return !(a < b) && !(b < a); }
template <ENC enc> static inline int sum(Buf<enc> b, Buf<enc> end) { int s = 0; while (b < end) { s = s * 3 + *b; ++b; } return s; }
int cpp_test_entry() {
  char t[16] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 1, 2, 3, 4, 5, 6, 7};
  Buf<ENC::A> a(t, 16); Buf<ENC::U> u(t, 16);
  int r = sum(a + 1, a + 5) * 7 + sum(u, u + 3);
  r = r * 10 + (int)((u + 3) - (u + 1));
  ++a; --a; a++;
  return r * 100 + (int)a.left() + (int)u.left() + (a == a + 0) + *a;
}
'''),
    ('numpy-selection-shapes', 3160434, r'''
#include <utility>
#include <type_traits>
template <typename type, bool arg> struct Sortee { type *v; Sortee(type *v, long *) : v(v) {} type &operator()(long i) const { return v[i]; } };
template <bool arg> struct Idx { Idx(long *) {} long operator()(long i) const { return i; } };
template <typename type> struct Sortee<type, true> { long *tosort; Sortee(type *, long *tosort) : tosort(tosort) {} long &operator()(long i) const { return tosort[i]; } };
template <> struct Idx<true> { long *tosort; Idx(long *tosort) : tosort(tosort) {} long operator()(long i) const { return tosort[i]; } };
struct itag { using type = int; static int less(int const &a, int const &b) { return a < b; } };
struct dtag { using type = double; static int less(double const &a, double const &b) { return a < b || (b != b && a == a); } };
template <typename Tag, bool arg, typename type> static int sel(type *v, long *tosort, long num);
template <class T> static constexpr bool inexact() { return !std::is_integral<T>::value; }
template <typename Tag, bool arg, typename type>
static inline void sortn(type *v, long *tosort, long num) {
  Idx<arg> idx(tosort); Sortee<type, arg> sortee(v, tosort);
  for (long i = 0; i < num; i++) for (long j = i; j > 0 && Tag::less(v[idx(j)], v[idx(j - 1)]); j--) std::swap(sortee(j), sortee(j - 1));
}
template <typename Tag, bool arg, typename type> static int sel(type *v, long *tosort, long num) {
  if (inexact<type>() && num == 1) return 1;
  sortn<Tag, arg>(v, tosort, num); return 0;
}
int cpp_test_entry() {
  int a[5] = {5, 2, 4, 1, 3}; double d[4] = {2.5, 0.5, 9.0, 1.5}; long t[4] = {0, 1, 2, 3};
  int s = sel<itag, false>(a, (long *)nullptr, 5) + sel<dtag, true>(d, t, 4);
  for (int i = 0; i < 5; i++) s = s * 10 + a[i];
  for (int i = 0; i < 4; i++) s = s * 4 + (int)t[i];
  return s;
}
'''),
    ('placeholder-and-class-constants', 2314298, r'''
struct T1 { typedef int type; static bool less(const int &a, const int &b) { return a < b; } static bool less_equal(const int &a, const int &b) { return a <= b; } };
enum side_t { left, right };
template <class Tag, side_t side> struct cmp_of;
template <class Tag> struct cmp_of<Tag, left> { static constexpr auto value = Tag::less; };
template <class Tag> struct cmp_of<Tag, right> { static constexpr auto value = Tag::less_equal; };
template <class Tag, side_t side> static int count(const typename Tag::type *v, int n, int k) {
  auto cmp = cmp_of<Tag, side>::value; int r = 0;
  for (auto i = 0; i < n; i++) if (cmp(v[i], k)) r++;
  return r;
}
struct P { int a; int b[2]; };
int f1(int x) { return x + 1; }
static int f2(int x) { return x * 2; }
struct Q { typedef int (*F)(int); struct E { int k; F f[2]; }; static constexpr P p = {1, 2, 3}; static constexpr E e = {7, {f1, f2}}; static constexpr auto n = 5L; static constexpr F g = f2; };
constexpr P Q::p;
constexpr long Q::n;
const P *pp() { return &Q::p; }
struct D : Q { using Q::p; using Q::E; };
int cpp_test_entry() {
  int v[5] = {3, 1, 4, 1, 5};
  const auto z = 2.5f;
  auto q = v; auto r = *q; auto c = 'a'; auto u = 3u;
  long s = count<T1, left>(v, 5, 3) * 10 + count<T1, right>(v, 5, 3);
  s = s * 100 + Q::p.a + Q::p.b[0] * 2 + Q::p.b[1] * 3;
  s = s * 100 + Q::e.f[0](Q::e.k) + Q::e.f[1](Q::e.k) + Q::n;
  s = s * 10 + (pp() == &Q::p) + (D::p.a == 1);
  return s + (int)(z * 2) + q[2] + r + sizeof(c) + sizeof(u) + Q::g(4) + (u - 4 > 0);
}
'''),
    ('dependent-function-pointer-result', 610, r'''
enum E { a, b };
enum S2 { x, y };
typedef int (F)(int);
int f1(int v) { return v + 1; } int f2(int v) { return v * 2; }
template <E e> struct B { using T = F *; };
template <E e> static inline typename B<e>::T get(int *d, S2 s) { return s == x ? f1 : f2; }
int cpp_test_entry() { int z = 0; return get<a>(&z, x)(5) * 100 + get<b>(&z, y)(5); }
'''),
)
ADMITTED = (
    'struct S{int x;S*operator->(){return this;}};int f(S s){return s->x;}',
    'struct S{int x;int operator()(int a=3){return a;}};int f(S s){return s();}',
    'struct S{int x;};int operator-(S a){return a.x;}int f(S s){return -s;}',
    'struct S{int x;};S&operator++(S&a){++a.x;return a;}S operator++(S&a,int){S o=a;++a.x;return o;}int f(S s){++s;return s++.x;}',
    'struct S{int x;};int operator+(S a,int b){return 1;}int operator+(S a,long b){return 2;}int f(S s){return s+1;}',
    'struct S{int x;int operator<(S o){return x<o.x;}};int f(S a,S b){return a<b;}',
    'namespace n{struct S{int x;};S operator+(S a,S b){a.x+=b.x;return a;}}int f(n::S a){return (a+a).x;}',
    'namespace n{struct S{int x;};}n::S operator+(n::S a,n::S b){a.x+=b.x;return a;}namespace m{int f(n::S a){return (a+a).x;}}',
    'template<int N>struct B{int a[N];};int f(){B<3> b;b.a[1]=2;return sizeof b;}',
    'enum E{a,b};template<E e>int f(){return e;}int g(){return f<a>();}',
    'enum class E{a,b};template<E e>struct X{int v;};template<>struct X<E::b>{char c;};int s=sizeof(X<E::b>);',
    'enum E{a};template<int n>int f(){return n;}int g(){return f<a>();}',
    'enum E{a,b};template<E e>int f(){E x=e;x=b;return x;}int g(){return f<a>();}',
    'template<class T>struct B{typedef T t;t v;t get()const{return v;}};int f(){B<long> b;b.v=3;return b.get();}',
    'template<class T>struct B{typedef T t;};B<int>::t x=3;',
    'template<class T>struct B{int f(T t){return t.nothing;}explicit B(T){}};int g(){B<int> b(3);return 0;}',
    'template<class T>struct B{static constexpr int n=sizeof(T);explicit B(T){}};int a[B<int>::n];',
    'int f(){auto x=nullptr;return x==nullptr;}',
    'int g(int);int f(){auto p=g;return p(1);}',
    'int f(){auto s="abc";return s[1];}',
    'struct P{int a;};struct S{static constexpr P p={1};};const P*f(){return &S::p;}',
    'template<class...T>struct L{static constexpr int n=sizeof...(T);};int a[L<int,char>::n];',
    'template<class T,class...U>struct L{static constexpr int n=sizeof...(U);};int a[L<int,char>::n];',
    'struct S{static int f(int);};int (*p)(int)=&S::f;int (*q)(int)=S::f;',
    'namespace n{inline int f(){return 4;}}int (*p)()=n::f;',
    'struct S;int f(S*p){*p;return 0;}',
    'struct S{int a;};void f(S*p){*p;}',
    'struct S{int a;};S&g(S*p){return *p;}void f(S*p){g(p);}',
    'struct B{int g(int){return 1;}};struct D:B{using B::g;int h(){return g(1);}};',
    'template<class T>struct B{B(T v):v(v){}template<class U>U as()const{return (U)v;}T v;};double f(){B<int> b(3);return b.as<double>();}',
    'template<int...n>struct L{static constexpr int k=sizeof...(n);};int a[L<1,2>::k];',
)
INVALID = (
    ('struct S{};S*operator->(S&);', 'cpp.invalid-operator-function'),
    ('struct S{static S*operator->();};', 'cpp.invalid-operator-function'),
    ('struct S{S*operator->(int);};', 'cpp.invalid-operator-function'),
    ('struct S{S&operator->(){return *this;}};int f(S& s){return s->x;}', 'cpp.circular-arrow'),
    ('struct S{int operator->(){return 1;}};int f(S& s){return s->x;}', 'cpp.invalid-member-access'),
    ('class S{S*operator->();public:int x;};int f(S& s){return s->x;}', 'cpp.member-access'),
    ('struct S{S*operator->()=delete;int x;};int f(S& s){return s->x;}', 'cpp.use-of-deleted-function'),
    ('struct S{int x;S&operator+=(int n){x+=n;return *this;}};int f(const S&s){s+=1;return s.x;}', 'cpp.no-viable-overload'),
    ('struct S{int x;};int f(S a,S b){return a+b;}', 'cpp.unsupported.class-operators'),
    ('struct S{int x;};bool f(S a,S b){return a==b;}', 'cpp.unsupported.class-operators'),
    ('struct S{int x;int operator*(){return x;}};int f(const S&s){return *s;}', 'cpp.no-viable-overload'),
    ('struct S{int x;};int operator+(int a,int b){return a;}', 'cpp.invalid-operator-function'),
    ('struct S{int x;int operator+(int a,int b){return a;}};', 'cpp.invalid-operator-function'),
    ('struct S{int x;int operator!(int a){return a;}};', 'cpp.invalid-operator-function'),
    ('struct S{int x;S operator++(long){return *this;}};', 'cpp.invalid-operator-function'),
    ('struct S{int x;};S operator=(S&a,int b){return a;}', 'cpp.invalid-assignment-operator'),
    ('struct S{int x;};int operator[](S a,int b){return b;}', 'cpp.invalid-subscript-operator'),
    ('struct S{int x;};int operator()(S a,int b){return b;}', 'cpp.invalid-operator-function'),
    ('struct S{int x;int operator+(int a=3){return a;}};', 'cpp.invalid-operator-function'),
    ('struct S{int x;};struct T{int y;};int operator+(S a,T b){return a.x+b.y;}int f(S s,T t){return t+s;}', 'cpp.no-viable-overload'),
    ('struct S{int x;};int operator+(S a,int b){return 1;}int operator+(S a,long b){return 2;}int f(S s){return s+1u;}', 'cpp.ambiguous-overload'),
    ('template<class T,bool b>struct B{T v;};template<class T>struct B<T,true>{int w;};int f(){B<int,true> x;x.v=1;return 0;}', 'cpp.no-member'),
    ('template<class T,bool b>struct B{T v;};template<class T>struct B<T,true>{int w;};int f(){B<int,false> x;x.w=1;return 0;}', 'cpp.no-member'),
    ('template<class T>struct B{T v;};template<>struct B<int>{int w;};template<>struct B<int>{int z;};', 'cpp.redeclaration'),
    ('template<class T>struct B{T v;};B<int> g;template<>struct B<int>{int w;};', 'cpp.unsupported.class-templates'),
    ('template<class T,class U>struct B{};template<class T>struct B<T,int>{int a;};template<class T>struct B<int,T>{int b;};B<int,int> x;', 'cpp.unsupported.class-templates'),
    ('template<class T,class U>struct B{};template<class T>struct B<T,int>{int a;};B<int,char> x;int f(){return x.a;}', 'cpp.no-member'),
    ('template<class T>struct B{T v;};template<class T>struct B<T>{int a;};', 'cpp.unsupported.class-templates'),
    ('template<class T,class U>struct B{};template<class T,class U>struct B<T,T>{int a;};', 'cpp.unsupported.class-templates'),
    ('enum E{a,b};template<E e>int f(){return e;}int g(){return f<1>();}', 'cpp.invalid-template-argument'),
    ('enum E{a,b};enum F{c};template<E e>int f(){return e;}int g(){return f<c>();}', 'cpp.invalid-template-argument'),
    ('enum class E{a,b};template<E e>struct X{int v;};X<E::a> p;X<E::b>*q=&p;', 'cpp.invalid-conversion'),
    ('enum E{a,b};template<E e>int f(){e=b;return 0;}int g(){return f<a>();}', 'cpp.not-lvalue'),
    ('template<class T>struct B{typedef typename T::u t;};B<int> b;', 'cpp.not-a-namespace'),
    ('template<class T>struct B{int f(T t){return t.nothing;}explicit B(T){}};int g(){B<int> b(3);return b.f(2);}', 'cpp.invalid-member-access'),
    ('template<class T>struct B{explicit B(T v):v(v){}T v;};B<int> f(){return 3;}', 'cpp.unsupported.class-conversions'),
    ('template<class T>struct B{explicit B(T v):v(v){}T v;};int f(){B<int> b=3;return b.v;}', 'cpp.no-viable-overload'),
    ('int f(){auto x=1,y=2.0;return x;}', 'cpp.unsupported.placeholder-types'),
    ('int f(){auto x;return 0;}', 'cpp.unsupported.placeholder-types'),
    ('int f(){auto x={1,2};return 0;}', 'cpp.unsupported.placeholder-types'),
    ('int f(){auto *p=0;return 0;}', 'cpp.unsupported.placeholder-types'),
    ('void g();int f(){auto x=g();return 0;}', 'cpp.invalid-placeholder'),
    ('int f(auto x){return x;}', 'cpp.unsupported.syntax'),
    ('int f(){const auto x=1;x=2;return x;}', 'cpp.const-assignment'),
    ('int g(int);int g(long);int f(){auto p=g;return 0;}', 'cpp.invalid-placeholder'),
    ('struct S{auto x=1;};', 'cpp.unsupported.syntax'),
    ('struct S{static auto x=1;};', 'cpp.unsupported.static-data-members'),
    ('struct S{static constexpr auto x;};', 'cpp.unsupported.placeholder-types'),
    ('struct S{static constexpr int x=3;};constexpr long S::x;', 'cpp.conflicting-object-type'),
    ('struct S{static constexpr int x=3;};constexpr int S::y;', 'cpp.no-matching-member'),
    ('struct S{static constexpr int x=3;};int f(){S::x=1;return 0;}', 'cpp.const-assignment'),
    ('struct S{static constexpr int x;};', 'cpp.unsupported.static-data-members'),
    ('struct P{int a;};struct S{static constexpr P p={1};};int f(){S::p.a=2;return 0;}', 'cpp.const-assignment'),
    ('int g();struct P{int a;};struct S{static constexpr P p={g()};};', 'cpp.unsupported.dynamic-initialization'),
    ('struct B{int x;};struct D:B{using B::y;};', 'cpp.no-member'),
    ('struct B{int x;};struct C{int x;};struct D:B{using C::x;};', 'cpp.invalid-using-declaration'),
    ('struct B{int x;};struct D:B{private:using B::x;};int f(D d){return d.x;}', 'cpp.unsupported.base-classes'),
    ('template<class...T>struct L{static constexpr int n=sizeof...(T);};int a[L<>::n];', 'cpp.invalid-array-bound'),
    ('template<class T,class...U>struct L{static constexpr int n=sizeof...(U);};int a[L<>::n];', 'cpp.template-argument-count'),
    ('template<class...U,class T>struct L{};', 'cpp.unsupported.variadic-templates'),
    ('int f(){return sizeof...(T);}', 'cpp.invalid-pack'),
    ('template<class T>int f(){return sizeof...(T);}int g(){return f<int>();}', 'cpp.invalid-pack'),
    ('struct S{int f(int);};int (*p)(int)=&S::f;', 'cpp.invalid-conversion'),
    ('struct S{static int f(int);};int (*p)(long)=&S::f;', 'cpp.invalid-conversion'),
    ('inline int f(){return 1;}inline int f(){return 2;}', 'cpp.redefinition'),
)
GAPS = (
    ('struct S{int x;};bool operator&&(S a,S b){return a.x;}int f(S s){return s&&s;}', 'cpp.unsupported.references'),
    ('struct S{int x;S*operator&(){return this;}};S*f(S&s){return &s;}', 'cpp.unsupported.class-operators'),
    ('struct S{int x;int operator,(S b){return 3;}};int f(S s){return s,s;}', 'cpp.unsupported.syntax'),
    ('struct S{int x;};template<class T>T operator+(T a,int b){a.x+=b;return a;}int f(S s){return (s+3).x;}', 'cpp.unsupported.class-operators'),
    ('template<class T>struct B{B(T v):v(v){}template<class U>U as()const{return (U)v;}T v;};double f(){B<int> b(3);return b.template as<double>();}', 'cpp.unsupported.templates'),
    ('template<class T>struct B{int f();explicit B(T){}};template<class T>int B<T>::f(){return 3;}int g(){B<int> b(1);return b.f();}', 'cpp.unsupported.template-id-declarators'),
    ('template<class T>struct B{static int n;explicit B(T){}};template<class T>int B<T>::n=3;int f(){return B<int>::n;}', 'cpp.unsupported.template-id-declarators'),
    ('const auto x=3;int f(){return x;}', 'cpp.unsupported.placeholder-types'),
    ('int f(){auto x=1,y=2;return x+y;}', 'cpp.unsupported.placeholder-types'),
    ('int f(){int a=1;auto *p=&a;return *p;}', 'cpp.unsupported.placeholder-types'),
    ('int f(){int a=1;auto &r=a;r=2;return a;}', 'cpp.unsupported.placeholder-types'),
    ('int f(){int a=1;auto &&r=a;r=2;return a;}', 'cpp.unsupported.placeholder-types'),
    ('auto f(){return 1;}int g(){return f();}', 'cpp.unsupported.syntax'),
    ('struct S{static constexpr int x=3;};constexpr int S::x;const int*p=&S::x;', 'cpp.unsupported.static-data-members'),
    ('struct B{int x;};struct D:B{using B::x;};int f(D d){return d.x;}', 'cpp.unsupported.class-value-abi'),
    ('struct B{int x;};struct D:B{using B::x;int x;};', 'cpp.unsupported.base-classes'),
    ('struct B{int g(int){return 1;}};struct D:B{using B::g;int g(long){return 2;}};int f(D d){return d.g(1);}', 'cpp.unsupported.base-classes'),
    ('struct B{int x;};class D:B{public:using B::x;};int f(D d){return d.x;}', 'cpp.unsupported.base-classes'),
    ('struct B{B(int){}};struct D:B{using B::B;};D d(1);', 'cpp.unsupported.base-classes'),
    ('template<class...T>int f(T...t){return sizeof...(t);}int g(){return f(1,2);}', 'cpp.unsupported.variadic-templates'),
    ('inline int x=3;int f(){return x;}', 'cpp.unsupported.inline-declarations'),
    ('struct B{int x;};struct D:B{using B::x;int x;};', 'cpp.unsupported.base-classes'),
    ('struct B{int g(int){return 1;}};struct D:B{using B::g;int g(long){return 2;}};int f(D d){return d.g(1);}', 'cpp.unsupported.base-classes'),
    ('struct B{int g(int){return 1;}};struct D:B{int g(long){return 2;}using B::g;};int f(D d){return d.g(1);}', 'cpp.unsupported.base-classes'),
    ('auto x=3;int f(){return x;}', 'cpp.unsupported.syntax'),
    ('static auto x=3;int f(){return x;}', 'cpp.unsupported.syntax'),
    ('const auto x=3;int f(){return x;}', 'cpp.unsupported.placeholder-types'),
    ('constexpr auto x=3;int f(){return x;}', 'cpp.unsupported.syntax'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


def test_repeated_using_does_not_make_a_late_type_visible_earlier():
    source = """
namespace common { using Size = unsigned long; }
namespace owner {
    template<class T> struct View {
        typedef T value_type;
        Size count;
    };
    using common::Size;
    using common::Size;
}
int f() { return sizeof(owner::View<int>); }
"""
    with pytest.raises(CppDiagnostic) as rejected:
        CppParser().parse(source)
    assert rejected.value.code == "cpp.unsupported.dependent-lookup"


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
