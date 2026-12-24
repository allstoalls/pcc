"""Initializers of placement and ordinary new-expressions, and explicit destructor calls.

N4659 [expr.new]/18, [dcl.init]/8, [expr.pseudo], [class.dtor]/14. `new (p) T`,
`T()`, `T(args)` and `T{args}` for scalars, pointers, enumerations, aggregates and
classes with constructors. `p->~T()` of a scalar type has no effect. GAPS are explicit.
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
    ('placement-and-heap', 1391929477, r'''
#include <new>
#include <string>
''' + RECORDER + r'''
struct A { int a; double b; }; struct N { A a; int *p; }; enum class K : char { x = 3, y };
struct E {}; struct C { int n; C(int n) : n(n) {} ~C() { printf("~%d ", n); } }; struct H { C c; int k; H() : c(5), k(6) {} };
struct M { A a; int e; };
template <class T, class... U> T *make(void *p, U &&... u) { return ::new (p) T(static_cast<U &&>(u)...); }
template <class T> void destroy(T *p) { p->~T(); (*p).~T(); }
template <class T> T *listed(void *p) { return new (p) T{}; }
using I = int;
static void program() {
  alignas(16) unsigned char raw[128]; int v = 5;
  int *i = new (raw) int(7); printf("%d ", *i); i = ::new (static_cast<void *>(raw)) int; printf("%d ", *i); i = new (raw) int(); printf("%d ", *i); i = new (raw) int{9}; printf("%d ", *i); i = new (raw) int{}; printf("%d\n", *i);
  i->~I(); (*i).~I();
  double *d = make<double>(raw, 2.5); printf("%g ", *d); destroy(d); int **pp = make<int *>(raw, &v); printf("%d ", **pp); destroy(pp); K *k = make<K>(raw, K::y); printf("%d ", (int)*k);
  const int *ci = new (raw) const int(4); printf("%d ", *ci); bool *b = make<bool>(raw, i); printf("%d\n", *b);
  A *a = new (raw) A{1, 2.5}; printf("%d %g ", a->a, a->b); a = new (raw) A(); printf("%d %g ", a->a, a->b); a = new (raw) A{}; A t{4, 5}; a = new (raw) A(t); printf("%d %g ", a->a, a->b); a = make<A>(raw, A{7, 8}); printf("%d %g\n", a->a, a->b); destroy(a);
  N *n = new (raw) N{{1, 2}, &v}; printf("%d %d ", n->a.a, *n->p); M *m = new (raw) M{{3, 4}, {}}; printf("%d ", m->a.a); m->~M(); E *e = new (raw) E; e = new (raw) E(); e = new (raw) E{}; e = make<E>(raw); e = make<E>(raw, E()); destroy(e);
  C *c = new (raw) C(3); printf("%d ", c->n); c->~C(); c = new (raw) C{4}; destroy(c); H *h = new (raw) H; printf("%d %d ", h->c.n, h->k); h->~H(); printf("\n");
  std::string *s = make<std::string>(raw, "abc"); printf("%s ", s->c_str()); std::string *u = new (raw + 64) std::string(static_cast<std::string &&>(*s)); printf("%s\n", u->c_str()); s->~basic_string(); u->~basic_string();
  int *q = new int{8}; printf("%d ", *q); delete q; A *x = new A{3, 4}; printf("%d %g ", x->a, x->b); delete x; C *y = new C{2}; delete y; printf("%d %d\n", *listed<int>(raw), listed<A>(raw)->a);
  void *vp = raw; long *l = new (vp) long(v); printf("%ld\n", *l);
}
int cpp_test_entry() { program(); return recorded(); }
'''),
)
# Rejected by both compilers.
INVALID = (
    ('void f(){new int{1.5};}', 'cpp.narrowing-conversion'),
    ('void f(){new int{1,2};}', 'cpp.too-many-initializers'),
    ('void f(){new int(1,2);}', 'cpp.invalid-initializer'),
    ('struct A{int a;};void f(){new A{1,2};}', 'cpp.too-many-initializers'),
    ('using L=long;void f(int*p){p->~L();}', 'cpp.destructor-type-mismatch'),
    ('struct S{~S()=delete;};void f(S*p){p->~S();}', 'cpp.invalid-destructor'),
    ('#include <new>\nvoid f(void*p){new(p)const int;}', 'cpp.const-initializer'),
)
# Valid programs that are not implemented.
GAPS = (
    ('struct A{int a;int b[2];};void f(){new A[2]{{1},{2}};}', 'cpp.unsupported.allocation'),
    ('void f(){new int[2]{1,2};}', 'cpp.unsupported.allocation'),
    ('struct A{int*p=0;};void f(){new A();}', 'cpp.unsupported.default-member-initializer-path'),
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
