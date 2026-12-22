"""Temporary objects of classes with a destructor, and implicit conversions to them.

N4659 [class.temporary]/4,6, [over.match.copy], [over.ics.rank]/2. A temporary
is constructed where the expression needs it. It is destroyed when the
full-expression ends, in the reverse order, and only if it was constructed. A
`const` reference that it initializes keeps it for its whole block. GAPS are
valid C++17 that is not implemented; INVALID must be rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

RECORDED = '''
static int events[99], count, live;
static void note(int x) { events[count++] = x; }
struct S {
    int v;
    S(int x) : v(x) { note(x); live++; }
    S(const S &o) : v(o.v + 100) { note(1000); live++; }
    ~S() { note(-v); live--; }
    int get() const { return v; }
    int plus(const S &o) const { return v * 10 + o.v; }
    S &add(int a) { v += a; return *this; }
    const S &self() const { return *this; }
    const int &ref() const { return v; }
};
static S make(int a) { return S(a); }
static int value(const S &s) { return s.v; }
static bool logged(const int *expected, int n) {
    bool same = n == count && !live;
    for (int i = 0; i < n && same; ++i) same = events[i] == expected[i];
    count = 0;
    return same;
}
'''
PLAIN = 'struct S{int v;S(int x):v(x){}S(const S&o):v(o.v+100){}~S(){v=0;}int get()const{return v;}};'

PROGRAMS = (
    ('destruction-order', 0, RECORDED + '''
static S sum(const S &a, const S &b) { return S(a.v + b.v); }
static int three(const S &a, int b, const S &c) { return a.v * 100 + b * 10 + c.v; }
int cpp_test_entry() {
    if (three(sum(S(1), S(2)), 4, sum(sum(S(1), S(1)), S(3))) != 345) return 1;
    int nested[] = {1, 2, 3, 1, 1, 2, 3, 5, -5, -3, -2, -1, -1, -3, -2, -1};
    if (!logged(nested, 16)) return 2;
    if (S(5).add(2).add(3).get() != 10) return 3;
    int changed[] = {5, -10};
    if (!logged(changed, 2)) return 4;
    if (S(1).get() + S(2).plus(S(3)) * S(4).get() != 93) return 5;
    int operators[] = {1, 2, 3, 4, -4, -3, -2, -1};
    if (!logged(operators, 8)) return 6;
    S(7);
    make(8);
    (void)S(9).get();
    int discarded[] = {7, -7, 8, -8, 9, -9};
    return logged(discarded, 6) ? 0 : 7;
}
'''),
    ('operands-that-are-not-evaluated', 0, RECORDED + '''
int cpp_test_entry() {
    int a = 1, b = 0;
    bool all = S(1).get() && (S(0).get() || S(2).get()) && S(3).get();
    int kept[] = {1, 0, 2, 3, -3, -2, 0, -1};
    if (!all || !logged(kept, 8)) return 1;
    int r = (a || value(S(1))) + (b || value(S(2))) + ((a && b) || (value(S(3)) && value(S(0))));
    int some[] = {2, 3, 0, 0, -3, -2};
    if (r != 2 || !logged(some, 6)) return 2;
    r = a ? b ? value(S(1)) : value(S(7)) : value(S(9));
    int nested[] = {7, -7};
    if (r != 7 || !logged(nested, 2)) return 3;
    r = (a ? S(5).get() : 0) + (b ? S(6).get() : 1);
    int branches[] = {5, -5};
    return r == 6 && logged(branches, 2) ? 0 : 4;
}
'''),
    ('statements-end-their-temporaries', 0, RECORDED + '''
static void nothing(int a) { S local(1); if (a) return (void)S(a).get(); note(50); }
static int &same(int &x, const S &) { return x; }
static int &reference(int &x) { S local(2); return same(x, S(1)); }
static int result() { S local(2); return S(local.v + 3).get() + live; }
int cpp_test_entry() {
    for (int i = value(S(1)) - 1; i < S(2).get(); i += S(1).get()) note(90 + i);
    int loop[] = {1, -1, 2, -2, 90, 1, -1, 2, -2, 91, 1, -1, 2, -2};
    if (!logged(loop, 14)) return 1;
    int n = 0;
    for (S s(3); n < value(S(4)); n += value(S(2))) if (live != 1) return 2;
    while (value(S(n)) > 0) { n--; if (n == 2) break; }
    do n--; while (value(S(n)));
    if (live || n) return 3;
    count = 0;
    if (S(4).get() == 4 && live == 1) note(60); else return 4;
    switch (S(5).get()) { case 5: note(61); break; default: return 5; }
    int conditions[] = {4, -4, 60, 5, -5, 61};
    if (!logged(conditions, 6)) return 6;
    nothing(3); nothing(0);
    int returns[] = {1, 3, -3, -1, 1, 50, -1};
    if (!logged(returns, 7)) return 7;
    int z = 1;
    reference(z) = 7;
    if (z != 7 || live) return 8;
    count = 0;
    return result() == 7 && !live && events[2] == -5 ? 0 : 9;
}
'''),
    ('references-keep-a-temporary', 0, RECORDED + '''
int cpp_test_entry() {
    {
        const S &a = make(5), &b = S(6);
        const S &c = 7;
        if (live != 3 || a.v + b.v + c.v != 18) return 1;
        for (const S &d = make(1); live == 4; live--) note(80);
        live++;
    }
    int order[] = {5, 6, 7, 1, 80, -1, -7, -6, -5};
    return logged(order, 9) ? 0 : 2;
}
'''),
    ('conversions-to-a-class', 0, PLAIN + '''
struct P { int a; P(int x) : a(x) {} };
struct B { int b; B(const P &p) : b(p.a + 1) {} ~B() {} };
struct Text { int n; Text(const char *s) : n(0) { while (s[n]) ++n; } Text(int x, int y = 3) : n(x + y) {} ~Text() {} };
static int first(const S &) { return 1; }
static int first(long) { return 2; }
static int second(const S &, int) { return 1; }
static int second(const S &, long) { return 2; }
static int by_value(P p) { return p.a; }
static int based(const B &b) { return b.b; }
static int length(const Text &a, const Text &b) { return a.n * 10 + b.n; }
static S converted(int a) { if (a) return a + 1; return 9; }
int cpp_test_entry() {
    if (first(5) != 2 || first(S(5)) != 1 || second(5, 5L) != 2) return 1;
    if (by_value(4) != 4 || based(P(5)) != 6) return 2;
    if (length("abc", 1) != 34) return 3;
    B direct(5), copied = P(6);
    if (direct.b != 6 || copied.b != 7) return 4;
    S a = 5, b = a, c = converted(3), d(converted(0));
    return a.v == 5 && b.v == 105 && c.v == 4 && d.v == 9 ? 0 : 5;
}
'''),
    ('operators-and-assignments', 0, '''
struct S {
    int v;
    S(int x) : v(x) {}
    S(const S &o) : v(o.v + 100) {}
    ~S() { v = 0; }
    S &operator=(const S &o) { v = o.v + 1000; return *this; }
    S &operator+=(const S &o) { v += o.v; return *this; }
    int operator[](int i) const { return v + i; }
    bool operator<(const S &o) const { return v < o.v; }
};
static bool operator==(const S &a, const S &b) { return a.v == b.v; }
static S operator+(const S &a, const S &b) { return S(a.v + b.v); }
static S make(int a) { return S(a); }
int cpp_test_entry() {
    S a(1);
    a = S(2);
    if (a.v != 1002) return 1;
    a = make(3);
    if (a.v != 1003) return 2;
    a += make(4);
    a += 6;
    if (a.v != 1013) return 3;
    a = a + S(1) + 2;
    if (a.v != 2016) return 4;
    a = 7;
    if (a.v != 1007) return 6;
    if (!(make(3) == S(3)) || !(make(1) < S(2)) || S(4)[5] != 9) return 5;
    return (S(1) + S(2)).v - 3;
}
'''),
    ('implicit-assignment', 0, PLAIN + '''
static S make(int a) { return S(a); }
static int value(const S &s) { return s.v; }
int cpp_test_entry() {
    S a(1), b(2);
    a = b;
    if (a.v != 2) return 1;
    a = 5;
    if (a.v != 5) return 2;
    if ((a = make(6)).v != 6 || value(a = S(7)) != 7) return 3;
    (a = b).v = 8;
    S &r = (b = a), *p = &a;
    if (&r != &b || r.v != 8) return 4;
    const S c(3);
    *p = c;
    return a.v - 3;
}
'''),
    ('results-that-refer-to-the-object', 0, PLAIN + '''
struct R { const S *s; R(const S &x) : s(&x) {} ~R() {} int get() const { return s->v; } };
struct Q { const int *i; Q(const int &x) : i(&x) {} ~Q() {} int get() const { return *i; } };
struct D : S { int w; D(int x) : S(x), w(x + 1) {} ~D() {} };
static const S &same(const S &s) { return s; }
static D derived(int x) { return D(x); }
static R wrap(const S &s) { return R(s); }
static Q wrapped(const int &x) { return Q(x); }
int cpp_test_entry() {
    if (same(S(5)).v != 5 || same(same(6)).get() != 6) return 1;
    if (R(S(5)).get() != 5 || wrap(S(6)).get() != 6) return 2;
    if (Q(7).get() * 10 + wrapped(8).get() != 78) return 3;
    const S &base = derived(4);
    if (base.v != 4 || same(derived(5)).v != 5 || D(6).get() != 6 || derived(7).w != 8) return 4;
    return Q(1).get() + wrapped(2).get() * 10 - 21;
}
'''),
    ('types-of-temporaries', 0, PLAIN + '''
static S make(int);
int cpp_test_entry() {
    int size = sizeof(make(3)) + sizeof(S(1).get()) + sizeof(S(3));
    decltype(S(1).get()) n = 4;
    decltype(make(1)) s(3);
    auto a = S(6);
    auto b = a;
    return size == 12 && n == 4 && s.v == 3 && a.v == 6 && b.v == 106 ? 0 : 1;
}
'''),
    ('list-initialized', 0, '''
struct S {
    int v;
    S() : v(1) {}
    S(int a, int b) : v(a * b) {}
    S(const S &o) : v(o.v + 100) {}
    ~S() { v = 0; }
    int get() const { return v; }
};
template<class T> struct H {
    T t;
    H(T x) : t(x) {}
    H(const H &o) : t(o.t) {}
    ~H() {}
};
static int value(const S &s) { return s.v; }
static S make() { return S{3, 4}; }
int cpp_test_entry() {
    if (H<int>(5).t != 5 || H<char>{'a'}.t != 'a') return 1;
    return value(S()) * 100 + value(S{}) * 10 + value(S{2, 3}) + S{4, 5}.get() + make().get() - 148;
}
'''),
)

INVALID = [
    ('struct S{int v;explicit S(int x):v(x){}~S(){}};int g(const S&);int main(){return g(5);}', 'cpp.no-viable-overload'),
    ('struct S{S(int);~S();};struct T{T(int);~T();};int f(const S&);int f(const T&);int main(){return f(5);}', 'cpp.ambiguous-overload'),
    ('struct S{S(int);S(int,int=3);~S();};int g(const S&);int main(){return g(1);}', 'cpp.ambiguous-overload'),
    ('struct P{P(int);};struct B{B(const P&);~B();};int g(const B&);int main(){return g(5);}', 'cpp.no-viable-overload'),
    ('struct P{P(int);};struct B{B(const P&);~B();};int main(){B x=5;return 0;}', 'cpp.no-viable-overload'),
    ('struct S{S(int);~S();};int g(S&);int main(){return g(S(1));}', 'cpp.no-viable-overload'),
    ('struct S{int v;S(int);~S();};int main(){S(5).v=3;return 0;}', 'cpp.not-lvalue'),
    ('struct S{int v;S(int);~S();};void f(int&);int main(){f(S(5).v);return 0;}', 'cpp.no-viable-overload'),
    ('struct S{S(int);~S();};int main(){S*p=&S(1);return 0;}', 'cpp.unsupported.class-result-context'),
    ('struct S{S(int);private:~S();};int g(const S&);int main(){return g(S(1));}', 'cpp.member-access'),
    ('struct S{S(int);~S()=delete;};int g(const S&);int main(){return g(1);}', 'cpp.invalid-destructor'),
    ('struct M{M&operator=(const M&)=delete;};struct H{M m;H(int);~H();};void f(H&a,H&b){a=b;}', 'cpp.unsupported.class-assignment'),
    ('struct H{const int k;H(int);~H();};H f(){return H(1);}void g(H&a){a=H(2);}', 'cpp.unsupported.class-assignment'),
    ('struct S{S(int);explicit S(const S&);~S();};int main(){S a(1);S b=a;return 0;}', 'cpp.no-viable-overload'),
]
GAPS = [
    (PLAIN + 'static S f(int a){return a?S(1):S(2);}', 'cpp.unsupported.class-result-context'),
    (PLAIN + 'static int f(const S&s=S(3)){return s.v;}', 'cpp.unsupported.default-argument-context'),
    (PLAIN + 'int x=S(4).get();', 'cpp.unsupported.class-temporaries'),
    (PLAIN + 'struct U{int a;U(int x):a(S(x).get()+1){}};', 'cpp.unsupported.class-temporaries'),
    (PLAIN + 'struct M{int v;M&operator=(const M&o){v=o.v;return *this;}};struct H{M m;H(){}~H(){}};void f(H&a,H&b){a=b;}', 'cpp.unsupported.class-assignment'),
    (PLAIN + 'struct W{int v;W(int x):v(x){}W&operator=(const char*){return *this;}};void f(W&a){a=5;}', 'cpp.unsupported.class-assignment'),
    (PLAIN + 'struct A{S s;};int f(const A&);int g(){return f(A{1});}', 'cpp.unsupported.class-initialization'),
]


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


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
