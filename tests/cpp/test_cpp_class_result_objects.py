"""Named objects, copies and vectors that a function returns.

N4659 [stmt.return], [class.copy.elision]/1.1, [class.copy.ctor]/6,10. A
local object that every `return` names is built in the caller's object, so its
address stays the same and nothing is copied. Another object is copied before
the local objects are destroyed. GAPS are valid C++17 that is not implemented;
INVALID must be rejected by both compilers.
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
    ('move-base-from-derived-temporary', 42, '''
static int drops;
struct Base {
    int n;
    Base(int v) : n(v) {}
    Base(const Base &) = delete;
    Base(Base &&other) : n(other.n + 1) { other.n = 0; }
    ~Base() { ++drops; }
};
struct Child : Base {
    Child(int v) : Base(v) {}
    ~Child() { drops += n == 0 ? 10 : 100; }
};
static Base make() { return Child(30); }
int cpp_test_entry() {
    Base result = make();
    return result.n + drops;
}
'''),
    ('copy-base-from-derived-temporary', 29, '''
static int drops;
struct Base {
    int n;
    Base(int v) : n(v) {}
    Base(const Base &other) : n(other.n + 1) {}
    ~Base() { ++drops; }
};
struct Child : Base { Child() : Base(27) {} };
static Base make() { return Child(); }
int cpp_test_entry() { Base result = make(); return result.n + drops; }
'''),
    ('a-named-object-is-the-result', 55, '''
static int events[64], count;
static void note(int x) { events[count++] = x; }
struct S {
    int v; S *self;
    S(int x) : v(x), self(this) { note(x); }
    S(const S &o) : v(o.v), self(this) { note(-1000); }
    ~S() { note(-v); }
};
static S make(int k) {
    S before(1);
    S r(k);
    { S inner(2); if (k > 5) return r; }
    r.v += 1;
    S &alias = r; S *address = &r;
    alias.v++; address->v += sizeof(r) > sizeof(int);
    return r;
}
static S forwarded(int k) { S guard(3); return make(k); }
static S loops(int k) {
    S r(0);
    for (int i = 0; i < 4; ++i) { S step(i); if (i == k) return r; r.v += step.v; }
    switch (k) { case 8: r.v = 80; return r; default: r.v += 1; }
    return r;
}
int cpp_test_entry() {
    int sum = 0;
    {
        S a = make(4), b = make(6), c = forwarded(4);
        const S d = loops(3), e = loops(8), f = loops(9);
        make(9);
        if (a.self != &a || b.self != &b || c.self != &c || d.self != &d || e.self != &e) return 1;
        sum = a.v + b.v * 2 + c.v + d.v + e.v + f.v;
    }
    for (int i = 0; i < count; ++i) { if (events[i] == -1000) return 2; sum = (sum * 31 + events[i]) % 1009; }
    return (sum % 199 + 199) % 199;
}
'''),
    ('other-objects-are-copied', 43, '''
static int copies;
struct S { int v; S(int x) : v(x) {} S(const S &o) : v(o.v + 100) { ++copies; } ~S() { v = -1; } };
struct Plain { int a; long b; ~Plain() { a = 0; } };
struct Holder { S s; Holder() : s(8) {} ~Holder() {} };
static S reference(const S &p) { return p; }
static S element(const S *p, int i) { S guard(1); return p[i]; }
static S member() { Holder h; return h.s; }
static S either(int first) { S x(10); S y(20); if (first) return x; return y; }
static Plain plain(int first) { Plain r = {first, 2}; Plain q = {5, 3}; if (first) return r; return q; }
static const Plain one(int x) { Plain r = {x, 2}; r.b += x; return r; }
int cpp_test_entry() {
    S a(3);
    S b = reference(a), c = element(&a, 0), d = member(), e = either(1), f = either(0);
    const Plain p = one(3);
    Plain q = plain(1), r = plain(0);
    int left = b.v - 103 + c.v - 103 + d.v - 108 + e.v - 110 + f.v - 120;
    return left + copies + p.a + (int)p.b * 5 + q.a + (int)q.b + r.a + (int)r.b - 1;
}
'''),
    ('members-that-need-their-own-copy', 50, '''
struct M { int v; M(int x) : v(x) {} M(const M &o) : v(o.v + 1) {} };
struct A { M m; int k; A(int x) : m(x), k(x + 1) {} };
struct B : M { int k; B(int x) : M(x), k(x + 1) {} };
static A outer(int x) { A r(x); r.k++; return r; }
static B derived(int x) { B r(x); r.k++; return r; }
int cpp_test_entry() { A a = outer(3); B b = derived(2); return a.m.v * 10 + a.k + b.v * 5 + b.k + 1; }
'''),
    ('functions-of-any-linkage-and-member-functions', 42, '''
struct S {
    int v; S(int x) : v(x) {} S(const S &o) : v(o.v + 100) {}
    S twice() const { return S(v * 2); }
    S sum(const S &a, long b, double c, int d) const;
};
S make(int v) { return S(v); }
S S::sum(const S &a, long b, double c, int d) const { S r(v + a.v); r.v += b + (int)c + d; return r; }
int cpp_test_entry() {
    S a = make(5), b = a.twice();
    S c = make(1).sum(b, 20, 3.5, 7);
    return c.v + (make(1).twice().v == 2) + (b.v == 10) - 1;
}
'''),
    ('constructors-take-class-values', 42, '''
struct P { int a; long b; };
struct S { long v; S(P p, int k = 1) : v(p.a + p.b * k) { p.a = 0; } S(P *p) : v(p->a) {} };
static P make() { P p = {1, 2}; return p; }
template <class T> struct Q { T t; Q(T x) : t(x) {} Q(const T &x, int) : t(x) { t.a++; } };
int cpp_test_entry() {
    P p = {3, 4};
    S s(p, 2), u(make()), w(&p);
    Q<P> q(p), r(p, 1);
    return (int)(s.v * 2 + u.v + w.v + q.t.a + r.t.a + p.a * 2 + 1);
}
'''),
)
INVALID = (
    ('struct S{int v;S(int x):v(x){}S(const S&)=delete;};static S f(){S r(1);return r;}int main(){S s=f();return s.v;}', 'cpp.use-of-deleted-function'),
    ('class S{S(const S&o):v(o.v){}public:int v;S(int x):v(x){}~S(){}};static S f(){S r(1);return r;}int main(){S s=f();return s.v;}', 'cpp.member-access'),
    ('struct M{int v;M(int x):v(x){}M(const M&)=delete;};struct A{M m;A(int x):m(x){}};static A f(){A r(1);return r;}int main(){A a=f();return a.m.v;}', 'cpp.use-of-deleted-function'),
)
GAPS = (
    ('struct S{int v;S(int x):v(x){}S(const S&o):v(o.v){}};static S f(){S r(1);{S r(2);return r;}}int main(){S s=f();return s.v;}', 'cpp.unsupported.class-result-prvalue'),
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


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message


def test_the_destructor_of_a_returned_object_must_be_accessible():
    """[stmt.return]/2; the reference compiler does not diagnose this."""
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(
            'class S{~S(){}public:int v;S(const S&o):v(o.v){}};static S f(const S&p){return p;}')
    assert error.value.code == 'cpp.member-access'
