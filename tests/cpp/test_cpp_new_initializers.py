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
    ('unevaluated', 861524, r'''
#include <memory>
#include <vector>
struct S { int a; S(int x) : a(x) {} ~S() {} }; struct A { int x, y; };
template <class T> T *make(T v) { auto p = new T(v); return p; }
int cpp_test_entry() { auto p = new S(3); static auto q = new std::vector<S>(); q->push_back(*p);
  auto *r = new A{1, 2}; auto n = new int[4]; n[2] = 5; auto z = make(6);
int t = p->a + r->y * 10 + n[2] * 100 + (int)q->size() * 1000 + *z * 10000 + sizeof(new char) * 100000;
  decltype(new S(1)) w = p; t += w == p; t += noexcept(new int) * 7; delete p; delete r; delete[] n; delete z;
  return t; }
'''),
    ('noexcept', 508111010, r'''
#include <new>
#include <vector>
struct N { int a; N(int x) noexcept : a(x) {} ~N() {} }; struct T { int a; T(int x) : a(x) {} T() noexcept : a(1) {}
  ~T() {} };
template <class T> struct Box { T *p; Box() : p(new T(1)) {} ~Box() { delete p; } bool quiet() {
  return noexcept(new T(1)); } int size() { return sizeof(new T(1)); } bool still() {
  return noexcept(new (std::nothrow) T(1)); } };
int cpp_test_entry() { int r = 0; r += noexcept(new N(1)); r += noexcept(new (std::nothrow) N(1)) * 10;
  r += noexcept(new (std::nothrow) T(1)) * 100; r += noexcept(new (std::nothrow) T()) * 1000;
  r += noexcept(new (std::nothrow) int(3)) * 10000; r += noexcept(new (std::nothrow) int[3]) * 100000;
  r += noexcept(new int[3]) * 2; Box<N> b; Box<T> c; Box<int> d;
  r += (b.quiet() + c.quiet() + d.quiet() + b.size()) * 1000000;
  r += (b.still() + c.still() * 2 + d.still() * 4) * 100000000; return r; }
'''),
    ('static-objects', 8535, r'''
#include <string>
#include <memory>
struct R { std::string n; int k; R(std::string s, int k) : n(std::move(s)), k(k) {} }; R &registry() {
  static auto *r = new R("abc", 4); return *r; } struct F { int v = 3; }; int &counter() {
  static auto &f = *new F(); return f.v; } auto &both() { static auto p = std::unique_ptr<R>(new R("x", 9));
  return *p; }
int cpp_test_entry() { registry().k++; counter() += 2; both().k--;
  return registry().k + registry().n.size() * 10 + counter() * 100 + both().k * 1000; }
'''),
    ('deduced-types', 85228521, r'''
struct A { int x, y; }; struct V { virtual int f() { return 1; } virtual ~V() {} }; struct D : V {
  int f() override { return 2; } }; template <class T> T *fresh(T t) { return new T(t); }
int cpp_test_entry() { auto a = new A{1, 2}; decltype(new A{3, 4}) b = a; auto v = new int[3]{4, 5, 6};
  auto w = new int[]{7, 8}; V *p = new D; auto q = new D(); int *f = fresh(5);
  int r = b->x + b->y * 10 + v[1] * 100 + w[1] * 1000 + p->f() * 10000 + q->f() * 100000 + *f * 1000000 + sizeof(decltype(*new D)) * 10000000; delete a; delete[] v; delete[] w; delete p; delete q; delete f; return r; }
'''),
    ('unevaluated-array', 16016, r'''
template<class T>struct S{int f(int n){return sizeof(new T[2])+noexcept(new T[n])*100+sizeof(new T[n]);}};int cpp_test_entry(){S<int> s;S<char> t; return s.f(1)*1000+t.f(2);}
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


# Former rows now have positive original-source coverage in
# test_cpp_completed_lifetime_rows; keep this diagnostic gate for future rows.
if GAPS:
    @pytest.mark.parametrize('source,code', GAPS)
    def test_unimplemented_forms_stay_diagnosed(source, code):
        with pytest.raises(CppDiagnostic) as caught:
            CppParser('arm64-apple-darwin').parse(units(source)[0][1])
        assert caught.value.code == code