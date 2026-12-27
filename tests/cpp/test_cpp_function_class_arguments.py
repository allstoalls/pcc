"""Functions and null pointers as arguments of class templates, N4659 [temp.arg.nontype]/2, [temp.type]/1.

Two specializations are the same class if they name the same function. function_template_arguments.py has function templates.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('first-look', 767107400, r'''
''' + RECORDER + r'''
template <int (*op)(int, int), int unit> struct Fold {
  static int over(const int *first, int count) {
    int value = unit;
    for (int i = 0; i < count; i++) value = op(value, first[i]);
    return value;
  }
};
int add(int a, int b) { return a + b; }
int multiply(int a, int b) { return a * b; }
template <void (*drop)(int *) = nullptr> struct Owner {
  int *held;
  ~Owner() { if (drop != nullptr) drop(held); }
};
static void clear(int *p) { *p = 0; }
int cpp_test_entry() {
  int numbers[] = {2, 3, 4};
  printf("%d %d\n", Fold<add, 0>::over(numbers, 3), Fold<&multiply, 1>::over(numbers, 3));
  { Owner<clear> a{&numbers[0]}; Owner<> b{&numbers[1]}; }
  printf("%d %d\n", numbers[0], numbers[1]);
  return recorded();
}
'''),
    ('partial-and-null', 24287, r'''
template <class A, class B> constexpr bool same = false; template <class A> constexpr bool same<A, A> = true;
template <class F, F *f> struct Fn { static constexpr F *get() { return f; } };
template <int (*f)(int)> struct Direct { static int run(int x) { return f(x); } };
template <int f(int)> struct Adjusted { int run(int x) const { return f(x) + 1; } };
template <int (*f)(int) = nullptr> struct Maybe { static int run(int x) { return f ? f(x) : -x; } };
template <> struct Direct<nullptr> { static int run(int x) { return x; } };
template <class T> struct Which { static constexpr int v = 0; };
template <int (*f)(int)> struct Which<Direct<f>> { static constexpr int v = 1; static int again(int x) {
  return f(f(x)); } };
template <class R, class A, R (*f)(A)> struct Three { static R run(A a) { return f(a); } };
int inc(int x) { return x + 1; } int dbl(int x) { return x * 2; } static int local(int x) { return x - 1; }
int over(int x) { return x + 5; } int over(char) { return 0; }
template <int (*f)(int)> int through(Direct<f>, int x) { return f(x) * 3; }
struct S { static int put(int x) { return x + 100; } };
int cpp_test_entry() {
    int a = Direct<inc>::run(1) + Direct<&dbl>::run(3) * 10 + Direct<local>::run(5) * 100;
    int b = Adjusted<inc>().run(3) + Maybe<>::run(4) + Maybe<dbl>::run(4) + Direct<nullptr>::run(7) + Direct<over>::run(1);
    int c = Which<int>::v + Which<Direct<inc>>::v * 2 + Which<Direct<dbl>>::again(3) + Three<int, int, inc>::run(8);
    int d = through(Direct<dbl>(), 4) + Direct<S::put>::run(1) + Fn<int(int), inc>::get()(1) + Direct<inc>::run(0);
    static_assert(!same<Direct<inc>, Direct<dbl>> && same<Direct<inc>, Direct<&inc>>);
    return a + b * 1000 + c * 7 + d * 13;
}
'''),
    ('members-and-bases', 77177, r'''
#include <type_traits>
template <class F, F *f> struct Fn { using type = F; static constexpr F *value = f; };
template <class Fun> struct Base { template <class... A> auto operator()(A... a) const { return Fun::value(a...); }
  };
template <class T, T (*make)()> struct Pool { T held = make(); T fresh() { return make(); } struct In {
  T v = make(); }; };
int seven() { return 7; } double half() { return 0.5; } long sum(long a, long b) { return a + b; }
struct Op : Base<Fn<long(long, long), sum>> {};
template <class T, T (*make)()> T outside(Pool<T, make> &p) { return p.fresh() + p.held; }
int cpp_test_entry() {
    Pool<int, seven> p; Pool<double, half> q; Pool<int, seven>::In in;
    static_assert(std::is_same<Fn<long(long, long), sum>::type, long(long, long)>::value);
    return p.held + p.fresh() * 10 + (int)(outside(q) * 100) + in.v * 1000 + (int)Op()(3, 4) * 10000;
}
'''),
    ('explicit-converts', 711, r'''
struct B { int b = 1; virtual ~B() {} }; struct D : B { int d = 2; };
struct N { static constexpr B *singleton() { return nullptr; } }; struct M { static constexpr D *singleton() {
  return nullptr; } };
template <class T, class To, class From> T *assign(T *p) { if (From::singleton() == p) { return To::singleton(); }
  else { return p; } }
template <class T, class To> struct Ptr { T *t; explicit Ptr(T *p) : t(p) {}
  template <class U, class F> Ptr(Ptr<U, F> &&o) : t(assign<T, To, F>(o.t)) { o.t = F::singleton(); } };
namespace { struct E : B { E(int x) { b = x; } }; struct Q { static constexpr E *singleton() { return nullptr; } };
  }
int cpp_test_entry() { D d; Ptr<D, M> p(&d); Ptr<B, N> q(static_cast<Ptr<D, M> &&>(p)); E e(7); Ptr<E, Q> r(&e);
  Ptr<B, N> s(static_cast<Ptr<E, Q> &&>(r)); return (p.t == nullptr) + q.t->b * 10 + s.t->b * 100; }
'''),
    ('explicit-converts-in-anonymous-template', 77, r'''
struct B { int b = 1; virtual ~B() {} };
template <class T> struct Null { static constexpr T *singleton() noexcept { return nullptr; } };
template <class T, class To, class From> T *assign(T *p) { if (From::singleton() == p) { return To::singleton(); }
  else { return p; } }
template <class T, class To = Null<T>> struct Ptr { T *t; Ptr() : t(To::singleton()) {} explicit Ptr(T *p) : t(p) {}
  template <class U, class F> Ptr(Ptr<U, F> &&o) noexcept : t(assign<T, To, F>(o.t)) { o.t = F::singleton(); }
  template <class U, class F> Ptr(const Ptr<U, F> &o) noexcept : t(assign<T, To, F>(o.t)) {} };
namespace { template <class T> struct E : public B { T v; E(T x) : v(x) { b = x; } }; }
int take(Ptr<B> p) { return p.t->b; }
int cpp_test_entry() { E<long long> e(7); Ptr<E<long long>> r(&e); int a = take(r);
  return a + take(Ptr<E<long long>>(&e)) * 10; }
'''),
    ('function-pointer-argument', 420709, r'''
template <class F, F *f> struct Fn final { using Type = F; static constexpr F *get() { return f; } };
template <class T> struct is_fn { static constexpr bool value = false; };
  template <class F, F *f> struct is_fn<Fn<F, f>> { static constexpr bool value = true; };
int add(int a, int b) { return a + b; } static int sub(int a, int b) { return a - b; } namespace n {
  long twice(long v) { return 2 * v; } }
template <class Func> struct Run { int operator()(int a, int b) { return Func::get()(a, b); } };
template <class Func> int call(Func, int a, int b) { return Func::get()(a, b); }
template <class Func> int one(Func, long v) { return (int)Func::get()(v); }
int cpp_test_entry() { using Add = Fn<int(int, int), add>; static_assert(is_fn<Add>::value && !is_fn<int>::value);
  return Run<Add>()(4, 5) + call(Fn<int(int, int), &sub>(), 9, 2) * 100 + one(Fn<long(long), n::twice>(), 21) * 10000; }
'''),
    ('decayed-function-type-argument', 3, r'''
template <class T> struct drop { typedef T type; }; template <class T> struct drop<T *> { typedef T type; };
template <class F, F *f> struct Fn { static constexpr F *get() { return f; } };
int add(int a, int b) { return a + b; }
template <class Func> int call(Func, int a, int b) { return Func::get()(a, b); }
int cpp_test_entry() { return call(Fn<typename drop<decltype(&add)>::type, &add>(), 1, 2); }
'''),
    ('null-in-templates', 2154, r'''
#include <cstdlib>
template <class T> bool none(const T &p) { return p == nullptr; }
template <class T> T *clear(T *p) { T *q = nullptr; return p != nullptr ? q : p; }
struct M { bool null; template <class T> bool matches(const T &v) const { return (v == nullptr) == null; } };
template <class T> int pick(T, int) { return 1; } int pick(decltype(nullptr), long) { return 2; }
template <class T> int calls(T v) { return pick(nullptr, 1L) * 10 + pick(v, 1); }
int cpp_test_entry() { int x = 3; int *p = &x, *q = nullptr; M yes{true}, no{false};
  return none(p) + none(q) * 2 + (clear(p) == nullptr) * 4 + yes.matches(p) * 8 + yes.matches(q) * 16 + no.matches(p) * 32 + calls(4) * 100; }
'''),
    ('pointers-to-function-pointers', 176531, r'''
#include <array>
#include <vector>
#include <map>
typedef int (*Op)(int);
int inc(int a) { return a + 1; } int dbl(int a) { return a * 2; } int neg(int a) { return -a; }
struct Cursor { Op *at; Cursor(Op *p) : at(p) {} Cursor(Op (&all)[2], int k) : at(all + k) {} Op operator*() const {
  return *at; } Cursor &operator++() { ++at; return *this; } };
struct Table { const Op *const *rows; explicit Table(const Op *const *r) : rows(r) {}
  int run(int i, int k, int x) const { return rows[i][k](x); } };
template <class F> int through(const std::vector<F> &all, int x) {
  for (auto i = all.rbegin(); i != all.rend(); ++i) x = (*i)(x); return x; }
static std::array<Op, 4> registry;
int cpp_test_entry() {
  Op two[2] = {inc, dbl}; Cursor c(two), d(two, 1); int a = (*c)(5) + (**d)(7) * 100; ++c; a += (*c)(9) * 10000;
  std::vector<Op> v{inc}; v.push_back(dbl); v.emplace_back(&neg); v.insert(v.begin(), dbl); registry.fill(inc);
    registry[2] = neg;
  int b = through(v, 3); for (Op f : registry) b = b * 3 + (f ? f(1) : 0);
    for (auto i = registry.rbegin(); i != registry.rend(); ++i) b += (*i)(10);
  const Op one[] = {neg}; const Op *rows[] = {two, one}; Table t(rows); std::map<int, Op> m; m[4] = dbl;
    m.emplace(5, neg);
  return a + b * 7 + t.run(0, 1, 21) * 3 + t.run(1, 0, 4) + m[4](8) + m.at(5)(1);
}
'''),
)
INVALID = (
    'template<int(*f)(int)>struct S{};int g(long);S<g>s;',
    'template<int(*f)(int)>struct S{};int(*p)(int);S<p>s;',
    'template<int(*f)(int)>struct S{};S<0>s;',
    'template<int(*f)(int)>struct S{};S<int>s;',
    'template<int(*f)(int)>struct S;int g(int);int h(int);void f(S<g>*p){S<h>*q=p;}',
)
GAPS = (
    ('int x;template<int*p>struct S{};S<&x>s;', 'cpp.unsupported.non-type-template-parameters'),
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
