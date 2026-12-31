"""Calls of objects with a dependent type, and lambda-expressions in declarations that deduce a type.

N4659 [temp.dep.expr], [over.call.object], [expr.prim.lambda]/2, [dcl.struct.bind], [over.match.best]/1.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'template <class T, class F = T()> struct C { F *f; T run() { return f(); } }; int five(); int g() { '
    'C<int> c{five}; return c.run(); }',
    'template <class T, class F = T()> struct C { F *f; T run() { return this->f(); } }; int five(); int '
    'g() { C<int> c{five}; return c.run(); }',
    'template <class T, class F> struct C { F *f; T run() { return f(); } }; int five(); int g() { C<int, '
    'int()> c{five}; return c.run(); }',
    'template <class T, class F> struct C { F f; T run() { return f(); } }; int five(); int g() { C<int, '
    'int (*)()> c{five}; return c.run(); }',
    'template <class T> struct C { T *f; int run() { return f(); } }; int five(); int g() { C<int()> '
    'c{five}; return c.run(); }',
    'template <class T, class F> struct C { F *f; T run() { return f(); } T run2() { return (*f)(); } }; '
    'struct L { int operator()() { return 1; } }; int g() { L l; C<int, L> c{&l}; return c.run2(); }',
    'template <class T, class F> T run(F *f) { return f(); } int five(); int g() { return run<int>(five); }',
    'template <class F> auto run(F *f) { return f(); } int five(); int g() { return run(five); }',
    'template <class F> struct C { F &f; int run() { return f(); } }; int five(); int g() { C<int()> '
    'c{five}; return c.run(); }',
    'template <class F> struct C { F f; int run(int k) { return f(k)(k); } }; int five(int); using P = int '
    '(*)(int); P six(int); int g() { C<P (*)(int)> c{six}; return c.run(2); }',
    'template <class F> struct C { F f[2]; int run(int k) { return f[1](k); } }; int five(int); int g() { '
    'C<int (*)(int)> c{{five, five}}; return c.run(2); }',
    'template <class F> struct C { static F *f; static int run(int k) { return f(k); } }; int five(int); '
    'template <class F> F *C<F>::f = five; int g() { return C<int(int)>::run(2); }',
    'template <class T, class U> struct Tup { T t; U u; Tup(T a, U b) : t(a), u(b) {} }; template <class '
    'T> struct V { T a[3]; int n = 0; }; template <class F> const Tup<V<int>, bool> q(F f, int k) { V<int> '
    'v; if (f(k)) v.n = 1; return Tup<V<int>, bool>(v, true); } template <class T, int E> Tup<V<T>, bool> '
    'obj(int s) { const auto [n, e] = q([](int k) { return k == E; }, 3); V<T> r; r.n = n.n; return Tup(r, '
    'e); } int g() { return obj<long, 3>(2).t.n; }',
    'template <class T, class U> struct Tup { T t; U u; Tup(T a, U b) : t(a), u(b) {} }; template <class '
    'T> struct V { T a[3]; int n = 0; }; template <class F> const Tup<V<int>, bool> q(F f, int k) { V<int> '
    'v; if (f(k)) v.n = 1; return Tup<V<int>, bool>(v, true); } template <class T, int E> Tup<V<T>, bool> '
    'obj(int s) { const auto [n, e] = q([](int k) { return k == E; }, 3); V<T> r; r.n = n.n; return {r, '
    'e}; } int g() { return obj<long, 3>(2).t.n; }',
    'template <class T, class U> struct Tup { T t; U u; Tup(T a, U b) : t(a), u(b) {} }; int g(int a) { '
    'auto f = [a](int b) { return Tup(a, b); }; return f(1).t; }',
    'template <class T, class U> struct Tup { T t; U u; Tup(T a, U b) : t(a), u(b) {} }; template <class '
    'T> auto h(T a) { auto f = [a](int b) { return Tup(a, b); }; return f(1).t; } int g() { return h(2); }',
    'template <class T, class U> struct Tup { T t; U u; Tup(T a, U b) : t(a), u(b) {} }; int h(Tup<int, '
    'int (*)(int)> t) { return t.u(t.t); } int g() { return Tup(3, [](int a) { return a; }).t; }',
    'template <class T, class U> struct Tup { T t; U u; Tup(T a, U b) : t(a), u(b) {} }; int g() { Tup '
    't(3, [](int a) { return a; }); return t.u(t.t); }',
    'template <class T, class U> struct Tup { T t; U u; Tup(T a, U b) : t(a), u(b) {} }; int g() { Tup '
    't{3, [](int a) { return a; }}; auto u = Tup{4, [](int a) { return a; }}; return t.u(t.t) + u.u(u.t); }',
    'template <class T, class U> struct Tup { T t; U u; Tup(T a, U b) : t(a), u(b) {} }; template <class '
    'T, int E> auto obj(int s) { auto r = [](int k) { return k == E; }(3); return Tup(r, s); } int g() { '
    'return obj<long, 3>(2).t; }',
    'template <class T, class U> struct Tup { T t; U u; Tup(T a, U b) : t(a), u(b) {} }; template <int E> '
    'auto obj(int s) { auto r = [](int k) { return k == E; }(3); return Tup(r, s); } struct S { static '
    'auto k() { return obj<3>(4); } }; int g() { return S::k().u; }',
    'struct Args { int a; }; struct B { B(const char *t, int r = 1) : k(r) {} B(Args) = delete; int k; }; '
    'struct I : B { using B::B; I() : B("a") {} }; struct F { virtual ~F() {} }; template <class D> struct '
    'Br : F, I { explicit Br(Args a) { if (a.a) return; } }; struct E : Br<E> { E(Args a) : Br(a) {} }; '
    'int g() { return E(Args{1}).k; }',
    'struct B { B(const char *t = nullptr, int r = 1) : k(r) {} int k; }; struct I : B { using B::B; }; '
    'struct Br : I { Br(int) { } }; int g() { return Br(1).k; }',
    'struct B { explicit B(const char *t = nullptr, int r = 1) : k(r) {} int k; }; struct I : B { using '
    'B::B; }; int g() { I i; I j("a"); return i.k; }',
    'template <class C> struct B { explicit B(const char *t = nullptr, int r = 1) : k(r) {} int k; }; '
    'struct U : B<U> { using B::B; virtual void f() = 0; }; struct I : U { using U::U; void f() final {} '
    '}; struct K : I { K(int) {} }; int g() { return K(1).k; }',
    '#include <optional>\n'
    'template <class A> struct nh { std::optional<A> a; bool e() const { return !a; } A get() const { '
    'return *a; } }; int g() { nh<int> n; return n.e(); }',
    '#include <optional>\n'
    '#include <memory>\n'
    'template <class A> struct nh { std::optional<A> a; bool e() const noexcept { return !a; } A get() '
    'const { return *a; } }; int g() { nh<std::allocator<int>> n; return n.e(); }',
    '#include <optional>\n'
    'struct E {}; int g() { std::optional<E> n; const std::optional<E> m; return !n + !m; }',
    'struct B { B(int a, int b = 2) : k(a + b) {} int k; }; struct I : B { using B::B; I(int a) : B(a, 5) '
    '{} }; int g() { return I(1).k; }',
    'struct B { B(int a, int b = 2) : k(a + b) {} int k; }; struct I : B { using B::B; I(long a) : B(a, 5) '
    '{} }; int g() { return I(1).k; }',
    'struct B { template <class T> B(T a, int b = 2) : k(a + b) {} int k; }; struct I : B { using B::B; '
    'template <class T> I(T a) : B(a, 5) {} }; int g() { return I(1).k; }',
    'struct A { A(int a, int = 1) : k(a) {} int k; }; struct B : A { using A::A; B(int a, long = 2) : A(a) '
    '{} }; struct I : B { using B::B; I(int a, char = 0) : B(a, 5L) {} }; int g() { return I(1).k; }',
    'struct A { A(int a, int = 1) : k(a) {} int k; }; struct B : A { using A::A; B(int a, long = 2) : A(a) '
    '{} }; struct I : B { using B::B; }; int g() { return I(1).k; }',
    'struct uint128 { long a; explicit operator bool() const { return a; } }; inline bool '
    'operator!(uint128 v) { return !v.a; } struct O { explicit operator bool() const { return true; } }; '
    'int g() { O o; const O p{}; return !o + !p; }',
    'namespace n { struct uint128 { long a; }; inline bool operator!(uint128 v) { return !v.a; } struct O '
    '{ explicit operator bool() const { return true; } }; } int g() { n::O o; const n::O p{}; return !o + !p; }',
    '#include <optional>\n'
    'namespace n { struct uint128 { long a; }; inline bool operator!(uint128 v) { return !v.a; } struct O '
    '{ int k; }; template <class T> bool e(const std::optional<T> &p) { return !p; } } int g() { '
    'std::optional<n::O> o; return !o + n::e(o); }',
    'namespace n { struct uint128 { long a; }; inline bool operator!(uint128 v) { return !v.a; } struct O '
    '{ operator int() const { return 1; } }; } int g() { n::O o; const n::O p{}; return !o + !p; }',
    'namespace n { struct V { V(long); }; inline V operator-(V v) { return v; } struct O { operator int() '
    'const { return 1; } }; } int g() { n::O o; const n::O p{}; return -o; }',
    'namespace n { struct uint128 { long a; uint128(int); }; inline bool operator!(uint128 v) { return '
    '!v.a; } struct O { explicit operator bool() const { return true; } }; } int g() { n::O o; return !o; }',
)
INVALID = (
    ('namespace n { struct V { V(long); }; inline V operator-(V v) { return v; } struct O { }; } int g() { '
     'n::O o; return -o; }',
     'cpp.no-viable-overload'),
)
GAPS = (
    ('template <class T> struct Tup { T t; Tup(T a) : t(a) {} }; int g() { Tup t = [](int a) { return a; '
     '}; Tup *u = new Tup([](int a) { return a; }); return t.t(3) + u->t(1); }',
     'cpp.unsupported.class-templates'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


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
