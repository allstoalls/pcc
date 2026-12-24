"""Assignment to a class rvalue, and class parameters by value of member function templates.

N4659 [expr.ass], [over.match.oper]/7, [dcl.fct]/8. An assignment to a class object
is a member function call, so its left operand can be a temporary object.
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
    ('assignments-to-temporaries', 1168263403, r'''
#include <utility>
''' + RECORDER + r'''
int trace(const char *s, int n) { printf("%s ", s); return n; }
struct Proxy { int *p; Proxy(int *q) : p(q) {} Proxy(const Proxy &) = default;
  Proxy &operator=(int n) { *p = n; return *this; } Proxy &operator=(const Proxy &o) { *p = *o.p; return *this; } operator int() const { return *p; } };
struct Plain { int n, m; };
struct Loud { int n; Loud(int k) : n(k) {} ~Loud() { printf("~%d ", n); } Loud &operator=(const Loud &o) { n = o.n; return *this; } Loud &operator=(Loud &&o) { n = o.n + 100; return *this; } };
struct OnlyLvalue { int n; OnlyLvalue &operator=(int k) & { n = k; return *this; } OnlyLvalue &operator=(int k) && { n = -k; printf("rvalue %d ", n); return *this; } };
struct Array { int data[4]; Proxy operator[](int i) { return Proxy(data + i); } };
Proxy at(int *p) { trace("left", 0); return Proxy(p); } Loud loud(int n) { return Loud(n); } Plain plain(int n) { return {n, n + 1}; }
int cpp_test_entry() {
    Array a{{1, 2, 3, 4}}; a[0] = 9; a[1] = a[0]; a[2] = a[3] = 7; at(a.data) = trace("right", 5); for (int n : a.data) printf("%d ", n); printf("\n");
    Loud l(1); loud(2) = l; printf("| "); loud(3) = loud(4); printf("| "); std::move(l) = loud(5); printf("%d\n", l.n);
    printf("%d %d\n", (plain(1) = plain(7)).m, (Plain{1, 2} = Plain{3, 4}).n); Plain p{5, 6}; plain(1) = p; std::move(p) = plain(8); printf("%d\n", p.m);
    OnlyLvalue o{0}; o = 1; std::move(o) = 2; OnlyLvalue{3} = 4; printf("%d\n", o.n);
  return recorded();
}
'''),
    ('parameters-of-member-templates', 1311169217, r'''
''' + RECORDER + r'''
template <bool C> struct Position {
    int *p; long n;
    Position() noexcept : p(nullptr), n(0) {}
    Position(int *q, long m) noexcept : p(q), n(m) {}
    template <bool O> Position(const Position<O> &o) noexcept : p(o.p), n(o.n) {}
};
struct Owner { int n; Owner(int k) : n(k) {} Owner(const Owner &o) : n(o.n + 1) {} ~Owner() { printf("~%d ", n); } };
template <class T> struct Holder {
    using iterator = Position<false>; using const_iterator = Position<true>;
    iterator one(const_iterator a, const T &) { return iterator(a.p, a.n); }
    template <class J> iterator two(const_iterator a, J x, J y) { return iterator(a.p, a.n + (y - x)); }
    template <class J> int owned(Owner o, J x) { return o.n * 10 + x; }
};
struct Plain { template <class J> static int sum(Position<true> a, J x) { return *a.p + int(a.n) + x; } template <class J> int owned(Owner o, J x) const { return o.n + x; } };
int cpp_test_entry() {
    Holder<char> h; int k = 3; Position<false> at(&k, 4);
    printf("%d %ld\n", *h.one(at, 'c').p, h.two(at, 1, 6).n); printf("%d\n", Plain::sum(at, 5)); Owner o(1);
    printf("%d %d\n", h.owned(o, 2), h.owned(Owner(5), 3L)); printf("%d\n", Plain().owned(o, 7));
  return recorded();
}
'''),
)
INVALID = (
    'struct S; template<class J> void f(S s, J j) {}',
    'struct S; struct T { template<class J> void f(J j, S s) {} };',
    'struct S { S &operator=(int) &; }; S f(); void g() { f() = 1; }',
    'struct S { const int n; }; S f(); void g() { f() = f(); }',
    'int f(); void g() { f() = 1; }',
    'struct S { S(const S &) = delete; S(); }; struct T { template<class J> void f(S s, J j) {} }; void g(T t, S &s) { t.f(s, 1); }',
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
