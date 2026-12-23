"""Language forms that a library tuple is written with, executed and compared with a reference compiler.

N4659 [temp.deduct.call]/3,4, [temp.deduct.partial]/9, [dcl.ref]/6, [temp.variadic],
[over.ass], [over.match.copy], [dcl.fct]. GAPS are valid C++17 that is not implemented;
INVALID must be rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = {
    'deduction': r'''
static unsigned state = 7;
static void note(long value) { state = state * 31 + unsigned(value); }
static int digest() { return int(state % 1000003); }

#include <type_traits>
template <class T> struct Base { T b; };
template <class T, class U> struct Middle : Base<T> { U m; };
struct Leaf : Middle<int, char> { long l; };
template <class T> int from_base(const Base<T> &x) { return int(sizeof(T)) * 10 + int(x.b); }
template <class T> int from_pointer(Base<T> *x) { return int(x->b) + 1; }
template <class T, class U> int nearest(const Middle<T, U> &x) { return int(sizeof(U)) + int(x.m); }
template <class T> struct Holder { using type = T &; };
template <class T> int refers(typename Holder<T>::type x) { return x++; }
template <class T> struct Only { static_assert(std::is_same<const T &, int &>::value, ""); static int v() { return 1; } };
template <class T> int length(T &&t) { return sizeof(t) * 100 + sizeof(T); }
template <class T> typename std::decay<T>::type decayed(T &&t) { return t; }
template <class T> struct same { typedef T type; };
template <class T> T &&passed(typename same<T>::type &t) { return static_cast<T &&>(t); }
template <class T> int through(T &&t) { return length(passed<T>(t)); }
typedef int Three[3];
Three values = {1, 2, 3};
Three &whole() { return values; }
int (&again())[3] { return values; }
template <class T> int which(T &&) { return 1; }
template <class T> int which(T &) { return 2; }
template <class T> int which(const T &) { return 3; }
template <class T> int kind(T &&) { return 4; }
template <class T> int kind(const T &) { return 5; }
int cpp_test_entry() {
    Leaf leaf; leaf.b = 5; leaf.m = 'c'; leaf.l = 1;
    note(from_base(leaf)); note(from_pointer(&leaf)); note(nearest(leaf));
    int i = 3; note(refers<int>(i)); note(i); note(Only<int &>::v());
    note(length("abc")); note(length(values)); note(decayed("abc")[1]); note(through("ab"));
    whole()[1] = 7; note(again()[1]); note(sizeof(whole())); int(&r)[3] = whole(); note(r[1]);
    const int c = 1; note(which(i)); note(which(c)); note(which(3)); note(kind(i)); note(kind(c)); note(kind(3));
    return digest();
}
''',
    'packs': r'''
static unsigned state = 7;
static void note(long value) { state = state * 31 + unsigned(value); }
static int digest() { return int(state % 1000003); }

template <class... A> struct List { static constexpr int size = sizeof...(A); };
template <class... A, class... B> int lengths(List<A...>, List<B...>) { return sizeof...(A) * 10 + sizeof...(B); }
template <class... A, class... B> int sizes(List<A...>, B... b) { return (0 + ... + int(sizeof(A))) * 100 + (0 + ... + int(b)); }
template <class... T> struct Bag {
    static int sum(T... t) { return (0 + ... + int(t)); }
    template <class... U> int cast(U... u) { return sum(T(u)...); }
};
template <class T, class... Rest> struct Head { T first; Head(T t, Rest...) : first(t) {} };
template <int... I> struct Index {};
template <class... T, int... I> int weigh(Index<I...>, T... t) { return (0 + ... + (int(t) * I)); }
template <class T, T V> struct Constant { static constexpr T value = V; };
template <class T> struct Limit { using type = int; };
template <class T, typename Limit<T>::type N> int limited(T t) { return int(t) * N; }
int cpp_test_entry() {
    note(lengths(List<int, char>(), List<long>())); note(sizes(List<int, char>(), 1, 2L, 'a'));
    Bag<int, char> bag; note(bag.cast(3.7, 260));
    note(Head<int, char, long>(4, 'c', 5).first); note(weigh(Index<1, 10, 100>(), 3, 4L, 'a')); note(limited<char, 5>('a'));
    return digest();
}
''',
    'assignment': r'''
static unsigned state = 7;
static void note(long value) { state = state * 31 + unsigned(value); }
static int digest() { return int(state % 1000003); }

struct Any {
    int v;
    Any() : v(0) {}
    template <class T> Any &operator=(const T &t) { v = int(t) + 1000; return *this; }
};
struct Both {
    int v; Both(int x) : v(x) {}
    Both(const Both &o) : v(o.v) {}
    Both &operator=(const Both &o) { v = o.v + 1; return *this; }
    template <class T> Both &operator=(T &&t) { v = t.v + 100; return *this; }
};
template <class T> struct Box {
    T v; Box(T x) : v(x) {}
    template <class U> Box &operator=(const Box<U> &o) { v = T(o.v) + 10; return *this; }
};
template <class T> struct Ref { T &r; Ref(T &x) : r(x) {} Ref &operator=(int v) { r = v; return *this; } template <class U> const Ref &operator=(const Box<U> &o) { r = T(o.v); return *this; } };
int order[4], n; int mark(int i) { order[n++] = i; return i; }
template <class T> Ref<T> refer(T &x) { mark(1); return Ref<T>(x); }
Box<int> box(int v) { mark(2); return Box<int>(v); }
int cpp_test_entry() {
    Any any; any = 5; note(any.v); any = 'a'; note(any.v); Any other; other = any; note(other.v);
    Both a(1), b(2); const Both c(3); a = c; note(a.v); a = b; note(a.v); a = Both(5); note(a.v);
    Box<int> i(1); Box<long> l(2); i = l; note(i.v); l = l; note(l.v); i = Box<int>(4); note(i.v);
    int target = 0; (Ref<int>(target)) = 8; note(target); refer(target) = box(9); note(target); note(order[0]); note(order[1]);
    return digest();
}
''',
    'values': r'''
static unsigned state = 7;
static void note(long value) { state = state * 31 + unsigned(value); }
static int digest() { return int(state % 1000003); }

struct A { int a; A(int x) : a(x) {} };
struct B { long b; B(const A &o) : b(o.a) {} };
struct M { long b; M(A &&o) : b(o.a) { o.a = -1; } };
int by_value(B x) { return int(x.b); }
int moved(M x) { return int(x.b); }
template <class T> struct P { T a; long b; P(T x, long y) : a(x), b(y) {} template <class U> void set(U u) { a = u; } };
int taken(P<int>);
P<int> given();
struct Uses { P<int> twice(P<int>); };
struct R { const int &r; int extra; R(const int &x, int y) : r(x), extra(y) {} };
R refer(const int &x) { return R(x, 3); }
int read(R r) { return r.r * 10 + r.extra; }
int cpp_test_entry() {
    A a(3); note(by_value(a)); note(by_value(A(4))); note(moved(A(5)));
    note(taken(P<int>(1, 2))); note(taken({3, 4})); note(taken(given())); note(Uses().twice(given()).a);
    int i = 6; R r = refer(i); i = 7; note(read(r)); note(read(refer(i)));
    return digest();
}
int taken(P<int> p) { return p.a * 10 + int(p.b); }
P<int> given() { return {7, 8}; }
P<int> Uses::twice(P<int> p) { p.set(p.a * 2); return p; }
''',
}
EXPECTED = {'deduction': 593702, 'packs': 388922, 'assignment': 926625, 'values': 121460}
ADMITTED = (
    'template<class T> struct A { template<class U> struct R { typedef U type; }; }; int f();',
    'template<class T> struct D { template<class U> static U get(U u) { return u; } }; template<class T> int f(T) { return D<T>::template get<int>(1); } int g() { return f(1L); }',
    'template<class T> struct W; template<class T> typename W<T>::type f(T); int f(long); int g() { return f(1); }',
)
INVALID = (
    ('template<class T> struct B { }; struct D1 : B<int> {}; struct E {}; template<class T> int f(const B<T> &); int g() { return f(E()); }', 'cpp.no-viable-overload'),
    ('template<class... T, class... U> int f(T..., U... u); template<class... A> struct L {}; template<class... A> int g(L<A...>, L<A...>); int h() { return g(L<int>(), L<char>()); }', 'cpp.no-viable-overload'),
    ('int f(int &&); int g(int &); template<class T> int k(T &&t) { return f(t); } int h(int i) { return k(i); }', 'cpp.no-viable-overload'),
)
GAPS = (
    ('struct S { int &&r; };', 'cpp.unsupported.references'),
    ('struct S { template<class U> S &operator=(const U &) = delete; }; void f(S &a, const S &b) { a = b; }', 'cpp.unsupported.references'),
    ('struct L; int f(L); struct L { int x; };', 'cpp.unsupported.class-value-abi'),
)


def units(name, target):
    source = PROGRAMS[name]
    sources = (source,) if isinstance(source, str) else source
    return [(name + str(index) + '.cpp', preprocess_cpp(text, target_triple=target, source_name=name + '.cpp'))
            for index, text in enumerate(sources)]


@pytest.mark.parametrize('name', PROGRAMS)
def test_programs_compile_to_stable_linux_artifacts(owned_only, name):
    sources = units(name, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(sources).objects == compile_host_cpp(sources).objects


@pytest.mark.parametrize('name', PROGRAMS)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, tmp_path, monkeypatch):
    assert run_owned_cpp(units(name, TARGET), tmp_path, monkeypatch) == EXPECTED[name]


@pytest.mark.parametrize('name', PROGRAMS)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, tmp_path):
    source = PROGRAMS[name]
    sources = (source,) if isinstance(source, str) else source
    assert run_reference_cpp([(name + str(index) + '.cpp', text) for index, text in enumerate(sources)],
                             tmp_path) == EXPECTED[name]


def parse(source):
    return CppParser(target_triple=TARGET).parse(preprocess_cpp(source, target_triple=TARGET, source_name='unit.cpp'))


@pytest.mark.parametrize('source', ADMITTED)
def test_valid_programs_are_admitted(source):
    parse(source)


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, False) for source, _ in INVALID] + [(source, True) for source, _ in GAPS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects([('unit.cpp', source)], tmp_path)
    assert rejected is not valid, message
