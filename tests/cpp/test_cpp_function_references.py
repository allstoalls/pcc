"""References to functions, conversion functions that give a reference its object, and pointers to functions in
the signatures of function templates.

N4659 [dcl.ref], [dcl.init.ref]/5, [over.match.ref], [temp.deduct.call], [temp.deduct.type]/8-10.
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
    ('references-and-signatures', 1263442647, r'''
''' + RECORDER + r'''
template<class T, class U> struct same { static constexpr bool v = false; };
template<class T> struct same<T, T> { static constexpr bool v = true; };
int twice(int a) { return 2 * a; }
long sum(int a, long b) { return a + b; }
int call(int (&f)(int), int a) { return f(a); }
int kind(int (&)(int), int) { return 1; } int kind(int (*)(int), long) { return 2; } int which(int (&&)(int)) { return 3; }
template<class T> int by_reference(T &f) { return same<T, int(int)>::v + f(1); }
template<class T> int by_value(T f) { return same<T, int (*)(int)>::v + f(1); }
template<class T> int forwarded(T &&f) { return same<T, int (&)(int)>::v + f(1); }
template<class R, class A> R apply(R (&f)(A), A a) { return f(a); }
template<class R, class... A> R spread(R (*f)(A...), A... a) { return f(a...); }
template<class R, class A> int count(R (*)(A)) { return 1; }
template<class R, class A, class B> int count(R (*)(A, B)) { return 2; }
template<class T> void each(T *p, int n, void (*f)(T &)) { for (int i = 0; i < n; ++i) f(p[i]); }
void add(int &a) { a += 10; }
template<class S> struct Signature; template<class R, class... A> struct Signature<R(A...)> { static constexpr int count = sizeof...(A); int tag; };
template<class R, class... A> int arity(const Signature<R(A...)> &s, int) { return s.tag * 10 + sizeof...(A); }
template<class R, class A> int arity(const Signature<R(A)> &s, int) { return s.tag * 100 + 1; }
template<class T> struct Holder { T *p; Holder(T &t) : p(&t) {} operator T &() const { return *p; } int run(int a) { return (*p)(a); } };
struct Slot { int *p; operator int &() const { return *p; } explicit operator long &() const { static long l = 5; return l; } };
struct Base { int n; }; struct Derived : Base { int m; };
struct Handle { Derived *p; operator Derived &() { return *p; } operator const Derived &() const { return *p; } };
void raise(int &a) { a += 1; } int read(const int &a) { return a; } int base(Base &b) { return b.n; }
int cpp_test_entry() {
    int (&r)(int) = twice; int (*p)(int) = r; auto &s = twice; decltype(twice) *d = &r; const auto &c = twice;
    printf("%d %d %d %d %d %d\n", r(2), p(1), s(3), d(4), c(5), &r == &twice);
    printf("%d %d %d %d %d %d\n", call(twice, 4), call(r, 5), which(twice) + kind(twice, 0) * 10, by_reference(twice), by_value(twice), forwarded(twice));
    printf("%d %d %ld %d %d\n", apply(twice, 7), apply(r, 8), spread(sum, 3, 4L), count(twice), count(&sum));
    int v[3] = {1, 2, 3}; each(v, 3, add); printf("%d %d %d\n", v[0], v[1], v[2]);
    printf("%d %d %d\n", arity(Signature<int(int, long)>{1}, 0), arity(Signature<void()>{2}, 0), arity(Signature<int(char)>{3}, 0));
    Holder<int(int)> h(twice); int (&held)(int) = h; printf("%d %d\n", h.run(6), held(7));
    int n = 1; Slot slot{&n}; int &a = slot; ++a; raise(slot); printf("%d %d %d %ld\n", n, read(slot), &a == &n, ++static_cast<long &>(slot));
    Derived x; x.n = 5; x.m = 6; Handle handle{&x}; Derived &y = handle; Base &z = handle; const Handle &fixed = handle; const Derived &w = fixed; printf("%d %d %d %d\n", &y == &x, &z == &x, &w == &x, base(handle));
    static_assert(same<decltype(twice), int(int)>::v && same<decltype((twice)), int (&)(int)>::v && same<decltype(&twice), int (*)(int)>::v, "");
  return recorded();
}
'''),
)
INVALID = (
    'int f(long); void g() { int (&r)(int) = f; }',
    'struct R { int n; operator int() { return n; } }; void f(R r) { int &a = r; }',
    'struct R { int n; operator const int &() { return n; } }; void f(R r) { int &a = r; }',
    'struct R { int n; explicit operator int &() { return n; } }; void f(R r) { int &a = r; }',
    'struct A { int n; operator int &() { return n; } }; struct B : A { int m; operator int &(); }; void g(int &); void f(const B b) { g(b); }',
    'int f(int); int f(double); using T = decltype(f);',
    'template<class R, class A> int g(R (&)(A)); int n; int x = g(n);',
)
GAPS = (
    ('int f(int); int f(long); int (&r)(int) = f;', 'cpp.unsupported.references'),
    ('int f(int); int f(long); int g(int (*)(int)); int x = g(f);', 'cpp.unsupported.syntax'),
    ('struct S { int (&f)(int); };', 'cpp.unsupported.function-pointers'),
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
