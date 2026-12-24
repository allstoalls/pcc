"""Member functions with `&` or `&&` after their parameters.

N4659 [dcl.fct]/6, [over.match.funcs]/4-5, [over.ics.rank]/3.2.3. The value
category of the object expression takes part in overload resolution, and the
qualifier is in the symbol name. A class prvalue that a function returns as const
keeps that const for the object of the call. GAPS are explicit.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY as LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('object-value-categories', 287357849, RECORDER + r'''
struct S { int v; int f() & { return 1; } int f() const & { return 2; } int f() && { return 3; } int f() const && { return 4; }
  int g() & { return 5; } int h() const & { return 6; } int k() && { return 7; } S &operator=(const S &o) & { v = o.v + 1; return *this; }
  template <class T> int t(T) & { return 8; } template <class T> int t(T) && { return 9; } int operator*() const & { return 10; } int operator*() && { return 11; } int m() { return 12; }
  int out() &; int out() const &&; int n(int) & { return 13; } int n(long) && { return 14; } };
int S::out() & { return 15; } int S::out() const && { return 16; }
S make() { return S{1}; } const S cmake() { return S{2}; }
struct T { int *p; T(int v) : p(new int(v)) {} T(T &&o) : p(o.p) { o.p = nullptr; } ~T() { delete p; } int *release() && { int *r = p; p = nullptr; return r; } T &operator=(T &&o) & noexcept { delete p; p = o.p; o.p = nullptr; return *this; } int get() const & { return *p; } int get() && { return -*p; } };
template <class U> struct B { U v; U &value() & { return v; } const U &value() const & { return v; } U &&value() && { return static_cast<U &&>(v); } const U &&value() const && { return static_cast<const U &&>(v); } B &operator=(B &&o) & noexcept { v = o.v; return *this; } B(U u) : v(u) {} };
int cat(int &) { return 1; } int cat(const int &) { return 2; } int cat(int &&) { return 3; } int cat(const int &&) { return 4; }
struct Q : S {}; 
static void program() {
  S s{0}; const S c{0}; printf("%d %d %d %d %d %d\n", s.f(), c.f(), static_cast<S &&>(s).f(), static_cast<const S &&>(c).f(), make().f(), cmake().f());
  printf("%d %d %d %d %d\n", s.g(), s.h(), make().h(), make().k(), static_cast<S &&>(s).k()); S *p = &s; const S &r = make(); printf("%d %d %d %d\n", p->f(), (*p).f(), r.f(), make().m());
  s = c; printf("%d ", s.v); printf("%d %d %d %d\n", s.t(1), make().t(1), *s, *make()); printf("%d %d %d %d\n", s.out(), make().out(), s.n(1), make().n(1));
  T t(5); int *q = static_cast<T &&>(t).release(); printf("%d %d\n", *q, t.p == nullptr); delete q; T u(6); t = static_cast<T &&>(u); printf("%d %d\n", t.get(), T(7).get()); int *w = T(9).release(); printf("%d\n", *w); delete w;
  B<int> b(3); const B<int> d(4); printf("%d %d %d %d %d\n", cat(b.value()), cat(d.value()), cat(static_cast<B<int> &&>(b).value()), cat(static_cast<const B<int> &&>(d).value()), cat(B<int>(5).value())); b = B<int>(8); printf("%d\n", b.v);
  Q y; printf("%d %d %d\n", y.f(), Q().f(), static_cast<Q &&>(y).k());
}
int cpp_test_entry() { program(); return recorded(); }
'''),
    ('const-results', 1581506, RECORDER + r'''
struct S { int v; int f() const { return 4; } int f() { return 3; } };
const S cmake() { return S{2}; }
struct N { int v; N(int a) : v(a) {} N(const N &o) : v(o.v) {} ~N() {} int f() const { return 4; } int f() { return 3; } };
const N nmake() { return N(2); }
static void program() { printf("%d %d\n", cmake().f(), nmake().f()); }
int cpp_test_entry() { program(); return recorded(); }
'''),
)
# Rejected by both compilers.
INVALID = (
    ('struct S{int f()&;int f();};', 'cpp.ref-qualifier-overload'),
    ('struct S{int f()const&;int f()const;};', 'cpp.ref-qualifier-overload'),
    ('struct S{template<class T>int f(T)&;template<class T>int f(T);};', 'cpp.ref-qualifier-overload'),
    ('struct S{static int f()&;};', 'cpp.static-member-cv'),
    ('struct S{int f()&{return 1;}};int g(){return S().f();}', 'cpp.no-viable-overload'),
    ('struct S{int f()&&{return 1;}};int g(){S s;return s.f();}', 'cpp.no-viable-overload'),
    ('struct S{int f()&&{return 1;}};int g(const S&r){return static_cast<const S&&>(r).f();}', 'cpp.no-viable-overload'),
    ('struct S{int f()&{return 0;}int f()&{return 1;}};', 'cpp.redeclaration'),
    ('struct S{int*f(int)&;};int S::f(int){return 0;}', 'cpp.ref-qualifier-overload'),
    ('struct S{template<class T>int f(T)&{return 1;}};int g(){return S().f(2);}', 'cpp.no-viable-overload'),
    ('struct S{bool operator==(const S&)&;};bool f(S s){return S()==s;}', 'cpp.no-viable-overload'),
)
# Valid programs that are not implemented.
GAPS = (
    ('struct S{operator int()&{return 4;}};', 'cpp.unsupported.classes'),
    ('struct S{int f()&;};int(S::*p)()& =&S::f;', 'cpp.unsupported.function-declarators'),
    ('struct S{int f()&{return 1;}};auto p=&S::f;', 'cpp.unsupported.member-pointers'),
    ('using F=int()&;', 'cpp.unsupported.function-declarators'),
    ('struct S{int f()volatile&;};', 'cpp.unsupported.member-qualifiers'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++17') == expected


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code


@pytest.mark.parametrize('source', [row[0] for row in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++17')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
