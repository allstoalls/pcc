"""Derived classes with trivial copies as parameters and results.

N4659 [class.copy.ctor]/9,11, Itanium C++ ABI 3.1.1: the ABI treats such a class like the C structure
with the same fields. A base with a user-provided copy constructor or destructor makes it go through memory.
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
    ('parameters-and-results', 1076796184, r'''
#include <optional>
#include <utility>
#include <vector>
''' + RECORDER + r'''
struct H { int n; H(int k) : n(k) {} int twice() const { return n * 2; } };
struct R : H { using H::H; };
struct Plain { int a; }; struct Two : Plain { int b; };
struct Hfa { double x, y; Hfa(double a, double b) : x(a), y(b) {} }; struct Hfa3 : Hfa { double z; Hfa3(double a) : Hfa(a, a + 1), z(a + 2) {} };
struct Floats { float a; Floats(float f) : a(f) {} }; struct Mixed : Floats { int k; Mixed(float f, int n) : Floats(f), k(n) {} };
struct Big { long a[4]; Big(long k) : a{k, k + 1, k + 2, k + 3} {} }; struct Bigger : Big { long b; Bigger(long k) : Big(k), b(k * 2) {} };
struct Empty { int five() const { return 5; } }; struct OverEmpty : Empty { int k; OverEmpty(int n) : k(n) {} };
struct A { int a; A(int k) : a(k) {} }; struct B { short b; B(int k) : b(k) {} }; struct Both : A, B { float c; Both(int k) : A(k), B(k + 1), c(k + 2) {} };
struct Assigns { int n; Assigns(int k) : n(k) {} Assigns(const Assigns &) = default; Assigns &operator=(const Assigns &o) { n = o.n + 100; return *this; } };
struct OverAssigns : Assigns { using Assigns::Assigns; int k = 1; };
struct Copies { int n; Copies(int k) : n(k) {} Copies(const Copies &o) : n(o.n + 10) {} }; struct OverCopies : Copies { using Copies::Copies; };
struct Counts { int *n; Counts(int *k) : n(k) {} ~Counts() { ++*n; } }; struct OverCounts : Counts { using Counts::Counts; };
struct Holds { R r; int z; }; struct Interface { virtual R get(R r) const { return R(r.n + 1); } virtual ~Interface() {} };
struct Other : Interface { R get(R r) const override { return R(r.n + 2); } };
template <class T> struct Array { T *p; int n; Array(T *q, int k) : p(q), n(k) {} };
template <class T> struct Ref : Array<T> { using Array<T>::Array; Ref<T> tail() const { return Ref<T>(this->p + 1, this->n - 1); } };
R inc(R r) { return R(r.n + 1); }
Two swap(Two t) { Two r; r.a = t.b; r.b = t.a; return r; }
Hfa3 scale(Hfa3 r, double k) { Hfa3 s(r.x * k); s.z = r.y + r.z; return s; }
Mixed mix(int i, Mixed m, float f) { return Mixed(m.a + f, m.k + i); }
Bigger more(Bigger r) { r.b += r.a[3]; return r; }
OverEmpty next(OverEmpty r) { r.k++; return r; }
Both add(Both r) { r.c += 0.5f; r.b++; return r; }
OverAssigns made(int k) { return OverAssigns(k); }
OverCopies again(OverCopies r) { return r; }
OverCounts counted(int *p) { return OverCounts(p); }
Holds hold() { Holds h{R(3), 4}; return h; }
std::optional<R> maybe(bool b) { if (b) return R(4); return std::nullopt; }
std::pair<R, int> both() { return {R(3), 4}; }
int cpp_test_entry() {
    printf("%d %d %d\n", inc(R(3)).n, inc(inc(4)).twice(), hold().r.n);
    Two t; t.a = 1; t.b = 2; t = swap(t); printf("%d %d\n", t.a, t.b);
    Hfa3 s = scale(Hfa3(2.0), 3.0); printf("%.1f %.1f %.1f\n", s.x, s.y, s.z);
    Mixed m = mix(4, Mixed(1.5f, 7), 0.25f); printf("%.2f %d\n", m.a, m.k);
    printf("%ld %d %d\n", more(Bigger(5)).b, next(OverEmpty(5)).k, next(OverEmpty(1)).five());
    Both b = add(Both(5)); printf("%d %d %.1f\n", b.a, b.b, b.c);
    OverAssigns r(1); r = made(3); OverAssigns u = r; printf("%d\n", u.n);
    OverCopies c(1); printf("%d\n", again(c).n);
    int count = 0; { OverCounts k = counted(&count); } printf("%d\n", count);
    Other o; const Interface &i = o; printf("%d\n", i.get(R(4)).n);
    bool yes = t.a == 2; R q(4), w(5); R v = yes ? q : w; printf("%d ", v.n); v = yes ? R(8) : w; printf("%d\n", v.n);
    printf("%d %d %d\n", maybe(true)->n, int(maybe(false).has_value()), both().first.n);
    int a[] = {1, 2, 3}; Ref<int> f(a, 3); printf("%d %d\n", *f.tail().p, f.tail().tail().n);
    std::vector<R> list; list.push_back(R(3)); list.push_back(R(4)); printf("%d\n", list[0].n * 10 + list.back().n);
    auto g = [](R x) { return R(x.n * 2); }; printf("%d\n", g(R(4)).n);
    try { throw R(5); } catch (H h) { printf("%d\n", h.n); }
  return recorded();
}
'''),
)
INVALID = (
    'struct H { H(int); H(const H &) = delete; }; struct R : H { using H::H; }; int g(R); int f(R &r) { return g(r); }',
    'struct H { int n; }; struct R : private H { int m; }; int g(H); int f(R r) { return g(r); }',
)
GAPS = (
    ('struct H { int a; char b; H(int); }; struct R : H { char c; R(int); }; int g(R r) { return r.c; }', 'cpp.unsupported.class-value-abi'),
    ('struct H { int n; H(int); }; struct R : H { int m; R(int); }; int g(H); int f(R r) { return g(r); }', 'cpp.unsupported.class-value-abi'),
    ('struct H { int n; H(int); }; struct R : H { int m; R(int); }; H f(R r) { return r; }', 'cpp.unsupported.class-conversions'),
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
