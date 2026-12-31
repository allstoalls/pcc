"""template <auto N>.

N4659 [temp.param]/4, [temp.arg.nontype], [temp.deduct.type]/18.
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
    ('values-pointers-and-packs', 199928343, r'''
template <auto... A>
struct V {
  template <template <auto...> class T>
  using Instantiate = T<A...>;
  template <auto C>
  using PushFront = V<C, A...>;
  template <auto C>
  using PushBack = V<A..., C>;
  static constexpr int size = sizeof...(A);
  static constexpr long sum = (0 + ... + A);
};
template <class T>
struct ReverseOf;
template <auto A>
struct ReverseOf<V<A>> {
  using Result = V<A>;
};
template <auto A, auto... Rest>
struct ReverseOf<V<A, Rest...>> {
  using Result = typename ReverseOf<V<Rest...>>::Result::template PushBack<A>;
};
template <auto... A>
using ReverseValues = typename ReverseOf<V<A...>>::Result;
template <auto First, auto... Rest>
struct Head {
  static constexpr auto value = First;
};
static_assert(ReverseValues<1, 2, 'c'>::Instantiate<Head>::value == 'c', "");
static_assert(sizeof(ReverseValues<1, 2, 'c'>::Instantiate<Head>::value) == 1, "");

enum class Color { red, green = 7 };
struct Counter {
  int base;
  int add(int a) { return base + a; }
  int twice(int a) const { return 2 * (base + a); }
  static int plain(int a) { return a * 3; }
  int field;
};
int shared = 5;
int free_function(int a) { return a + 100; }

template <auto M>
struct Call {
  static int run(Counter &c, int a) { return (c.*M)(a); }
};
template <auto F>
int apply(int a) {
  return F(a);
}
template <auto N>
auto constant() {
  return N;
}
template <auto *P>
int read() {
  return *P;
}
template <auto &R>
int &refer() {
  return R;
}
template <auto D, class F>
int tagged(F f) {
  return D == Color::green ? f(1) : f(2);
}

template <auto M>
struct Kind {
  static constexpr int value = 1;
};
template <class R, class T, class A, R (T::*M)(A)>
struct Kind<M> {
  static constexpr int value = 2;
};
template <class T, T *P>
struct Kind<P> {
  static constexpr int value = 3;
};
template <>
struct Kind<nullptr> {
  static constexpr int value = 4;
};
template <>
struct Kind<9> {
  static constexpr int value = 5;
};

template <class T, class M, M method>
struct Adapt {
  static constexpr int value = 0;
};
template <class T, class A, int (T::*method)(A)>
struct Adapt<T, int (T::*)(A), method> {
  static int run(T &t) { return (t.*method)(A(1)); }
};
template <class T, class A, int (T::*method)(A) const>
struct Adapt<T, int (T::*)(A) const, method> {
  static int run(T &t) { return (t.*method)(A(2)) + 1; }
};
template <class T, auto... methods>
int each(T &t, V<methods...>) {
  int total = 0;
  ((total = total * 10 + Adapt<T, decltype(methods), methods>::run(t)), ...);
  return total;
}
template <auto N>
int by_argument(Head<N>) {
  return N;
}

int cpp_test_entry() {
  Counter c{4, 6};
  int r = Call<&Counter::add>::run(c, 3) + Call<&Counter::twice>::run(c, 1);
  r = r * 7 + apply<&Counter::plain>(4) + apply<free_function>(1);
  r = r * 7 + constant<3>() + sizeof(constant<'a'>()) + (constant<Color::green>() == Color::green);
  refer<shared>() = 9;
  r = r * 7 + read<&shared>();
  r = r * 7 + tagged<Color::green>([](int a) { return a * 11; }) + tagged<Color::red>([](int a) { return a * 11; });
  r = r * 7 + Kind<&Counter::add>::value * 10000 + Kind<&shared>::value * 1000 + Kind<nullptr>::value * 100 +
      Kind<9>::value * 10 + Kind<9L>::value;
  r = r * 7 + each(c, V<&Counter::add, &Counter::twice>());
  r = r * 7 + by_argument(Head<8>()) + by_argument(Head<'b'>());
  r = r * 7 + V<1, 2L, 'a'>::sum + V<1, 2>::PushFront<4>::PushBack<5L>::size;
  return r;
}
'''),
)
VALID = (
    'template <auto N> struct S { static constexpr int v = N; }; static_assert(S<3>::v == 3, ""); int g() '
    '{ return S<4>::v; }',
    "template <auto N> struct S { decltype(N) v; }; static_assert(sizeof(S<'a'>) == 1 && sizeof(S<3L>) == "
    '8, "");',
    "template <auto N> auto f() { return N; } int g() { return f<3>() + sizeof(f<'a'>()); }",
    'enum class E { a, b }; template <auto N> struct S { static constexpr bool v = N == E::b; }; '
    'static_assert(S<E::b>::v && !S<E::a>::v, "");',
    'template <auto... A> struct L {}; template <class T> struct R; template <auto A> struct R<L<A>> { '
    'using t = L<A>; }; template <auto A, auto... B> struct R<L<A, B...>> { using t = L<B...>; }; int '
    "f(L<2, 'c'>); int g() { return f(R<L<1, 2, 'c'>>::t()); }",
    'template <class T, class U> struct is { static constexpr bool value = false; }; template <class T> '
    'struct is<T, T> { static constexpr bool value = true; }; template <auto N> struct S {}; '
    'static_assert(!is<S<1>, S<1L>>::value && is<S<1>, S<2 - 1>>::value && !is<S<true>, S<1>>::value, "");',
    'struct C { int m(int a) { return a; } static int s(int a) { return a; } int d; }; template <auto M> '
    'struct S { static constexpr auto p = M; }; int g(C c) { return (c.*S<&C::m>::p)(3) + S<&C::s>::p(1); }',
    'struct C { int m(int a) { return a; } }; template <auto M> struct K { static constexpr int v = 1; }; '
    'template <class R, class T, class A, R (T::*M)(A)> struct K<M> { static constexpr int v = 2; }; '
    'static_assert(K<&C::m>::v == 2 && K<3>::v == 1 && K<nullptr>::v == 1, "");',
    'template <auto N> struct S {}; template <auto N> int f(S<N>) { return N; } int g() { return f(S<3>()) '
    "+ f(S<'a'>()); }",
    "template <template <auto...> class T> struct A { using t = T<1, 'c'>; }; template <auto... V> struct "
    'L { static constexpr int n = sizeof...(V); }; static_assert(A<L>::t::n == 2, "");',
    'template <auto... A> struct V { template <template <auto...> class T> using I = T<A...>; template '
    '<auto C> using F = V<C, A...>; template <auto C> using B = V<A..., C>; static constexpr int n = '
    'sizeof...(A); }; static_assert(V<1, 2>::F<\'a\'>::B<3L>::n == 4, ""); template <auto... V> struct L { '
    'static constexpr int n = sizeof...(V); }; static_assert(V<1, 2>::I<L>::n == 2, "");',
    'int x; template <auto *P> struct S { static int g() { return *P; } }; int g() { return S<&x>::g(); }',
    'int x; template <auto P> struct S { static int g() { return *P; } }; int g() { return S<&x>::g(); }',
    'template <const auto N> struct S { static constexpr int v = N; }; static_assert(S<3>::v == 3, "");',
    'template <auto N = 5> struct S { static constexpr int v = N; }; static_assert(S<>::v == 5, "");',
    'template <decltype(auto) N> struct S { static constexpr int v = N; }; static_assert(S<3>::v == 3, "");',
    'template <auto D, class F> struct K { F f; }; enum class E { a, b }; template <auto D, class F> auto '
    'mk(F f) { return K<D, F>{f}; } int g() { return mk<E::b>(3).f; }',
    'template <class C, class T, auto a, auto... b, unsigned long... I> int f(T t) { return sizeof...(b) + '
    "sizeof...(I); } int g() { return f<int, int, 1, 2, 'a'>(3); }",
    'template <auto N> constexpr int v = N; static_assert(v<3> == 3, "");',
    'template <auto N> using I = int[N]; static_assert(sizeof(I<3>) == 12, "");',
    'template <auto A, auto B> struct P { static constexpr auto v = A + B; }; static_assert(sizeof(P<1, '
    '2L>::v) == 8, "");',
    'template <class T, T N> struct IC { static constexpr T value = N; }; template <auto N> using C = '
    'IC<decltype(N), N>; static_assert(C<3>::value == 3 && sizeof(C<\'a\'>::value) == 1, "");',
    'template <auto N> struct S {}; template <class T> struct Q; template <auto N> struct Q<S<N>> { using '
    'type = decltype(N); }; template <class T, T N> int f(S<N>) { return sizeof(T); } '
    'static_assert(sizeof(Q<S<\'a\'>>::type) == 1, ""); int g() { return f(S<3L>()); }',
    'template <auto &R> struct S { static int g() { return R; } }; int x; int g() { return S<x>::g(); }',
    'struct C { void a(int); int b(char); }; template <auto... M> struct L { static constexpr int n = '
    'sizeof...(M); }; static_assert(L<&C::a, &C::b, nullptr>::n == 3, "");',
    'template <int N> struct S {}; template <template <auto> class T> struct A { T<3> v; }; A<S> a;',
    'template <auto N> struct S {}; template <template <int> class T> struct A { T<3> v; }; A<S> a;',
    'template <auto M> struct K { static constexpr int v = 1; }; template <class T, T *N> struct K<N> { '
    'static constexpr int v = 7; }; int x; void f(); static_assert(K<3>::v == 1 && K<&x>::v == 7 && '
    'K<&f>::v == 7 && K<f>::v == 7, "");',
    'template <auto M> struct K { static constexpr int v = 1; }; template <auto *N> struct K<N> { static '
    'constexpr int v = 7; }; int x; void f(); static_assert(K<3>::v == 1 && K<&x>::v == 7 && K<&f>::v == '
    '7, "");',
    'template <auto... M> struct K { static constexpr int v = 1; }; template <auto M, auto N> struct K<M, '
    'N> { static constexpr int v = 2; }; template <auto M> struct K<M, M> { static constexpr int v = 3; }; '
    'static_assert(K<3, 4>::v == 2 && K<3L>::v == 1 && K<1, \'\\1\'>::v == 2 && K<1, 1>::v == 3, "");',
    'template <class T, class U, U m> struct A { static constexpr int v = 1; }; struct C { void a(int); }; '
    'template <class T, class X, void (T::*m)(X)> struct A<T, void (T::*)(X), m> { static constexpr int v '
    '= 2; }; static_assert(A<C, decltype(&C::a), &C::a>::v == 2, "");',
    'template <class T, class U, U m> struct A { static constexpr int v = 1; }; struct C { void a(int); }; '
    'template <class T, class X, void (T::*m)(X)> struct A<T, void (T::*)(X), m> { static constexpr int v '
    '= 2; }; template <class T, auto... m> constexpr int s() { return (A<T, decltype(m), m>::v + ...); } '
    'static_assert(s<C, &C::a, &C::a>() == 4, "");',
    'template <bool b, auto... f> struct F; template <auto... f> struct F<true, f...> { static constexpr '
    'int v = sizeof...(f); }; template <auto... f> struct F<false, f...> { static constexpr int v = 10 + '
    'sizeof...(f); }; static_assert(F<true, 1, \'a\'>::v == 2 && F<false>::v == 10, "");',
    'template <template <auto...> class T, auto... V> struct A { using t = T<V...>; }; template <auto V> '
    'struct S { static constexpr int v = V; }; static_assert(A<S, 3>::t::v == 3, "");',
)
INVALID = (
    ('int x; template <auto N> struct S {}; S<x> s;',
     'cpp.nonconstant-template-argument'),
    ('template <auto N> struct S {}; S<int> s;',
     'cpp.template-argument-kind'),
)
GAPS = (
    ('double d; template <auto N> struct S {}; S<d> s;',
     'cpp.unsupported.non-type-template-parameters'),
    ('template <auto N> struct S {}; S<3.5> s;',
     'cpp.unsupported.non-type-template-parameters'),
    ('template <auto M> struct K { static constexpr int v = 1; }; template <class T, T N> struct K<N> { '
     "static constexpr int v = sizeof(T); }; static_assert(K<3>::v == 4 && K<3L>::v == 8 && K<'a'>::v == "
     '1, "");',
     'cpp.unsupported.class-templates'),
    ('template <class T, auto f0, auto... f> struct L {}; template <class T, auto f0, auto... f, unsigned '
     'long I0, unsigned long... I> int g(L<T, f0, f...>, T (*)[I0], T (*...p)[I]) { return I0 + '
     "sizeof...(I); } int h(int (*a)[3], int (*b)[4]) { return g(L<int, 1, 'a'>(), a, b); }",
     'cpp.unsupported.variadic-templates'),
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
