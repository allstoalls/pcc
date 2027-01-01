"""Implicit and explicit conversion functions to scalar types, references and classes.

N4659 [class.conv.fct], [over.match.funcs]/4-5, [over.match.conv], [over.match.copy], [over.match.ctor],
[over.best.ics], [conv]/4-6. A class object converts in initializers, arguments, results, assignments, conditions,
constant expressions and as an operand of a built-in operator. GAPS are valid
C++17 that is not implemented. INVALID must be rejected by both compilers.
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
    ('unary-member-before-conversion-template', 42, '''
struct Parent { int operator~() const { return 40; } };
struct Number : Parent {
    template<class T> operator T() const { return T(1); }
};
struct Fallback {
    int operator~() & { return 99; }
    operator int() const { return -3; }
};
int cpp_test_entry() { return ~Number{} + ~Fallback{}; }
'''),
    ('nullptr-conversions', 42, '''
#include <cstddef>
template<class T> struct Held {
    T value;
    operator T &() { return value; }
    operator T &&() && { return static_cast<T &&>(value); }
};
struct Nil { operator std::nullptr_t() const { return nullptr; } };
int cpp_test_entry() {
    using Null = std::nullptr_t;
    Held<Null> holder{nullptr};
    Null &ref = holder;
    if (&ref != &holder.value) return 1;
    Null &&moved = static_cast<Held<Null> &&>(holder).operator Null &&();
    if (&moved != &holder.value) return 2;
    Nil nil;
    int *ptr = nil;
    return ptr == nullptr ? 42 : 3;
}
'''),
    ('qualified-conversions', 42, '''
struct Box {
    int value;
    operator int() & { return 2; }
    operator int() && noexcept;
};
Box::operator int() && noexcept { return value; }
template<class T> struct Held {
    T value;
    operator T &&() && { return static_cast<T &&>(value); }
};
int take(int n) { return n; }
int cpp_test_entry() {
    Box b{40};
    if (b.operator int() != 2 || static_cast<Box &&>(b).operator int() != 40) return 1;
    Held<int> holder{42};
    if (static_cast<Held<int> &&>(holder).operator int &&() != 42) return 2;
    return take(b) + take(static_cast<Box &&>(b));
}
'''),
    ('initialization-and-arguments', 108, '''
struct S { int v; operator int() const { return v; } };
struct D { double v; operator double() const { return v; } };

int twice(int x) { return x * 2; }
long third(int a, double b, const long &c) { return a + (long)(b * 2) + c; }
int returned(S s) { return s; }
int cpp_test_entry() {
    S s{7}; D d{1.5};
    int a = s; long b = s; double c = s; const int e(s); int f{s}; bool g = s; const double &h = d;
    int list[3] = {s, 2, s}; struct { int x; double y; } pair = {s, d};
    int *n = new int(s); a += *n; delete n;
    return a + b + (int)c + e + f + g + (int)(h * 2) + list[0] + list[2] + pair.x + (int)(pair.y * 2)
         + twice(s) + third(s, d, s) + returned(s);
}
'''),
    ('operators', 7742, '''
struct S { int v; operator int() const { return v; } };
struct D { double v; operator double() const { return v; } };

int cpp_test_entry() {
    S s{7}, t{3}; D d{2.5}; int total = 0, list[8] = {1, 2, 3, 4, 5, 6, 7, 8};
    total += (s + 1) + (2 - s) + s * t + s / t + s % t + (s & t) + (s | 8) + (s ^ t) + (s << 1);
    total += (s < t) + (s == 7) * 2 + (8 >= s) * 4 + (s != t) * 8 + -s + +s + ~s + !s;
    total += (int)(s + d) + (int)(d * 4) + (int)-d + list[t] + s[list - 5] + *(list + t);
    int *p = list; p += t; total += *p; p -= t; total += (int)(p - list);
    total += s; total -= t; total *= t; total <<= S{1}; total |= S{1};
    if (s) total++; while (S{0}) total = 0; for (int i = 0; i < t; i++) total++;
    switch (s) { case 7: total += 100; break; default: total = 0; }
    return total + (s ? 1000 : 0) + (s && t ? 2000 : 0) + (S{0} || t ? 4000 : 0) + (total ? s : 5);
}
'''),
    ('temporaries', 92508621, '''
int log_ = 0;
struct S {
    int v;
    S(int a) : v(a) {}
    S(const S &o) : v(o.v + 1) {}
    ~S() { log_ = log_ * 3 % 1009 + v; }
    operator int() const { log_ = log_ * 7 % 1009 + v; return v; }
};
S make(int a) { return S(a); }
double half(const double &a) { return a / 2; }
int cpp_test_entry() {
    int x = make(3) + make(4); int y = make(5); y += make(1);
    if (make(1)) x++;
    const int &r = make(2); int list[4] = {1, 2, 3, 4};
    return x * 1000 + y * 100 + r * 10 + list[make(2)] + -make(6) + (int)half(make(9)) + log_ * 100000;
}
'''),
    ('choice', 11358, '''
struct B { int v; operator int() const { return v; } };
struct Derived : B { Derived(int a) { v = a; } };
struct Hiding : B { operator long() const { return 90; } };
struct Const { operator int() { return 1; } operator int() const { return 2; } };
struct Buffer { int d[3]; operator int *() { return d; } operator const int *() const { return d; } };
int sum(const int *p) { return p[0] + p[1] + p[2]; }
int pick(double) { return 1; }
int pick(const char *) { return 2; }
enum class E { A, B };
struct Choice { operator E() const { return E::B; } };
int cpp_test_entry() {
    Derived d(4); Hiding h; h.v = 5; Const m; const Const c;
    Buffer b = {{1, 2, 3}}; const Buffer k = {{4, 5, 6}};
    b[1] = 7; *b = 9; long l = h; int i = h; Choice e; E chosen = e;
    int total = d + i + (int)l + m * 10 + c * 100 + sum(b) + sum(k) + b[1] + k[2] + pick(d) * 1000;
    switch (e) { case E::B: total += 10000; break; case E::A: break; }
    return total + (chosen == E::B) + (e == E::B);
}
'''),
    ('definitions', 423, '''
namespace N {
struct S {
    typedef int Value;
    int v;
    operator Value() const;
    explicit operator const char *() const noexcept;
    struct Inner { operator double(); };
};
S::operator Value() const { return v; }
S::operator const char *() const noexcept { return v ? "true" : "false"; }
}
N::S::Inner::operator double() { return 2.5; }
template <class T> struct Optional {
    T value; bool present;
    explicit operator bool() const { return present; }
    operator T() const { return value; }
};
template <class T> T get(const Optional<T> &o) { return o; }
int cpp_test_entry() {
    N::S s{6}; N::S::Inner t; double d = t;
    Optional<long> o{40, true}; Optional<double> p{2.5, false};
    return s + (int)(d * 100) + static_cast<const char *>(s)[0] + (int)get(o) + (int)(get(p) * 4) + (o ? 1 : 0)
         + (p ? 1 : 0);
}
'''),
    ('constants', 6442, '''
#include <type_traits>
struct Three { constexpr operator int() const { return 3; } };
struct True { constexpr operator bool() const noexcept { return true; } };
template <int N> int number() { return N; }
template <bool B> int truth() { return B ? 1 : 2; }
enum { ENUMERATOR = Three{} };
const long global = Three{};
struct M { int a = Three{}; static constexpr int k = Three{}; };
int defaulted(int a = Three{}) { return a; }
constexpr int returned(Three t) { return t; }
int tagged(std::true_type) { return 1; }
int tagged(std::false_type) { return 2; }
int cpp_test_entry() {
    int list[Three{}] = {1, 2, 3}; constexpr int y = Three{}; static int n = Three{}; M m;
    static_assert(True{}, ""); static_assert(-Three{} == -3 && returned(Three{}) == 3, "");
    if constexpr (True{}) n++;
    switch (list[2]) { case Three{}: n += 10; }
    bool same = std::is_same<int, int>{}; std::integral_constant<int, 5> five;
    return (int)sizeof(list) + number<Three{}>() + truth<True{}>() + ENUMERATOR + (int)global + m.a + M::k + defaulted()
         + y + n * 100 + same + tagged(std::is_same<int, long>{}) + five + five() * 1000;
}
'''),
    ('variable-templates', 10123, '''
#include <type_traits>
template <class T> int first(T a) { return std::is_same<T, int>::value * 2 + std::is_same_v<T, int>; }
template <class T, class U> int second(T a, U b) { if constexpr (std::is_same_v<T, U>) return 1; return 0; }
template <class T> int third(T a) { if constexpr (std::is_integral_v<T>) return 1; else return 0; }
int cpp_test_entry() {
    return first(1) + first(1L) * 10 + second(1, 2) * 100 + second(1, 2L) * 1000 + third('a') * 10000 + third(1.5)
         + std::is_same_v<int, int> * 20;
}
'''),
    ('class-operators', 10199, '''
struct S { int v; operator int() const { return v; } bool operator==(const S &) const { return false; } };
struct T {
    int v;
    T(int a) : v(a) {}
    T &operator+=(int k) { v += k; return *this; }
    T &operator=(int k) { v = k; return *this; }
    int operator[](int i) const { return v * i; }
    int operator()(int a, double b) const { return a * (int)b; }
};
int cpp_test_entry() {
    S s{3}; T t(1); t += s; int first = t.v; t = s; T direct(s); unsigned char c = 250; c += s; double d = 1.5; d *= s;
    return first + t.v * 10 + t[s] * 100 + t(s, s) * 1000 + direct.v + (s == s) + (s == 3) * 5 + (s != 3) + c + (int)d;
}
'''),
    ('class-destinations', 333333, '''
struct T { int v; };
struct U { int v; U() : v(9) {} U(int x) : v(x) {} };
struct S { int x; operator T() const { return {x}; } operator U() const { return U(x); } };
struct M { T t; U u; M(const S &s) : t(s), u(s) {} };
int copied(T t) { return t.v; }
int bound(const U &u) { return u.v; }
T returned(S s) { return s; }
int cpp_test_entry() {
    S s{3}; T t = s, direct(s), listed = static_cast<T>(s), assigned{0}; U u = s, w; assigned = s; w = s; M m(s);
    return copied(s) + bound(s) * 10 + returned(s).v * 100 + (t.v + direct.v - listed.v) * 1000
         + (assigned.v + u.v - w.v) * 10000 + m.t.v * m.u.v / 3 * 100000;
}
'''),
    ('nontrivial-class-destinations', 33333, '''
int live = 0, copies = 0;
struct T {
    int v;
    T(int x) : v(x) { live++; }
    T(const T &o) : v(o.v) { live++; copies++; }
    T &operator=(const T &o) { v = o.v; return *this; }
    ~T() { live--; }
};
struct S { int x; operator T() const { return T(x); } };
struct M { T t; M(const S &s) : t(s) {} };
T returned(S s) { return s; }
int bound(const T &t) { return t.v; }
int run() {
    S s{3}; T t = s, direct(s), assigned(1); assigned = s; const T &kept = s; M m(s); T *made = new T(s); int heap = made->v;
    delete made;
    return t.v + direct.v * 10 + assigned.v * 100 + (kept.v + m.t.v - heap) * 1000 + (returned(s).v + bound(s) - 3) * 10000;
}
int cpp_test_entry() { int r = run(); return live || copies ? -1 : r; }
'''),
    ('constructor-or-conversion-function', 21, '''
struct S; struct R;
struct T { int v; T() : v(0) {} T(const S &) : v(2) {} T(const R &) : v(2) {} };
struct S { operator T() const { T t; t.v = 1; return t; } };
struct R { operator T() { T t; t.v = 1; return t; } };
int cpp_test_entry() { S s; R r; T direct(s), copied = r; return direct.v * 10 + copied.v; }
'''),
    ('class-overloads', 121, '''
struct A { int v; }; struct B { int v; };
struct S { operator A() const { return A{1}; } operator int() const { return 7; } };
struct E { explicit operator A() const { return A{2}; } };
struct Empty {};
struct N { operator Empty() const { return Empty(); } };
int f(A a) { return a.v; }
int f(B) { return 50; }
int g(Empty) { return 1; }
int cpp_test_entry() { E e; A a(e); return f(S()) + a.v * 10 + g(N()) * 100; }
'''),
    ('references', 5536, '''
struct T { int v; T(int x) : v(x) {} };
struct S {
    T t; int n;
    operator const T &() const { return t; }
    operator int &() { return n; }
};
int f(T t) { return t.v; }
int g(const T &t) { return t.v; }
int twice(int x) { return 2 * x; }
int cpp_test_entry() {
    S s{T(5), 7}; T t = s; int a = s; const T &r = s; s.t.v++;
    return t.v * 1000 + (f(s) - 1) * 100 + twice(s) + a + (s + 1) + r.v - g(s) + (r.v == s.t.v) * 7;
}
'''),
    ('returned-value', 3455, r'''
struct C { int v; C(int a) : v(a) {} C(const C &) = delete; operator int() const { return v; } }; int f(C *p) { return *p; } struct D { int v; operator int() const { return v; } }; int g(D *p) { return *p; } template <class T> struct A { T v; A(T a) : v(a) {} A(const A &) = delete; operator T() const { return v; } }; int h(A<int> *p) { return *p; } long k(A<int> &p) { return p; }
int cpp_test_entry() { C c(3); D d{4}; A<int> a(5); return f(&c) * 1000 + g(&d) * 100 + h(&a) * 10 + int(k(a)); }
'''),
    ('first-use-completes', 1155641, r'''
template <class T> struct A { T v; operator T() const { return v; } bool operator!() const { return v == 0; } }; int two(int v) { return v * 2; } bool yes(A<int> &p) { return p ? true : false; } int inits(A<long> *p) { int v = *p; long w(*p); return v + int(w); } int args(A<short> *p) { return two(*p); } int sums(A<char> *p) { return *p + 1; } int assigned(A<unsigned> *p) { int v; v = *p; return v; } bool conds(A<bool> *p) { if (*p) return true; return false; } int sw(A<signed char> *p) { switch (*p) { case 4: return 1; default: return 0; } }
int cpp_test_entry() { A<int> a{1}; A<long> b{2}; A<short> c{3}; A<char> d{4}; A<unsigned> e{5}; A<bool> f{true}; A<signed char> g{4}; return yes(a) + inits(&b) * 10 + args(&c) * 100 + sums(&d) * 1000 + assigned(&e) * 10000 + conds(&f) * 100000 + sw(&g) * 1000000; }
'''),
)
S = 'struct S{int v;operator int()const{return v;}};'
INVALID = (
    ('struct T{operator int() && {return 1;}}; int f(T &t){return t;}', 'cpp.invalid-conversion'),
    ('struct T{operator int() & {return 1;}}; int f(T &t){return static_cast<T &&>(t);}', 'cpp.invalid-conversion'),
    ('struct S{explicit operator int()const{return 1;}};int f(S s){return s;}', 'cpp.invalid-conversion'),
    ('struct S{explicit operator int()const{return 1;}};int f(S s){return s+1;}', None),
    ('struct S{operator int(){return 1;}};int f(const S&s){return s;}', 'cpp.invalid-conversion'),
    ('struct S{operator int()const{return 1;}};bool*f(S s){return s;}', 'cpp.invalid-conversion'),
    ('struct S{operator double()const{return 1;}};int f(){S s;int x{s};return x;}', None),
    ('struct S{operator int()const{return 1;}operator long()const{return 1;}};double f(S s){return s;}',
     'cpp.ambiguous-conversion'),
    ('struct B{operator int()const{return 1;}operator long()const{return 1;}};double f(B b){return b+1.5;}', None),
    ('class S{operator int()const{return 1;}};int f(S s){return s;}', 'cpp.member-access'),
    ('struct S{operator int()const{return 1;}operator int()const{return 2;}};', 'cpp.redeclaration'),
    ('struct S{operator int(int)const{return 1;}};', 'cpp.invalid-conversion-function'),
    ('struct S{int v;};S::operator int()const{return v;}', 'cpp.no-matching-member'),
    ('struct S{int v;operator int()const;};S::operator int(){return v;}', 'cpp.no-matching-member'),
    ('struct S{operator int()const{return 3;}};int f(){int a[S{}];return 0;}', 'cpp.nonconstant-array-bound'),
    ('struct A{A(int){}};' + S + 'int g(A);int f(S s){return g(s);}', None),
    ('struct T{int v;};struct S{explicit operator T()const{return T{1};}};int f(S s){T t=s;return t.v;}', None),
    ('struct S;struct T{int v;T(){}T(const S&);};struct S{operator T()const{return T();}};void f(S s){T t=s;}',
     'cpp.ambiguous-overload'),
    ('struct A{};struct B{};struct S{operator A()const{return A();}operator B()const{return B();}};'
     'int g(A);int g(B);int f(S s){return g(s);}', 'cpp.ambiguous-overload'),
)
GAPS = (
    ('struct S{operator int()=delete;};', 'cpp.unsupported.classes'),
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


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_conversions_are_rejected(source, code):
    # An empty class can be a parameter only on these two targets, so the host
    # must not choose the target.
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        with pytest.raises(CppDiagnostic) as caught:
            CppParser(target).parse(source)
        if code is not None:
            assert caught.value.code == code


@pytest.mark.parametrize('source', [row[0] for row in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects(units(source), tmp_path)
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_conversions_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser().parse(source)
    if code is not None:
        assert caught.value.code == code
