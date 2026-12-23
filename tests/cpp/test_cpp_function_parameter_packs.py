"""Function templates with a template parameter pack.

N4659 [temp.variadic], [temp.arg.explicit]/3, [temp.deduct.call]/1, [temp.deduct.type]/5,9,10,
[temp.deduct.partial]/11, [expr.prim.fold], [expr.sizeof]/5. PyTorch's c10 constructs objects through
members such as `template <typename... Args> T &emplace(Args &&...args)`.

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
    ('calls-forwarding-and-folds', r'''
#include <utility>
int sum() { return 0; }
template<class T, class... R> int sum(T first, R... rest) { return int(first) + sum(rest...); }
template<class... A> unsigned long count(const A &...) { return sizeof...(A); }
template<class T, class... A> T make(A &&... a) { return T(std::forward<A>(a)...); }
struct P { int x, y; P(int a, int b) : x(a), y(b) {} P() : x(7), y(8) {} };
template<class... A> int folded(A... a) { return (a + ... + 0) * 10 + (0 - ... - a); }
template<class... A> bool all(A... a) { return (a && ...); }
struct Agg { int a, b, c; };
struct Box {
    int n;
    template<class... A> explicit Box(int k, A &&... a) : n(k + sum(std::forward<A>(a)...)) {}
    template<class... A> int emplace(A &&... a) { P p(std::forward<A>(a)...); return p.x * 100 + p.y + n; }
    template<class T, class... A> static T of(const A &... a) { return T{a...}; }
};
int kind(int &) { return 1; }
int kind(const int &) { return 2; }
int kind(int &&) { return 3; }
template<class... A> int kinds(A &&... a) { int r = 0; ((r = r * 10 + kind(std::forward<A>(a))), ...); return r; }
int cpp_test_entry() {
    mix(sum(1)); mix(sum(1, 2L, 'a')); mix(count()); mix(count(1, 2.0, "x"));
    P p = make<P>(3, 4), q = make<P>();
    mix(p.x * 1000 + p.y * 100 + q.x * 10 + q.y);
    mix(folded(1, 2, 3)); mix(folded()); mix(all(true, false)); mix(all());
    Box b(1, 2, 3), c(5);
    mix(b.n); mix(c.n); mix(b.emplace(1, 2)); mix(b.emplace());
    Agg g = Box::of<Agg>(1, 2, 3);
    int i = 1; const int k = 2;
    mix(g.a * 100 + g.b * 10 + g.c); mix(kinds(i, k, 3)); mix(kinds());
    return state;
}
'''),
    ('overloads-and-explicit-arguments', r'''
#include <utility>
#include <type_traits>
int f(int) { return 1; }
template<class... A> int f(A...) { return 2; }
template<class T> int f(T *) { return 3; }
template<class T, class... A> int g(T, A...) { return 1; }
template<class... A> int g(A...) { return 2; }
template<class T, class U> int g(T, U) { return 3; }
template<class R, class... A> R conv(A... a) { R r = 0; ((r += R(a)), ...); return r; }
template<int... N> int values() { return (N + ... + 0); }
template<class T, int... N> int mixed(T t) { return int(t) * sizeof...(N) + (N * ... * 1); }
template<class... U, class = std::enable_if_t<(std::is_integral_v<U> && ...)>> int only(U...) { return sizeof...(U); }
template<class... U, class = std::enable_if_t<!(std::is_integral_v<U> && ...)>, class = void> int only(U...) { return -int(sizeof...(U)); }
template<class F, class... A> auto call(F &&fn, A &&... a) -> decltype(fn(std::forward<A>(a)...)) { return fn(std::forward<A>(a)...); }
int add3(int a, int b, int c) { return a * 100 + b * 10 + c; }
template<class... A> struct Tup { static constexpr int n = sizeof...(A); };
template<class... A> int from(const Tup<A...> &) { return sizeof...(A) * 10; }
template<class T, class U = int, class... R> int dflt(T, U u = 4, R... r) { return sizeof(U) * 10 + u + sizeof...(r); }
int cpp_test_entry() {
    int i = 5;
    mix(f(1)); mix(f(1L)); mix(f(&i)); mix(f());
    mix(g(1)); mix(g(1, 2)); mix(g(1, 2, 3)); mix(g());
    mix(conv<long>(1, 2L, 'a')); mix(conv<int, int, int>(3.7, 4.9));
    mix(values<>()); mix(values<1, 2, 3>()); mix(mixed<int, 4, 5>(2));
    mix(only(1, 2)); mix(only(1, 2.0)); mix(only());
    mix(call(add3, 1, 2, 3)); mix(call([&](int &r) { r = 9; return r + 1; }, i)); mix(i);
    mix(from(Tup<int, char, long>())); mix(from(Tup<>()));
    mix(dflt(1)); mix(dflt(1, 2.0)); mix(dflt(1, 'a', 3, 4));
    return state;
}
'''),
    ('declarations-and-members', r'''
#include <utility>
namespace n {
struct Q { int v; };
template<class T, class... R> int total(const T &t, const R &... r);
inline int total() { return 0; }
int value(const Q &q) { return q.v; }
int value(int v) { return v * 2; }
int early() { return total(1, 2, 3); }
template<class First, class... Others> int total(const First &first, const Others &... others) { return value(first) + total(others...); }
template<class... A> static inline int cnt(A &&...) { return sizeof...(A); }
}
using n::cnt;
struct S {
    int k;
    template<class... A> int m(A... a) const;
    template<class... A> static int st(A &&... a);
    template<class... A> int operator()(A &&...) { return k * sizeof...(A); }
    template<class... A> int through(A... a) { return m(a...) + st(a...); }
};
int before() { return S::st(1, 2); }
template<class... B> int S::m(B... b) const { return k + sizeof...(b); }
template<class... B> int S::st(B &&...) { return sizeof...(B); }
template<class... T> struct Holder {
    template<class... U> static int both(U... u) { return sizeof...(T) * 10 + sizeof...(u); }
    template<class U, class... V> int nested(U u, V &&... v) { return both(u, v...) + both(std::forward<V>(v)...); }
};
struct Conv {
    int a;
    template<class... A> Conv(A &&...) : a(sizeof...(A)) {}
    Conv(const Conv &o) : a(o.a + 100) {}
    Conv(Conv &&o) : a(o.a + 1000) {}
};
int cpp_test_entry() {
    n::Q q{40};
    mix(total(q, 1)); mix(n::early()); mix(cnt(1, 2, 3));
    S s{7}; const S &cs = s;
    mix(cs.m(1, 2)); mix(cs.m()); mix(S::st()); mix(s(1, 2, 3)); mix(s.through(4, 5)); mix(before());
    Holder<int, long> h; int i = 1;
    mix(Holder<int>::both(1, 2)); mix(h.nested(i, i, 3));
    Conv c0, c1(1), c2(1, 2); const Conv &cr = c2;
    Conv c3(c2), c4(cr), c5(static_cast<Conv &&>(c1));
    mix(c0.a); mix(c2.a); mix(c3.a); mix(c4.a); mix(c5.a);
    return state;
}
'''),
    ('constants-addresses-and-specializations', r'''
template<class... A> constexpr int maximum(A... a) { int v[] = {a...}; int m = v[0]; for (unsigned i = 1; i < sizeof...(a); i++) if (v[i] > m) m = v[i]; return m; }
template<class... A> constexpr int csum(A... a) { return (0 + ... + a); }
static_assert(csum(1, 2, 3) == 6, "sum");
static_assert(csum() == 0);
template<int N> struct K { static constexpr int v = N; };
template<class... A> int f(A... a) { return sizeof...(a); }
template int f<int, long>(int, long);
template<> int f<char>(char c) { return c; }
template<class T, class... A> int g(T t, A... a) { return t + sizeof...(a); }
template<class... A> int quiet(A...) noexcept(sizeof...(A) > 1) { return 1; }
static_assert(noexcept(quiet(1, 2)) && !noexcept(quiet(1)), "noexcept");
template<class... A> void digits(int &out, A &&... a) { ((out = out * 10 + a), ...); }
template<class... A> int captured(A... a) { auto l = [a...] { return (a + ...); }; return l(); }
template<class... A> int looped(A... a) { int v[] = {0, a...}, s = 0; for (int x : v) s = s * 2 + x; return s; }
int cpp_test_entry() {
    mix(maximum(3, 9, 4)); mix(K<csum(4, 5)>::v);
    int (*p)(int, int) = &f<int, int>; int (*q)() = f<>; int (*r)(int, char, char) = g<int, char, char>;
    mix(p(1, 2)); mix(q()); mix(r(5, 'a', 'b')); mix(f('a')); mix(f(1, 2L));
    int out = 0; digits(out, 1, 2, 3); mix(out);
    mix(captured(1, 2)); mix(looped(1, 2, 3)); mix(looped());
    return state;
}
'''),
)
EXPECTED = {
    'calls-forwarding-and-folds': 14679, 'overloads-and-explicit-arguments': 56280, 'declarations-and-members': 52202,
    'constants-addresses-and-specializations': 33027,
}
ADMITTED = (
    'template<class... A> int f(A... a); int main() { return f(1); }',
    'template<class... A> int f(A... a) = delete; int f(int) { return 0; } int main() { return f(1); }',
    'template<class... A> int f(const char *s, ...); int main() { return 0; }',
    'namespace n { struct Q {}; } template<class... A> int f(A... a) { return g(a...); } namespace n { int g(Q) { return 1; } } int main() { return f(n::Q()); }',
    'template<template<class...> class C, class... A> int f(C<A...>) { return 1; } int main() { return 0; }',
    'template<class R, class... A> int f(R (*g)(A...)); int main() { return 0; }',
)
INVALID = (
    ('template<class... A> int f(A... a) { return a; } int main() { return f(1); }', 'cpp.invalid-pack'),
    ('template<class... A> int f(A... a) { return (a + ...); } int main() { return f(); }', 'cpp.invalid-fold'),
    ('template<class T> int f(T a) { return sizeof...(T); } int main() { return f(1); }', 'cpp.invalid-pack'),
    ('template<class... A> int f(A... a) { return 1; } template<class... B> int f(B... b) { return 2; } int main() { return f(1); }', 'cpp.redefinition'),
    ('template<class T, class... A> int f(T t, A... a) { return 1; } int main() { return f(); }', 'cpp.no-viable-overload'),
    ('template<class T, class... A> int f(T t, A... a) { return 1; } int main() { return f<int, int, int>(1); }', 'cpp.no-viable-overload'),
    ('struct P { P(int); }; template<class... A> int f(A... a) { P p(a...); return 1; } int main() { return f(1, 2); }', 'cpp.no-viable-overload'),
    ('template<class... A> int f(A... a) = delete; int main() { return f(1); }', 'cpp.use-of-deleted-function'),
    ('struct S { template<class... A> S(A...) = delete; S(int) {} }; int main() { S s(1); S t(1, 2); }', 'cpp.use-of-deleted-function'),
    ('struct S { private: template<class... A> int m(A... a) { return 1; } }; int main() { S s; return s.m(1); }', 'cpp.member-access'),
    ('struct S { template<class... A> int m(A... a) { return 1; } }; int main() { const S s{}; return s.m(1); }', 'cpp.no-viable-overload'),
    ('template<class... A> int f(A... a) { return sizeof...(a) + g(a...); } int g(int); int main() { return f(1); }', 'cpp.undeclared'),
    ('struct S { template<class... A> int m(A... a); }; template<class... A> int S::m(A... a) { return 1; } template<class... A> int S::m(A... a) { return 1; } int main() { return 0; }', 'cpp.redefinition'),
    ('struct S { template<class... A> int m(A... a); }; template<class... A> int S::m(A &... a) { return 1; } int main() { return 0; }', 'cpp.no-matching-member'),
)
GAPS = (
    ('template<class... A, class... B> int f(A... a, B... b) { return 1; } int main() { return f(1); }', 'cpp.unsupported.variadic-templates'),
    ('template<class... A> int f(A... a, A *... b) { return 1; } int main() { return f(); }', 'cpp.unsupported.variadic-templates'),
    ('struct S { template<class... A> friend int m(A... a) { return 1; } }; int main() { return 0; }', 'cpp.unsupported.variadic-templates'),
    ('template<class R, class... A> int f(R (*g)(A...)) { return sizeof...(A); } int h(int, int); int main() { return f(h); }', 'cpp.unsupported.function-pointers'),
    ('template<class... A> int f(A... a) { return 1; } int main() { int (*p)(int) = f; return p(1); }', 'cpp.unsupported.function-pointers'),
    ('template<class... A> auto f(A... a) { return (a + ...); } int main() { return f(1, 2); }', 'cpp.unsupported.syntax'),
)
HEAD = '''
#include <utility>
#include <type_traits>
namespace h {
struct P {};
template<class... A> struct Tup {};
template<class T, class... A> struct Head {};
template<class T, int N> struct Arr {};
template<bool B, class T> struct En { typedef T type; };
template<class T> struct En<false, T> {};
template<class T> constexpr bool Small = sizeof(T) < 5;
'''
NAMES = (
    ('template<class... A> int f1(A...) { return 0; }', 'f1()', '_ZN1h2f1IJEEEiDpT_'),
    ('template<class... A> int f1(A...) { return 0; }', 'f1(1, 2L, P())', '_ZN1h2f1IJilNS_1PEEEEiDpT_'),
    ('template<class T, class... A> T f2(T t, const A &...) { return t; }', 'f2(1, 2)', '_ZN1h2f2IiJiEEET_S1_DpRKT0_'),
    ('template<class... A> int f3(Tup<A...> *, Tup<A...> *) { return 0; }', 'f3(&t, &t)',
     '_ZN1h2f3IJilEEEiPNS_3TupIJDpT_EEES5_'),
    ('template<class T, class... A> int f4(Head<T, A...> *, A...) { return 0; }', "f4(&d, 'a', 'b')",
     '_ZN1h2f4IiJccEEEiPNS_4HeadIT_JDpT0_EEES4_'),
    ('template<class... A> int f5(Tup<A *...>, A &&...) { return 0; }', 'f5(Tup<int *, long *>(), 1, 2L)',
     '_ZN1h2f5IJilEEEiNS_3TupIJDpPT_EEEDpOS2_'),
    ('template<int... N> int f6() { return 0; }', 'f6<1, -2>()', '_ZN1h2f6IJLi1ELin2EEEEiv'),
    ('template<int... N> int f6() { return 0; }', 'f6<>()', '_ZN1h2f6ITpTniJEEEiv'),
    ('template<class T, int... N> int f7(T) { return 0; }', 'f7<int, 3>(1)', '_ZN1h2f7IiJLi3EEEEiT_'),
    ('template<class... A> typename En<(sizeof...(A) > 1), int>::type f8(A...) { return 0; }', 'f8(1, 2)',
     '_ZN1h2f8IJiiEEENS_2EnIXgtsZT_Li1EEiE4typeEDpT_'),
    ('template<class... A> typename En<(Small<A> && ...), int>::type f9(A...) { return 0; }', 'f9(1, 2)',
     '_ZN1h2f9IJiiEEENS_2EnIXfraa5SmallIT_EEiE4typeEDpS2_'),
    ('template<class... A> typename En<(... || Small<A>), int>::type f10(A...) { return 0; }', 'f10(1, 2)',
     '_ZN1h3f10IJiiEEENS_2EnIXfloo5SmallIT_EEiE4typeEDpS2_'),
    ('template<class F, class... A> auto f11(F fn, A... a) -> decltype(fn(a...)) { return fn(a...); }', 'f11(&two, 1, 2)',
     '_ZN1h3f11IPFiiiEJiiEEEDTclfp_spfp0_EET_DpT0_'),
    ('template<class... A> auto f12(A... a) -> decltype(sizeof...(a)) { return 0; }', 'f12(1, 2)',
     '_ZN1h3f12IJiiEEEDTsZfp_EDpT_'),
    ('template<class... A> int f13(A..., int) { return 0; }', "f13<char, long>('a', 1, 2)",
     '_ZN1h3f13IJclEEEiDpT_i'),
    ('template<class T, class... A> int f14(T, T *, A..., Arr<T, 3>) { return 0; }', 'f14<int, char>(1, nullptr, 2, Arr<int, 3>())',
     '_ZN1h3f14IiJcEEEiT_PS1_DpT0_NS_3ArrIS1_Li3EEE'),
    ('struct S { template<class... A> int m(A &&...) const { return 0; } };', 'S().m(1, P())',
     '_ZNK1h1S1mIJiNS_1PEEEEiDpOT_'),
    ('struct S { template<class T, class... A> static T m(const A &...) { return T(); } };', 'S::m<int>(1, 2.0)',
     '_ZN1h1S1mIiJidEEET_DpRKT0_'),
    ('template<class T> struct V { template<class... A> int m(T, A...) { return 0; } };', 'V<int>().m(1, 2, 3)',
     '_ZN1h1VIiE1mIJiiEEEiiDpT_'),
)


def units(source, target=TARGET):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


def named_unit(declaration, call):
    return HEAD + declaration + '''
int two(int a, int b) { return a + b; }
}
int main() {
    using namespace h;
    Tup<int, long> t;
    Head<int, char, char> d;
    (void)&t, (void)&d;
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
