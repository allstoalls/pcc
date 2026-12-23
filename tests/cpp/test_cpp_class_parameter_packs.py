"""Parameter packs of class, alias and variable templates, and of class partial specializations.

N4659 [temp.variadic], [temp.class.spec], [temp.class.order], [temp.deduct.type]/5,9,10, [temp.alias],
[intseq]. PyTorch's c10 deduces a call signature with `struct function_traits<Result(Args...)>`.

GAPS are valid C++17 that is not implemented; INVALID must be rejected by both compilers. The symbol
names are those of the reference compiler, which another unit uses for the same specialization.
"""
import subprocess

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE, REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

MIX = '''
static int state = 17;
static void mix(long value) { state = int((state * 31L + value + 7) % 65521); }
'''
PROGRAMS = (
    ('class-bodies', r'''
#include <utility>
template<class... T> struct Bag {
    enum { count = sizeof...(T) };
    int sizes[sizeof...(T) + 1];
    static int total(T... t) { return (0 + ... + int(t)); }
    template<class... U> int more(U... u) { return total(u...) * 100 + sizeof...(U); }
    template<class U> int mixed(U u, T... t) { return int(u) * total(t...); }
    struct Inner { long last; Inner(T... t) : last((0L + ... + long(t))) {} long twice() const { return last * 2; } };
    using Pointers = Bag<T *...>;
    int out() const { return count * 7 + int(sizeof(sizes)); }
};
template<class R, class... A> class Call {
    R (*target)(void *, A...);
    void *object;
    template<class F> static R run(void *f, A... a) { return (*static_cast<F *>(f))(std::forward<A>(a)...); }
public:
    template<class F> Call(F *f) : target(run<F>), object(f) {}
    R operator()(A... a) const { return target(object, std::forward<A>(a)...); }
};
struct Add { int k; int operator()(int a, long &b) { b += a; return k + a; } };
int cpp_test_entry() {
    Bag<int, char> bag;
    mix(bag.more(3, 4)); mix(bag.mixed(5, 6, 7)); mix(bag.out()); mix(Bag<>().out()); mix(Bag<>::total());
    Bag<int, char>::Inner inner(8, 9); mix(inner.twice()); mix(sizeof(Bag<int, char>::Pointers)); mix(Bag<int, char>::Pointers::count);
    Add add = {40};
    long value = 2;
    Call<int, int, long &> call(&add);
    mix(call(10, value)); mix(value);
    return state % 251;
}
'''),
    ('signatures', r'''
template<class F> struct Traits { static constexpr int kind = 0; };
template<class R, class... A> struct Traits<R(A...)> {
    using Result = R; using Pointer = R (*)(A...);
    enum { kind = 1, arity = sizeof...(A), bytes = (0 + ... + int(sizeof(A))) };
};
template<class R, class... A> struct Traits<R (*)(A...)> : Traits<R(A...)> { enum { kind = 2 }; };
template<class C, class R, class... A> struct Traits<R (C::*)(A...)> : Traits<R(A...)> {
    using Owner = C; enum { kind = 3 };
};
template<class C, class R, class... A> struct Traits<R (C::*)(A...) const> : Traits<R(A...)> { enum { kind = 4 }; };
template<class R> struct Traits<R()> { enum { kind = 5, arity = 0, bytes = 0 }; };
template<class... A> struct Traits<void(A...)> { enum { kind = 6, arity = sizeof...(A), bytes = 0 }; };
struct Box { int v[3]; int get(char, long); int look(int) const; };
template<class T> int show() { return T::kind * 100 + T::arity * 10 + T::bytes; }
int twice(int a, short b) { return a * b; }
int cpp_test_entry() {
    mix(show<Traits<int(int, short)>>()); mix(show<Traits<int (*)(int, short)>>()); mix(show<Traits<long()>>()); mix(show<Traits<void(int, int)>>());
    mix(show<Traits<decltype(&Box::get)>>()); mix(show<Traits<decltype(&Box::look)>>()); mix(Traits<int>::kind);
    mix(sizeof(Traits<int (Box::*)(int)>::Owner)); mix(sizeof(Traits<double (*)(char)>::Result));
    Traits<int(int, short)>::Pointer p = twice;
    mix(p(6, 7));
    return state % 251;
}
'''),
    ('type-lists', r'''
template<class... T> struct List { static constexpr int size = sizeof...(T); };
template<class A, class B> struct Join;
template<class... A, class... B> struct Join<List<A...>, List<B...>> { using type = List<A..., B...>; };
template<class T, class L> struct Index;
template<class T, class... R> struct Index<T, List<T, R...>> { static constexpr int value = 0; };
template<class T, class H, class... R> struct Index<T, List<H, R...>> { static constexpr int value = 1 + Index<T, List<R...>>::value; };
template<class T, class L> struct Has;
template<class T> struct Has<T, List<>> { static constexpr bool value = false; };
template<class T, class... R> struct Has<T, List<T, R...>> { static constexpr bool value = true; };
template<class T, class H, class... R> struct Has<T, List<H, R...>> : Has<T, List<R...>> {};
template<int I, class L> struct At;
template<class H, class... R> struct At<0, List<H, R...>> { using type = H; };
template<int I, class H, class... R> struct At<I, List<H, R...>> : At<I - 1, List<R...>> {};
template<class L> struct Reverse;
template<> struct Reverse<List<>> { using type = List<>; };
template<class H, class... R> struct Reverse<List<H, R...>> { using type = typename Join<typename Reverse<List<R...>>::type, List<H>>::type; };
template<class... T> using Pointers = List<T *...>;
template<class L> struct Strip;
template<class... T> struct Strip<Pointers<T...>> { using type = List<T...>; };
template<class... T> int count(Pointers<T...>) { return sizeof...(T); }
int cpp_test_entry() {
    using L = Join<List<char, short>, List<int, double>>::type;
    mix(L::size); mix(Index<int, L>::value); mix(Has<double, L>::value); mix(Has<float, L>::value);
    mix(sizeof(At<3, L>::type)); mix(sizeof(At<0, Reverse<L>::type>::type)); mix(Index<char, Reverse<L>::type>::value);
    mix(Strip<List<int *, char *>>::type::size); mix(count(List<int *, char *, long *>())); mix(Join<List<>, List<>>::type::size);
    return state % 251;
}
'''),
    ('recursive-storage', r'''
#include <utility>
template<class... T> struct Tuple;
template<> struct Tuple<> { int sum() const { return 0; } };
template<class H, class... R> struct Tuple<H, R...> {
    H head; Tuple<R...> rest;
    Tuple(H h, R... r) : head(h), rest(r...) {}
    int sum() const { return int(head) + 3 * rest.sum(); }
};
template<int I> struct Get {
    template<class H, class... R> static long from(const Tuple<H, R...> &t) { return Get<I - 1>::from(t.rest); }
};
template<> struct Get<0> { template<class H, class... R> static H from(const Tuple<H, R...> &t) { return t.head; } };
template<class T, class... R> struct Best { static constexpr int rank = 1; };
template<class T, class... R> struct Best<T *, R...> { static constexpr int rank = 2; };
template<class T> struct Best<T> { static constexpr int rank = 3; };
template<class T, class U, class... R> struct Best<T, U *, R...> { static constexpr int rank = 4; };
int cpp_test_entry() {
    Tuple<int, char, long> t(5, 'a', 7L);
    mix(t.sum()); mix(Get<0>::from(t)); mix(Get<2>::from(t));
    mix(Best<int, int>::rank); mix(Best<int *, int>::rank); mix(Best<int>::rank); mix(Best<int, int *, int>::rank);
    return state % 251;
}
'''),
    ('integer-sequences', r'''
#include <utility>
#include <type_traits>
template<class T, T... N> struct Values { static constexpr int size = sizeof...(N); static constexpr long sum = (0L + ... + long(N)); static constexpr bool all = (N && ...); };
template<class S> struct Sum;
template<class T, T... N> struct Sum<std::integer_sequence<T, N...>> : Values<T, N...> {};
template<class S> struct Last;
template<std::size_t... N> struct Last<std::index_sequence<N...>> { static constexpr int value = (0, ..., int(N)); };
template<int... N> struct Max;
template<int A> struct Max<A> { static constexpr int value = A; };
template<int A, int... R> struct Max<A, R...> { static constexpr int value = A > Max<R...>::value ? A : Max<R...>::value; };
struct Row { int v[6]; };
template<std::size_t... I> int pick(const Row &row, std::index_sequence<I...>) { int r = 0; ((r = r * 5 + row.v[I]), ...); return r; }
template<class T, T... N> int spread(std::integer_sequence<T, N...>) { const int v[] = {int(N)...}; return v[sizeof...(N) - 1] + int(sizeof(T)); }
template<class... T> int slots(T...) { return Last<std::index_sequence_for<T...>>::value; }
static_assert(std::is_same_v<std::make_index_sequence<3>, std::index_sequence<0, 1, 2>>);
static_assert(std::is_same_v<std::make_integer_sequence<int, 0>, std::integer_sequence<int>>);
static_assert(std::is_same_v<std::make_integer_sequence<signed char, 1>::value_type, signed char>);
int cpp_test_entry() {
    Row row = {{4, 3, 2, 1, 0, 9}};
    mix(pick(row, std::make_index_sequence<6>())); mix(pick(row, std::index_sequence<5, 0>()));
    mix(Sum<std::make_integer_sequence<int, 10>>::sum); mix(Sum<std::integer_sequence<bool, true, false>>::all);
    mix(Values<bool>::all); mix(Values<char, 'a', 'b'>::sum); mix(std::make_index_sequence<150>::size());
    mix(spread(std::make_integer_sequence<short, 9>())); mix(slots(1, 2L, 'c')); mix(Max<3, 9, 4>::value);
    return state % 251;
}
'''),
)
EXPECTED = {
    'class-bodies': 143,
    'signatures': 152,
    'type-lists': 155,
    'recursive-storage': 179,
    'integer-sequences': 108,
}
ADMITTED = (
    'template<class... T> struct S { template<class U> int f(U u, T... t) { return int(u) + (0 + ... + int(t)); } }; int main() { return S<int, char>().f(3, 4, 5); }',
    'template<class R, class... A> struct F { using P = R (*)(A...); P p; R call(A... a) const { return p(a...); } }; int add(int a, int b) { return a + b; } int main() { F<int, int, int> f = {add}; return f.call(3, 4); }',
    'template<class T> struct D; template<class R, class A, class... B> struct D<R(A, B...)> { using first = A; }; int main() { D<int(char, int)>::first c = 1; return c; }',
    'template<class... T> struct L {}; template<class T> struct D; template<class... A, class... B> struct D<L<L<A...>, L<B...>>> { static constexpr int n = sizeof...(A) * 10 + sizeof...(B); }; int main() { return D<L<L<int, int>, L<int>>>::n; }',
    'template<class... T> struct L {}; template<class A, class B> struct Same { static constexpr bool v = false; }; template<class... T> struct Same<L<T...>, L<T...>> { static constexpr bool v = true; }; int main() { return Same<L<int>, L<int>>::v && !Same<L<int>, L<long>>::v; }',
    'template<class T, class... R> struct V { static constexpr int n = 1; }; template<class T, class U, class... R> struct V<T, U, R...> { static constexpr int n = 2; }; int main() { return V<int, int>::n * 10 + V<int>::n; }',
    "template<class T, T... N> struct Seq; template<class T, T... N> struct Seq { int f() { return 0; } }; int main() { return Seq<char, 'a'>().f(); }",
    'template<class T, int... N> struct S {}; template<class T, int... N> int f(S<T, 0, N...>) { return (N + ... + 0); } int main() { return f(S<int, 0, 1, 2>()); }',
    'template<class... T> struct L {}; template<class T> struct D { static constexpr int n = 1; }; template<class... T> struct D<const L<T...> *> { static constexpr int n = 2; }; int main() { return D<const L<int> *>::n * 10 + D<L<int> *>::n; }',
    'template<class... T> struct S { using F = void (*)(T &&...); static constexpr bool e = sizeof...(T) == 0; }; int main() { return S<>::e * 10 + S<int>::e; }',
    'template<class... T> struct B {}; template<class... T> struct D : B<T *...> { int x; }; int main() { D<int> d; d.x = 3; B<int *> &b = d; (void)b; return d.x; }',
)
INVALID = (
    ('template<class... T> struct S { T v; }; int main() { S<int> s; return 0; }', 'cpp.invalid-pack'),
    ('template<class R, class... A> struct S; template<class R, class... A> struct S<A..., R> {}; int main() { return 0; }', 'cpp.invalid-pack'),
    ('template<class T> struct S; template<class R, class... A> struct S<R *> {}; int main() { return 0; }', 'cpp.invalid-pack'),
    ('template<class T> struct S; template<class R, class... A> struct S<R(A...)> {}; template<class Q, class... B> struct S<Q(B...)> {}; int main() { return 0; }', 'cpp.redeclaration'),
    ('template<class T, class U> struct P {}; template<class... T> struct S { P<T...> p; }; int main() { S<int> s; return 0; }', 'cpp.template-argument-count'),
    ('template<class T> struct S; template<class R, class... A> struct S<R(A...)> {}; int main() { S<int> s; return 0; }', 'cpp.incomplete-class'),
    ('template<class... T> struct L {}; template<class A, class B> struct Z; template<class... A, class... B> struct Z<L<A...>, L<B...>> { int f(L<L<A, B>...>) { return 0; } }; int main() { Z<L<int>, L<int, int>> z; return 0; }', 'cpp.invalid-pack'),
    ('template<class T, T... N> struct S {}; int main() { S<int, 1.5> s; return 0; }', 'cpp.invalid-template-argument'),
)
GAPS = (
    ('struct A { int a; }; struct B { int b; }; template<class... T> struct D : T... { int x; }; int main() { D<A, B> d; d.x = 1; return d.x; }', 'cpp.unsupported.base-classes'),
    ('template<template<class> class C, class... T> struct S { static constexpr int n = sizeof...(T); }; template<class T> struct Q {}; int main() { return S<Q, int>::n; }', 'cpp.unsupported.templates'),
    ('struct O { template<class... A> struct In { static constexpr int n = sizeof...(A); }; }; int main() { return O::In<int>::n; }', 'cpp.unsupported.variadic-templates'),
    ('template<class... T> struct L {}; template<class T, class U> struct S; template<class... A, class... B> struct S<L<A...>, L<B...>>; int main() { return 0; }', 'cpp.unsupported.variadic-templates'),
    ('template<class T> struct D; template<class... A> struct D<int(A..., ...)> { static constexpr int n = 1; }; int main() { return D<int(int, ...)>::n; }', 'cpp.unsupported.variadic-functions'),
    ('template<class... T> struct S { static int g(T... t) { return (0 + ... + int(t)); } template<class... U> int f(U... u) { return g(T(u)...); } }; int main() { return S<int, char>().f(3, 4); }', 'cpp.unsupported.variadic-templates'),
    ('template<class... T> struct S { int m(); }; template<class... T> int S<T...>::m() { return sizeof...(T); } int main() { return S<int, char>().m(); }', 'cpp.unsupported.template-id-declarators'),
)
HEAD = '''
#include <utility>
namespace h {
template<int... N> struct Ints {};
template<class T, int... N> struct Mixed {};
template<class T, T... N> struct Typed {};
template<class... T> struct List {};
template<class T, class... R> struct Head {};
template<class... T> using Pointers = List<T *...>;
template<class... T> using After = List<int, T...>;
template<class... R> using IntHead = Head<int, R &...>;
template<int... N> using TypedInts = Typed<int, N...>;
'''
NAMES = (
    ('template<int... N> int f1(Ints<N...>) { return 0; }', 'f1(Ints<1, 2>())',
     '_ZN1h2f1IJLi1ELi2EEEEiNS_4IntsIJXspT_EEEE'),
    ('template<int... N> int f1(Ints<N...>) { return 0; }', 'f1(Ints<>())',
     '_ZN1h2f1ITpTniJEEEiNS_4IntsIJXspT_EEEE'),
    ('template<class T, int... N> int f2(Mixed<T, N...>, Ints<N...>) { return 0; }', 'f2(Mixed<int, 1>(), Ints<1>())',
     '_ZN1h2f2IiJLi1EEEEiNS_5MixedIT_JXspT0_EEEENS_4IntsIJXspT0_EEEE'),
    ('template<class T, int... N> int f3(Mixed<T, 0, N...>) { return 0; }', 'f3(Mixed<int, 0, 1, 2>())',
     '_ZN1h2f3IiJLi1ELi2EEEEiNS_5MixedIT_JLi0EXspT0_EEEE'),
    ('template<class T, T... N> int f4(Typed<T, N...>) { return 0; }', "f4(Typed<char, 'a'>())",
     '_ZN1h2f4IcTpTnT_JLc97EEEEiNS_5TypedIS1_JXspT0_EEEE'),
    ('template<class T, T... N> int f4(Typed<T, N...>, T) { return 0; }', 'f4(Typed<bool, true, false>(), true)',
     '_ZN1h2f4IbTpTnT_JLb1ELb0EEEEiNS_5TypedIS1_JXspT0_EEEES1_'),
    ('template<class R, class T, T... N> R f5(Ints<1>, Typed<T, N...>, T) { return R(); }', 'f5<int>(Ints<1>(), Typed<long>(), 1L)',
     '_ZN1h2f5IilTpTnT0_JEEET_NS_4IntsIJLi1EEEENS_5TypedIS1_JXspT1_EEEES1_'),
    ('template<int... N> int f6(Ints<N...>, Ints<(N + 1)...>) { return 0; }', 'f6(Ints<1, 2>(), Ints<2, 3>())',
     '_ZN1h2f6IJLi1ELi2EEEEiNS_4IntsIJXspT_EEEENS1_IJXspplT_Li1EEEEE'),
    ('template<class... T> int f7(Pointers<T...>) { return 0; }', 'f7(List<int *, char *>())',
     '_ZN1h2f7IJicEEEiNS_4ListIJDpPT_EEE'),
    ('template<class... T> int f8(After<char, T...>) { return 0; }', 'f8(List<int, char, long>())',
     '_ZN1h2f8IJlEEEiNS_4ListIJicDpT_EEE'),
    ('template<class... R> int f9(IntHead<R...>) { return 0; }', 'f9(Head<int, char &>())',
     '_ZN1h2f9IJcEEEiNS_4HeadIiJDpRT_EEE'),
    ('template<int... N> int f10(TypedInts<N...>) { return 0; }', 'f10(Typed<int, 3, 4>())',
     '_ZN1h3f10IJLi3ELi4EEEEiNS_5TypedIiJXspT_EEEE'),
    ('struct S { template<int... N> int m(Ints<N...> *) const { return 0; } };', 'S().m((Ints<4, 5> *)0)',
     '_ZNK1h1S1mIJLi4ELi5EEEEiPNS_4IntsIJXspT_EEEE'),
    ('template<class T> struct V; template<class R, class... A> struct V<R(A...)> { static int m(A...) { return 0; } };', 'V<int(int, char)>::m(1, 2)',
     '_ZN1h1VIFiicEE1mEic'),
    ('template<class T> struct V; template<class C, class R, class... A> struct V<R (C::*)(A...) const> { static int m(C *) { return 0; } };', 'V<int (Ints<1>::*)(long) const>::m(0)',
     '_ZN1h1VIMNS_4IntsIJLi1EEEEKFilEE1mEPS2_'),
)


def units(source, target=TARGET):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


def named_unit(declaration, call):
    return HEAD + declaration + '''
}
int main() {
    using namespace h;
    return (int)''' + call + ';\n}\n'


@pytest.mark.parametrize('name,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, source):
    linux = units(MIX + source, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(linux) == compile_host_cpp(linux)


@pytest.mark.parametrize('name,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, source, tmp_path, monkeypatch):
    assert run_owned_cpp(units(MIX + source), tmp_path, monkeypatch) == EXPECTED[name]


@pytest.mark.parametrize('name,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, source, tmp_path):
    assert run_reference_cpp((('unit.cpp', MIX + source),), tmp_path) == EXPECTED[name]


@pytest.mark.parametrize('source', ADMITTED)
def test_valid_programs_are_admitted(source):
    for target in (TARGET, 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple=TARGET).parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple=TARGET).parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, output


@pytest.mark.parametrize('declaration,call,name', NAMES, ids=[row[2] for row in NAMES])
def test_names_are_those_of_the_abi(declaration, call, name):
    parser = CppParser(target_triple=TARGET)
    parser.parse(units(named_unit(declaration, call))[0][1], 'unit.cpp')
    assert name in {getattr(entry.value, 'c_name', None) for entry in parser.instance_registry.entries.values()}


@pytest.mark.parametrize('declaration,call,name', NAMES, ids=[row[2] for row in NAMES])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_uses_the_same_name(declaration, call, name, tmp_path):
    (tmp_path / 'unit.cpp').write_text(named_unit(declaration, call))
    subprocess.run([REFERENCE, '-std=c++17', '-w', '-c', str(tmp_path / 'unit.cpp'), '-o', str(tmp_path / 'unit.o')],
                   check=True, capture_output=True, timeout=120)
    symbols = subprocess.run(['nm', str(tmp_path / 'unit.o')], check=True, capture_output=True, text=True, timeout=30).stdout
    assert {name, '_' + name} & {line.split()[-1] for line in symbols.splitlines()}
