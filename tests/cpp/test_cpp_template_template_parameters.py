"""Template template parameters, N4659 [temp.param]/1-2, [temp.arg.template], [temp.deduct.type]/8.

The argument is a class template or an alias template that accepts what the
parameter accepts. A partial specialization and a call deduce it from a
specialization. The expected values, the accepted arguments and the symbol
names come from the reference compiler.
"""
import subprocess

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('private-argument-public-parameter', 42, r'''
template<class T> struct Value { static constexpr int value = 42; };
template<template<class> class Pred, class T>
constexpr int read() { return Pred<T>::value; }
template<class T> class Owner {
    template<class U> using Hidden = Value<U>;
public:
    static constexpr int n = read<Hidden, T>();
};
int cpp_test_entry() { return Owner<int>::n; }
'''),
    ('template-predicates', 42, r'''
template <template <class> class... C> struct H {};
template <class T> struct First { static constexpr int value = sizeof(T); };
template <class T> struct Second { static constexpr int value = 40; };
template <class T> using Alias = Second<T>;
template <class... Args> struct Sum { static constexpr int value = (0 + ... + Args::value); };
template <class T, template <class> class... Predicates>
using Result = Sum<Predicates<T>...>;
template <template <class> class... Args>
struct Holder { using type = Sum<Args<short>...>; };
int cpp_test_entry() {
  H<> h;
  if (Result<int>::value != 0) return 1;
  if (Result<short,First,Alias>::value != 42) return 2;
  return Holder<First,Second>::type::value;
}
'''),
    ('class-templates', 194907391, r'''
''' + RECORDER + r'''
template <class T> struct Box { T v; int size() const { return sizeof(T); } };
template <class T> struct Other { T v; };
template <class T, class U> struct Two { T a; U b; };
template <class T, class A = char> struct WithDefault { T t; A a; };
template <class... T> struct List { static const int count = sizeof...(T); };
template <class T, class U> using First = Two<T, int>;
template <class T> using Same = Two<T, T>;
struct Scope { template <class T> using Plain = T; };

template <template <class> class C, class T> struct Holder {
  C<T> c;
  int size() const { return c.size() * 10 + sizeof(C<char>); }
  int get() const;
  static int counter;
};
template <template <class> class D, class U> int Holder<D, U>::get() const { D<U> copy = c; return copy.v; }
template <template <class> class C, class T> int Holder<C, T>::counter = sizeof(C<T>);
template struct Holder<Box, short>;

template <class T, template <class> class C = Box> struct Defaulted { C<T> c; };
template <template <class> class A, template <class> class B = A> struct Chained { A<int> a; B<char> b; };
template <class T = int, template <class> class C = Box, class U = C<T>> struct Dependent { U u; };
template <template <class> class C> struct Constant { static const int v = 1; };
template <> struct Constant<Box> { static const int v = 2; };

template <class T> struct Rebind { static const int v = 0; };
template <template <class, class...> class C, class T, class... R> struct Rebind<C<T, R...>> {
  static const int v = 1 + sizeof...(R);
  template <class U> using to = C<U, R...>;
};
template <class T> struct Shape { static const int v = 1; };
template <template <class> class C, class T> struct Shape<C<T>> { static const int v = 2; };
template <template <class> class C, class T> struct Shape<C<T> *> { static const int v = 3; };
template <class T> struct Shape<Box<T>> { static const int v = 4; };
template <template <int> class C, int N> struct Shape<C<N>> { static const int v = 10 + N; };
template <int N> struct Number { static const int v = N; };
template <long N> struct Long { static const long v = N; };
template <template <int> class C> struct Three { C<3> c; };

template <template <class...> class A, template <class...> class B> struct SameTemplate { static const bool v = false; };
template <template <class...> class A> struct SameTemplate<A, A> { static const bool v = true; };
template <template <template <class> class> class A, template <class> class B> struct Nested { A<B> a; };
template <template <class> class C> struct Inner { C<int> c; };
template <template <class> class, template <class, int...> class = Box, class = int> struct Unnamed { int v = 6; };
template <class T> struct Base { int v = 7; };
template <template <class> class C> struct Derived : C<int> { int f() { return this->v; } };
template <template <class> class C> struct Name { static const int v = sizeof(C<char>); };
template <class T> struct Self {
  T a[2];
  int own() { return Name<Self>::v; }
  using other = Self<char>;
};

int cpp_test_entry() {
  Holder<Box, int> h{{3}};
  printf("%d %d %d %d\n", h.size(), h.get(), Holder<Box, int>::counter, Holder<Other, double>::counter);
  Defaulted<int> d{{4}};
  Defaulted<int, Other> o{{5}};
  Chained<Box> c{{6}, {7}};
  Chained<Box, Other> e{{8}, {9}};
  Dependent<> p{{10}};
  printf("%d %d %d %d %d %d %d\n", d.c.v, o.c.v, c.a.v, c.b.v, e.a.v, e.b.v, p.u.v);
  printf("%d %d\n", Constant<Other>::v, Constant<Box>::v);
  Rebind<WithDefault<int, short>>::to<double> r{1.5, 2};
  printf("%d %d %d %d\n", Rebind<int>::v, Rebind<Box<int>>::v, Rebind<Two<int, int>>::v, Rebind<List<int, int, int>>::v);
  printf("%d %d %d\n", int(r.t * 2), r.a, int(sizeof(r)));
  printf("%d %d %d %d %d\n", Shape<int>::v, Shape<Other<int>>::v, Shape<Other<int> *>::v, Shape<Box<int>>::v,
              Shape<Number<4>>::v);
  printf("%d %d\n", Shape<WithDefault<int>>::v, Shape<WithDefault<int, long>>::v);
  Three<Number> n;
  Three<Long> l;
  printf("%d %d\n", n.c.v, int(l.c.v));
  printf("%d %d %d\n", SameTemplate<Box, Box>::v, SameTemplate<Box, Other>::v, SameTemplate<First, Two>::v);
  Nested<Inner, Box> i{{{11}}};
  Inner<WithDefault> w{{12, 13}};
  Inner<Same> s{{14, 15}};
  Inner<Scope::Plain> q{16};
  printf("%d %d %d %d %d\n", i.a.c.v, w.c.t + w.c.a, s.c.a + s.c.b, q.c, Unnamed<Box>().v);
  Self<int> self;
  Self<int>::other other;
  printf("%d %d %d\n", Derived<Base>().f(), self.own(), other.own());
  return recorded();
}
'''),
    ('function-templates', 883103033, r'''
''' + RECORDER + r'''
namespace shapes {
template <class T> struct Box { T v; };
template <class T> int seen(const T &) { return 21; }
template <class T, class U> struct Two { T a; U b; };
template <class T, class A = Box<T>> struct WithDefault { T t; };
}
using shapes::Box;
using shapes::Two;
template <class T> struct Other { T v; };
template <class... T> struct List {};
template <int N> struct Number { static const int v = N; };
template <class T> using Same = Two<T, T>;
struct Derived : Box<int> {};

template <template <class> class C, class T> int get(const C<T> &c) { return c.v * 10 + sizeof(T); }
template <template <class, class> class C, class T, class U> int get(const C<T, U> &c) { return c.a * c.b; }
template <template <class> class C, class T> C<T> make(T t) { return C<T>{t}; }
template <template <class> class C> int with_int() { C<int> c{4}; return c.v; }
template <template <class...> class C, class... A> int count(const C<A...> &) { return sizeof...(A); }
template <template <class, class...> class C, class A, class... B> int rest(const C<A, B...> &) { return sizeof...(B); }
template <template <int> class C, int N> int number(C<N>) { return C<N + 1>::v; }
template <template <class> class C, class T, class U> int both(C<T> a, C<U> b) { return a.v + b.v; }

template <class T> int pick(T) { return 1; }
template <template <class> class C, class T> int pick(C<T>) { return 2; }
template <class T> int pick(Box<T>) { return 3; }
template <template <class> class C, class T> int point(C<T> *) { return 1; }
template <template <class> class C> int point(C<int> *) { return 2; }
template <template <class> class C> int kind() { return 1; }
template <template <class, class> class C> int kind() { return 2; }
template <class C> int kind() { return 3; }

template <class T> struct Yes { using type = int; };
template <class T> struct No {};
template <template <class> class C> typename C<int>::type has_type(int) { return 1; }
template <template <class> class C> int has_type(long) { return 2; }

template <class T> struct Add { static T run(T a, T b) { return a + b; } };
template <class T> struct Multiply { static T run(T a, T b) { return a * b; } };
template <template <class> class Op, class T, int N> T fold(const T (&a)[N], T value) {
  for (int i = 0; i < N; i++) value = Op<T>::run(value, a[i]);
  return value;
}

struct Members {
  template <template <class> class C> int first(C<int> c) { return c.v; }
  template <template <class> class C, class T> static int second(T t) { C<T> c{t}; return c.v; }
};
template <class T> struct Outer {
  template <template <class> class C> int f(const C<T> &c) { return c.v; }
  template <template <class> class C> using Applied = C<T>;
};
template <template <class> class C> struct Holder {};
template <template <class> class C> int later(const C<int> &);
int early() { return later(Box<int>{17}); }
template <template <class T> class E> int later(const E<int> &e) { E<int> copy = e; return copy.v; }
template <template <class> class C> int captured(int n) {
  auto g = [n](int k) { C<int> c{k + n}; return c.v; };
  return g(3);
}
template <template <class> class C> constexpr int size_of = sizeof(C<int>);
template <template <class> class C, class T> using Apply = C<T>;
template <template <class> class C, class T> Apply<C, T> applied(T t) { return {t}; }

int cpp_test_entry() {
  Derived derived;
  derived.v = 2;
  printf("%d %d %d\n", get(Box<int>{3}), get(Two<int, char>{4, 5}), get(derived));
  printf("%d %d %d %d\n", make<Box>(5).v, make<Other>('a').v, with_int<Box>(), with_int<Other>());
  printf("%d %d %d %d\n", count(List<int, char, long>()), count(Two<int, int>()), count(List<>()),
              count(shapes::WithDefault<int>()));
  printf("%d %d %d\n", rest(Two<int, int>()), rest(Box<int>()), number(Number<4>()));
  printf("%d %d\n", both(Box<int>{1}, Box<char>{2}), both(Other<long>{3}, Other<char>{4}));
  printf("%d %d %d\n", pick(1), pick(Other<int>{}), pick(Box<int>{}));
  Box<int> a{1};
  Box<char> b{2};
  printf("%d %d %d %d %d\n", point(&a), point(&b), kind<Box>(), kind<Two>(), kind<Box<int>>());
  printf("%d %d %d\n", has_type<Yes>(0), has_type<No>(0), seen(Holder<shapes::Box>()));
  int values[] = {1, 2, 3, 4};
  printf("%d %d\n", fold<Add>(values, 0), fold<Multiply>(values, 1));
  Members m;
  Outer<int> o;
  Outer<int>::Applied<Box> c{9};
  printf("%d %d %d %d\n", m.first(Box<int>{6}), Members::second<Other>(7), o.f(c), o.template f<Box>(c));
  printf("%d %d %d %d %d\n", early(), captured<Box>(4), size_of<Box>, size_of<Same>, applied<Box>(8).v);
  return recorded();
}
'''),
    ('type-traits', 1188697019, r'''
#include <memory>
#include <type_traits>
#include <utility>
#include <vector>
''' + RECORDER + r'''
template <template <class...> class Template, class T> struct is_instantiation_of : std::false_type {};
template <template <class...> class Template, class... Args>
struct is_instantiation_of<Template, Template<Args...>> : std::true_type {};
template <template <class...> class Template, class T>
using is_instantiation_of_t = typename is_instantiation_of<Template, T>::type;

template <template <class> class C, class Enable = void> struct is_type_condition : std::false_type {};
template <template <class> class C>
struct is_type_condition<C, std::enable_if_t<std::is_same_v<bool, std::remove_cv_t<decltype(C<int>::value)>>>>
    : std::true_type {};
template <class T> struct NoValue { using type = T; };

struct nonesuch {};
template <class Default, class Void, template <class...> class Op, class... Args> struct detector {
  using value_t = std::false_type;
  using type = Default;
};
template <class Default, template <class...> class Op, class... Args>
struct detector<Default, std::void_t<Op<Args...>>, Op, Args...> {
  using value_t = std::true_type;
  using type = Op<Args...>;
};
template <template <class...> class Op, class... Args>
using is_detected = typename detector<nonesuch, void, Op, Args...>::value_t;
template <template <class...> class Op, class... Args>
using detected_t = typename detector<nonesuch, void, Op, Args...>::type;
template <class T> using size_of_t = decltype(std::declval<T>().size());
template <class T> using value_type_of = typename T::value_type;
struct Sized { long size(); };

template <class... T> struct List {};
template <template <class> class F, class L> struct Map;
template <template <class> class F, class... T> struct Map<F, List<T...>> { using type = List<F<T>...>; };
template <class L, template <class...> class To> struct Convert;
template <template <class...> class From, class... T, template <class...> class To> struct Convert<From<T...>, To> {
  using type = To<T...>;
};
template <template <class> class P, class... T> constexpr bool every = (P<T>::value && ...);

template <template <class> class P, class T, std::enable_if_t<P<T>::value, int> = 0> int chosen(T) { return 1; }
template <template <class> class P, class T, std::enable_if_t<!P<T>::value, int> = 0> int chosen(T) { return 2; }
template <class... T> using drop = void;
template <template <class> class Op, class T> drop<Op<T>> valid(T *p) { *p = 1; }
template <template <class> class Op> void valid(int *p) { *p = 2; }

template <template <class, class> class V, class T> int total(const V<T, std::allocator<T>> &v) {
  int sum = 0;
  for (const T &x : v) sum += x;
  return sum;
}
template <template <class...> class V> int filled() {
  V<int> v;
  v.push_back(3);
  v.push_back(4);
  return total(v);
}

int cpp_test_entry() {
  printf("%d %d %d\n", is_instantiation_of<std::vector, std::vector<int>>::value,
              is_instantiation_of<std::vector, std::pair<int, int>>::value,
              int(is_instantiation_of_t<std::pair, std::pair<int, char>>::value));
  printf("%d %d\n", is_type_condition<std::is_reference>::value, is_type_condition<NoValue>::value);
  printf("%d %d %d\n", is_detected<size_of_t, Sized>::value, is_detected<size_of_t, nonesuch>::value,
              is_detected<value_type_of, int>::value);
  printf("%d %d\n", std::is_same<detected_t<size_of_t, Sized>, long>::value,
              std::is_same<detected_t<value_type_of, Sized>, nonesuch>::value);
  printf("%d %d\n", std::is_same<Map<std::add_pointer_t, List<int, char>>::type, List<int *, char *>>::value,
              std::is_same<Convert<std::pair<int, char>, List>::type, List<int, char>>::value);
  printf("%d %d\n", every<std::is_integral, int, char>, every<std::is_integral, int, float>);
  int a = 0;
  valid<value_type_of>(&a);
  printf("%d %d %d\n", chosen<std::is_integral>(3), chosen<std::is_integral>(3.0), a);
  printf("%d\n", filled<std::vector>());
  return recorded();
}
'''),
    ('packs-that-take-parameters', 1449384259, r'''
''' + RECORDER + r'''
template <class... T> struct List {};
template <class T> struct Box {};
struct From { From(List<int, int>) {} };

// A pack of the argument takes several parameters: the last choice.
template <template <class, class...> class C, class T, class... R> int one(C<T, R...>) { return 1 + sizeof...(R); }
template <class T> int any(T) { return 0; }
template <template <class, class...> class C, class T, class... R> int any(C<T, R...>) { return 1; }
template <template <class, class...> class C, class T, class... R> int converted(C<T, R...>) { return 1; }
int converted(From) { return 2; }
template <template <class, class...> class C, class T, class... R> int bound(C<T, R...> &&) { return 1; }
template <class T> int bound(const T &) { return 2; }
template <template <class, class> class C, class T, class R> int less(C<T, R>) { return 1; }
template <template <class...> class C, class... R> int less(C<R...>) { return 2; }

template <template <class> class C, class T> struct X { static const int v = 0; };
template <template <class> class C, template <class> class D, class T> struct X<C, D<T>> { static const int v = 1; };
template <template <class> class C> struct X<C, int> { static const int v = 2; };
template <template <class> class C, class T> struct X<C, T *> { static const int v = 3; };
template <template <class> class C> struct Y { static const int v = 0; };
template <> struct Y<List> { static const int v = 1; };
template <template <class...> class C, class T> struct Z { static const int v = 0; };
template <template <class> class C, class T> struct Z<C, C<T>> { static const int v = 1; };
template <class T> struct W { static const int v = 0; };
template <template <class> class C, class T> struct W<C<T>> { static const int v = 1; };
template <template <class...> class C, class T> struct W<C<T> *> { static const int v = 2; };

template <template <class> class C, class T> bool operator==(C<T>, C<T>) { return true; }

int cpp_test_entry() {
  List<int, int> l;
  printf("%d %d %d %d %d %d %d\n", one(l), any(l), any(Box<int>()), converted(l), bound(List<int, int>()), bound(l), less(l));
  printf("%d %d %d %d %d\n", X<List, List<int>>::v, X<Box, List<int>>::v, X<List, Box<int>>::v, X<List, int>::v,
         X<List, int *>::v);
  printf("%d %d %d %d %d\n", Y<List>::v, Z<List, List<int>>::v, Z<Box, Box<int>>::v, W<List<int>>::v, W<List<int> *>::v);
  printf("%d %d\n", Box<int>() == Box<int>(), List<char>() != List<char>());
  return recorded();
}
'''),
    ('renamed-parameters', 529163327, r'''
''' + RECORDER + r'''
template <class A, class B> int sizes(A, B);
template <class B, class A> int sizes(B b, A a) {
  auto g = [](B x, A y) { return int(sizeof(B) * 10 + sizeof(A)) + int(x) + int(y); };
  return g(b, a);
}
template <int A> int value();
template <int B> int value() { auto g = [] { return B; }; return g(); }
template <class... A> int total(A...);
template <class... B> int total(B... b) { return sizeof...(B) * 10 + (0 + ... + int(b)); }
template <class A> int braces(A);
template <class Z> int braces(Z v) { Z z = v, w{Z(3)}; Z y{w}; return sizeof(z) * 10 + y; }
struct Members { template <class A> static int made(A); };
template <class Z> int Members::made(Z v) { return sizeof(Z) * 10 + v; }
int cpp_test_entry() {
  printf("%d %d %d %d %d\n", sizes(char(1), 2), value<4>(), total(1, 2, char(3)), braces(short(1)), Members::made(short(5)));
  return recorded();
}
'''),
)


def test_original_template_name_stays_private():
    source = """
    template<class T> struct Value {};
    template<template<class> class Pred> struct View {};
    class Owner {
        template<class T> using Hidden = Value<T>;
    public:
        using Allowed = View<Hidden>;
    };
    View<Owner::Hidden> denied;
    """
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == 'cpp.member-access'


INVALID = (
    'template <template<class> class... C> struct S {}; S<int> s;',
    'template <int> struct A {}; template <template<class> class... C> struct S {}; S<A> s;',
    'template <template <class> class C> struct H {}; template <int N> struct I {}; H<I> h;',
    'template <template <class> class C> struct H {}; template <class A, class B> struct I {}; H<I> h;',
    'template <template <class> class C> struct H {}; template <class A> struct I {}; H<I<int>> h;',
    'template <template <class> class C> struct H {}; struct I {}; H<I> h;',
    'template <template <class> class C> struct H {}; H<3> h;',
    'template <template <class> class C> struct H {}; template <class T> int g(); H<g> h;',
    'template <template <class> class C> struct H {}; template <class T> struct S { using type = H<T>; }; S<int>::type x;',
    'template <template <class> class C> struct H {}; template <template <class> class A> struct I {}; H<I> h;',
    'template <class C> struct H {}; template <class A> struct I {}; H<I> h;',
    'template <int N> struct H {}; template <class A> struct I {}; H<I> h;',
    'template <template <class...> class C> struct H {}; template <int N> struct I {}; H<I> h;',
    'template <template <class...> class C> struct H {}; template <class A, int B> struct I {}; H<I> h;',
    'template <template <class...> class C> struct H {}; template <int N = 3> struct I {}; H<I> h;',
    'template <template <class, class, class...> class C> struct H {}; template <class A> struct I {}; H<I> h;',
    'template <template <int, int> class C> struct H {}; template <class... A> struct I {}; H<I> h;',
    'template <template <class, class> class C> struct H {}; template <class A> using I = A; H<I> h;',
    'template <template <long> class C> struct H {}; template <int N> struct I {}; H<I> h;',
    'template <template <int> class C> struct H {}; template <bool N> struct I {}; H<I> h;',
    'enum E { a }; template <template <int> class C> struct H {}; template <E N> struct I {}; H<I> h;',
    'enum E { a = 4294967295u }; template <template <E> class C> struct H {}; template <int N> struct I {}; H<I> h;',
    'template <template <template <class> class> class C> struct H {}; template <class A> struct I {}; H<I> h;',
    'template <template <class> class C> int f(); template <class T> struct A {}; int x = f<A<int>>();',
    'template <template <class> class C, class C> struct H {};',
    'template <class T, template <class T> class C> struct H {};',
    'template <template <class> class C, class T> struct C {};',
    'template <template <class..., class> class C> struct H {};',
    'template <template <class> C> struct H {};',
    'template <template <class> class C = int> struct H {};',
    'template <class T> struct A {}; template <template <class> class C = A, class T> struct H {};',
    'template <template <class> class C> struct H; template <template <class, class> class C> struct H {};',
    'template <template <class, class> class C> struct H { C<int> c; }; template <class A, class B = int> struct I {}; H<I> h;',
    'template <template <class> class C> struct H { C<int, int> c; }; template <class A, class B = int> struct I {}; H<I> h;',
    'template <class T> struct B { int v; }; template <template <class> class C> struct D : C<int> { int f() { return v; } }; int g() { return D<B>().f(); }',
    'template <class T, class A = char> struct S {}; template <template <class> class C, class T> int f(C<T>); int x = f(S<int, long>());',
    'template <long N> struct S {}; template <template <int> class C, int N> int f(C<N>); int x = f(S<3>());',
    'template <int N> struct S {}; template <template <class> class C, class N> int f(C<N>); int x = f(S<3>());',
    'template <class T> struct A {}; template <class T> struct B {}; template <template <class> class C, class T> int f(C<T>, C<T>); int x = f(A<int>(), B<int>());',
    'template <class T> struct A {}; template <class T> struct B {}; template <template <class> class C, class T> int f(C<T>); int x = f<B>(A<int>());',
)
GAPS = (
    ('template <template <class = int> class C> struct H { C<> c; };', 'cpp.unsupported.template-template-parameters'),
    ('template <class T, template <T> class C> struct H {};', 'cpp.unsupported.template-template-parameters'),
    ('template <class T> struct A {}; template <class T> using L = A<T>; template <template <class> class C, class T> int f(C<T>); int x = f<L>(A<int>());', 'cpp.unsupported.template-template-parameters'),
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


HEAD = r'''namespace std { inline namespace __1 { } } namespace h { template<class T> struct Box { T v; }; template<class T, class U> struct Two { T a; U b; };
template<class... T> struct List { }; template<int N> struct Num { }; template<long N> struct Long { }; template<class T, class A = Box<T>> struct Def { T v; };
template<class T> using Al = Two<T, T>; namespace in { template<class T> struct Deep { T v; }; } struct Q { template<class T> using Mem = T; };
template<template<class> class C> struct Hold { int f() const { return 1; } }; template<template<class> class C, class T> struct Pair { C<T> c; int f() const { return 1; } };
template<template<class...> class C, class... T> struct Many { int f() const { return 1; } };
'''
FORMS = (
    ('template<template<class> class C> int a1() { return 1; }', 'a1<Box>()',
     '_ZN1h2a1INS_3BoxEEEiv'),
    ('template<template<class> class C> int a2() { return 1; }', 'a2<in::Deep>()',
     '_ZN1h2a2INS_2in4DeepEEEiv'),
    ('template<template<class> class C> int a3() { return 1; }', 'a3<Al>()',
     '_ZN1h2a3INS_2AlEEEiv'),
    ('template<template<class> class C> int a4() { return 1; }', 'a4<Q::Mem>()',
     '_ZN1h2a4INS_1Q3MemEEEiv'),
    ('template<template<class> class C> int a5() { return 1; }', 'a5<Def>()',
     '_ZN1h2a5INS_3DefEEEiv'),
    ('template<template<class> class C> int a6() { return 1; }', 'a6<List>()',
     '_ZN1h2a6INS_4ListEEEiv'),
    ('template<template<class...> class C> int a7() { return 1; }', 'a7<Two>()',
     '_ZN1h2a7INS_3TwoEEEiv'),
    ('template<template<class...> class C> int a8() { return 1; }', 'a8<Box>()',
     '_ZN1h2a8INS_3BoxEEEiv'),
    ('template<template<class...> class C> int a9() { return 1; }', 'a9<List>()',
     '_ZN1h2a9INS_4ListEEEiv'),
    ('template<template<int> class C> int a10() { return 1; }', 'a10<Num>()',
     '_ZN1h3a10INS_3NumEEEiv'),
    ('template<template<int> class C> int a11() { return 1; }', 'a11<Long>()',
     '_ZN1h3a11INS_4LongEEEiv'),
    ('template<template<class> class C, class T> int b1(const C<T> &) { return 1; }', 'b1(Box<int>())',
     '_ZN1h2b1INS_3BoxEiEEiRKT_IT0_E'),
    ('template<template<class> class C, class T> int b2(C<T>, C<T> *) { return 1; }', 'b2(Box<int>(), (Box<int> *)nullptr)',
     '_ZN1h2b2INS_3BoxEiEEiT_IT0_EPS4_'),
    ('template<template<class> class C, class T, class U> int b3(C<T>, C<U>) { return 1; }', 'b3(Box<int>(), Box<char>())',
     '_ZN1h2b3INS_3BoxEicEEiT_IT0_ES2_IT1_E'),
    ('template<template<class> class C, class T> C<T> b4(T t) { return C<T>{t}; }', 'b4<Box>(1).v',
     '_ZN1h2b4INS_3BoxEiEET_IT0_ES3_'),
    ('template<template<class...> class C, class... A> int b5(const C<A...> &) { return 1; }', 'b5(Two<int, char>())',
     '_ZN1h2b5INS_3TwoEJicEEEiRKT_IJDpT0_EE'),
    ('template<template<class...> class C, class... A> int b6(const C<A...> &) { return 1; }', 'b6(List<int, char>())',
     '_ZN1h2b6INS_4ListEJicEEEiRKT_IJDpT0_EE'),
    ('template<template<class, class...> class C, class A, class... B> int b7(const C<A, B...> &) { return 1; }', 'b7(Two<int, char>())',
     '_ZN1h2b7INS_3TwoEiJcEEEiRKT_IT0_JDpT1_EE'),
    ('template<template<class> class C> int b8(C<int>, Hold<C>) { return 1; }', 'b8(Box<int>(), Hold<Box>())',
     '_ZN1h2b8INS_3BoxEEEiT_IiENS_4HoldIS2_EE'),
    ('template<template<class> class C, class T> int b9(const Pair<C, T> &) { return 1; }', 'b9(Pair<Box, int>())',
     '_ZN1h2b9INS_3BoxEiEEiRKNS_4PairIT_T0_EE'),
    ('template<class T> int c1(const Pair<Box, T> &) { return 1; }', 'c1(Pair<Box, int>())',
     '_ZN1h2c1IiEEiRKNS_4PairINS_3BoxET_EE'),
    ('template<class T> int c2(const Pair<in::Deep, T> &, const in::Deep<T> &) { return 1; }', 'c2(Pair<in::Deep, int>(), in::Deep<int>())',
     '_ZN1h2c2IiEEiRKNS_4PairINS_2in4DeepET_EERKNS3_IS4_EE'),
    ('template<class T> int c3(T) { return 1; }', 'c3(Hold<Al>())',
     '_ZN1h2c3INS_4HoldINS_2AlEEEEEiT_'),
    ('template<class T> int c4(T, Box<int>) { return 1; }', 'c4(Hold<Box>(), Box<int>())',
     '_ZN1h2c4INS_4HoldINS_3BoxEEEEEiT_NS2_IiEE'),
    ('template<class T> int c5(T) { return 1; }', 'c5(Many<List, int, char>())',
     '_ZN1h2c5INS_4ManyINS_4ListEJicEEEEEiT_'),
    ('template<class T> int c6(T, T) { return 1; }', 'c6(Hold<Q::Mem>(), Hold<Q::Mem>())',
     '_ZN1h2c6INS_4HoldINS_1Q3MemEEEEEiT_S5_'),
    ('template<template<int> class C, int N> int d1(C<N>) { return 1; }', 'd1(Num<3>())',
     '_ZN1h2d1INS_3NumELi3EEEiT_IXT0_EE'),
    ('template<template<template<class> class> class A, template<class> class B> int d2(A<B>) { return 1; }', 'd2(Hold<Box>())',
     '_ZN1h2d2INS_4HoldENS_3BoxEEEiT_IT0_E'),
    ('template<template<class> class C, class T = C<int>> int d5(T) { return 1; }', 'd5<Box>(Box<int>())',
     '_ZN1h2d5INS_3BoxENS1_IiEEEEiT0_'),
    ('struct K { template<template<class> class C, class T> int m(C<T>) const { return 1; } };', 'K().m(Box<int>())',
     '_ZNK1h1K1mINS_3BoxEiEEiT_IT0_E'),
    ('struct K2 { template<template<class> class C> static int m() { return 1; } };', 'K2::m<in::Deep>()',
     '_ZN1h2K21mINS_2in4DeepEEEiv'),
    ('template<template<class> class C, class T> inline int e1(T t) { static int n = 0; return ++n; }', 'e1<Box>(1)',
     '_ZN1h2e1INS_3BoxEiEEiT0_'),
    ('int e2(Hold<Box> h, Hold<Box> g) { return 1; }', 'e2(Hold<Box>(), Hold<Box>())',
     '_ZN1h2e2ENS_4HoldINS_3BoxEEES2_'),
    ('int e3(Hold<in::Deep> h, in::Deep<int> g, Box<int>) { return 1; }', 'e3(Hold<in::Deep>(), in::Deep<int>(), Box<int>())',
     '_ZN1h2e3ENS_4HoldINS_2in4DeepEEENS2_IiEENS_3BoxIiEE'),
)


def named(declaration, call):
    return HEAD + declaration + '\n}\nint main() { using namespace h; return (int)' + call + '; }\n'


@pytest.mark.parametrize('source,code', zip(INVALID, (
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-argument-kind',
    'cpp.template-parameter-shadowing',
    'cpp.template-parameter-shadowing',
    'cpp.template-parameter-shadowing',
    'cpp.invalid-pack',
    'cpp.unsupported.syntax',
    'cpp.invalid-template-default',
    'cpp.invalid-template-default-order',
    'cpp.redeclaration',
    'cpp.template-argument-count',
    'cpp.template-argument-count',
    'cpp.undeclared',
    'cpp.no-viable-overload',
    'cpp.no-viable-overload',
    'cpp.no-viable-overload',
    'cpp.no-viable-overload',
    'cpp.no-viable-overload',
)))
def test_invalid_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code


@pytest.mark.parametrize('declaration,call,name', FORMS, ids=[row[2] for row in FORMS])
def test_names_are_those_of_the_abi(declaration, call, name):
    parser = CppParser('arm64-apple-darwin')
    parser.parse(units(named(declaration, call), standard='c++17')[0][1])
    instances = {getattr(entry.value, 'c_name', None) for entry in parser.instance_registry.entries.values()}
    assert name in instances | parser.function_projection_names


@pytest.mark.parametrize('declaration,call,name', FORMS, ids=[row[2] for row in FORMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_uses_the_same_name(declaration, call, name, tmp_path):
    (tmp_path / 'unit.cpp').write_text(named(declaration, call))
    command = [REFERENCE, '-std=c++17', '-w', '-c', str(tmp_path / 'unit.cpp'), '-o', str(tmp_path / 'unit.o')]
    # Newer releases of LLVM's clang also name the parameters of a template
    # that does not match exactly. Apple's clang and GCC use the names of
    # FORMS, as does this option, which GCC refuses.
    older = subprocess.run([*command, '-fclang-abi-compat=17'], capture_output=True, timeout=120)
    if older.returncode:
        subprocess.run(command, check=True, capture_output=True, timeout=120)
    symbols = subprocess.run(['nm', str(tmp_path / 'unit.o')], check=True, capture_output=True, text=True, timeout=30).stdout
    assert {name, '_' + name} & {line.split()[-1] for line in symbols.splitlines()}
