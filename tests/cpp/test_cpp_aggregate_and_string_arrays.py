"""Arrays inside aggregates, brace elision, string initialization, <array>, <functional>.

N4659 [dcl.init.aggr]/12-15, [dcl.init.string], [array.overview],
[function.objects]. Subaggregates without their own braces take the clauses
they need, in source order. Arrays of classes are limited to classes whose
special members are trivial. GAPS are valid C++17 that stays diagnosed;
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
    ('arrays-of-classes-in-classes', 7235, r'''
struct P { int a; int *b; };
struct A { P q[2]; int n; };
int cpp_test_entry() { A x; int z = 5; x.q[1].a = 3; x.q[1].b = &z; x.n = 1; A y = x; A w = {{{1, &z}, {2, &z}}, 7}; return y.q[1].a * 10 + *y.q[1].b + w.q[1].a * 100 + w.n * 1000; }
'''),
    ('local-arrays-of-classes', 413093, r'''
struct P { int a; long b; }; struct E {}; struct Q { P p[2]; const char *s; }; struct H { int v; H(int n) : v(n * 2) {} };
static int side(int *n) { return ++*n; }
int cpp_test_entry() {
  int n = 0; P x = {9, 8};
  P p[] = {{side(&n), side(&n)}, x, {side(&n)}, P{5, 6}}; P q[3] = {{1, 2}}; P z[2] = {}; P w[2][2] = {{{1, 2}, {3, 4}}, {{5, 6}}}; Q r[] = {{{{1, 2}, {3, 4}}, "ab"}, {{{7, 8}}, "c"}};
  const P k[1] = {{4, 4}}; P e[2] = {1, 2, 3, 4};
  int s = sizeof(p) / sizeof(P); s = s * 10 + p[0].a; s = s * 10 + (int)p[0].b; s = s * 10 + p[1].a; s = s * 10 + p[2].a + (int)p[2].b; s = s * 10 + (int)p[3].b;
  s += q[0].a + (int)q[2].b + z[1].a + w[1][0].a * 3 + (int)w[1][1].b + r[1].p[0].a * 5 + r[0].s[1] + (int)r[1].p[1].b + k[0].a + (int)e[1].b;
  return s;
}
'''),
    ('string-initialized-arrays', 529997, r'''
struct R { char name[6]; int n; }; struct Q { R r[2]; char tail[3]; };
int cpp_test_entry() {
  char a[] = "ab\tc" "d"; const char b[8] = "xyz"; char c[]("q"); unsigned char u[] = {"\xff\x01"}; char m[2][4] = {"abc", {'d', 'e'}}; R r = {"hello", 4}; Q q = {"one", 1, "two", 2, "zz"};
  int s = sizeof(a) * 100 + sizeof(b) * 10 + sizeof(c) + sizeof(u); for (int i = 0; i < 8; i++) s = s * 2 + (b[i] != 0); a[0] = 'z';
  s += a[0] + a[2] + a[4] + a[5] + u[0] + u[1] + u[2] + m[0][2] + m[1][1] + m[1][3] + r.name[4] + r.name[5] + r.n + q.r[1].name[1] + q.r[1].n + q.tail[1] + q.tail[2];
  const char p[] = "n"; return s * 3 + p[0];
}
'''),
    ('array-header', 37494, r'''
#include <array>
struct P { int a; int *b; };
int total(std::array<int, 4> const &v) { int s = 0; for (const int *p = v.begin(); p != v.end(); ++p) s = s * 10 + *p; return s; }
int cpp_test_entry() {
  std::array<int, 4> a; a.fill(2); a[1] = 7; a.back() = 5; a.front()++;
  std::array<P, 2> q; int z = 9; q[0].a = 4; q[1].b = &z; *q[1].b += 1;
  std::array<double, 3> d = {{1.5, 2.5, 3.5}};
  return total(a) * 10 + (int)a.size() + (int)q.size() * 100 + q[0].a + z + (int)(d[0] + d[1] + d[2]) + (int)sizeof(a) + a.empty() + *a.data();
}
'''),
    ('functional-header', 291023, r'''
#include <functional>
#include <array>
template <class C> int run(int a, int b) { return C{}(a, b); }
template <class T, class C> T acc(const T *v, int n, T init) { C op; for (int i = 0; i < n; i++) init = op(init, v[i]); return init; }
int cpp_test_entry() {
  int v[4] = {1, 2, 3, 4};
  int s = run<std::less<int>>(1, 2) + 2 * run<std::less<int>>(2, 2) + 4 * run<std::less_equal<int>>(2, 2) + 8 * run<std::greater<int>>(3, 2)
    + 16 * run<std::not_equal_to<int>>(3, 2) + 32 * run<std::logical_and<int>>(3, 0);
  s = s * 100 + acc<int, std::plus<int>>(v, 4, 0); s = s * 100 + acc<int, std::multiplies<int>>(v, 4, 1);
  std::less<double> ld; std::array<int, 4> a = {4, 3, 2, 1};
  return s + ld(1.5, 2.5) + std::logical_not<int>()(0) + std::negate<int>{}(5) + a[std::minus<int>{}(3, 1)];
}
'''),
    ('closing-angle-brackets', 5, r'''
#include <functional>
int cpp_test_entry() { return std::negate<int>()(5) + 10; }
'''),
)
ADMITTED = (
    'struct P{int a,b;};struct Q{P p[2];int c;};int f(){Q q={1,2,3,4,5};return q.c;}',
    'struct P{int a,b;};struct Q{P p[2];int c;};int f(){Q q={{1,2,3,4},5};return q.c;}',
    'struct P{int a,b;};struct Q{P p[2];int c;};int f(){Q q={{1,2},3};return q.c;}',
    'struct P{int a,b;};struct Q{P p;int c;};int f(P p){Q q={p,3};return q.c;}',
    'struct P{int a,b;};int f(){P p[2]={1,2,3};return p[1].a;}',
    'int f(){int a[2][3]={{1,2},3,4};return a[1][0];}',
    'struct E{};struct S{E e;int x;};int f(){S s{{},42};return s.x;}',
    'int f(){char a[3]="xy";return a[2];}',
    'int f(){char a[]="xy",b=3;return sizeof(a)+b;}',
    'char a[2][3]={"ab","cd"};',
    'int f(){for(char a[]="xy";a[0]!=\'z\';++a[0]);return 0;}',
    'int f(){const char*y[2]={"ab","c"};return y[1][0];}',
    'struct R{const char*s;int n;};int f(){R r[2]={{"ab",1},{"c",2}};return r[1].n;}',
    'struct R{const char*s;int n;};int f(){R r={"ab",1};return r.s[1];}',
    'struct P{int a;};int f(){P q;P p[]={q,q};return p[1].a;}',
    'struct P{int a;};P g();int f(){P p[]={g(),g()};return p[1].a;}',
    'struct P{int a;};int f(){P p[2]={1,2};return p[1].a;}',
    'struct P{int a;};struct Q{P p;};int f(){Q q[2];q[1].p.a=3;return q[1].p.a;}',
    'struct P{const int a;};int f(){P q[2]={{1},{2}};return q[1].a;}',
    'struct P{const int a;};int f(){P q[2]={{1}};return q[1].a;}',
)
INVALID = (
    ('struct P{int a,b;};struct Q{P p[2];int c;};int f(){Q q={1,2,3,4,5,6};return q.c;}', 'cpp.too-many-initializers'),
    ('int f(){int a[2][2]={1,2,3,4,5};return 0;}', 'cpp.too-many-initializers'),
    ('struct E{};struct S{E e;int x;};int f(){S s{42};return 0;}', 'cpp.unsupported.aggregate-brace-elision'),
    ('int f(){char a[2]="xy";return 0;}', 'cpp.too-many-initializers'),
    ('int f(){int a[]="xy";return 0;}', 'cpp.invalid-array-initializer'),
    ('int f(){char a[]="xy"+1;return 0;}', 'cpp.unsupported.array-bound-deduction'),
    ('int f(){char a[]={"xy","z"};return 0;}', 'cpp.invalid-conversion'),
    ('int f(){char a[]={"xy",0};return 0;}', 'cpp.invalid-conversion'),
    ('int f(){const char a[]="xy";a[0]=1;return 0;}', 'cpp.const-assignment'),
    ('int f(){char *a="xy";return 0;}', 'cpp.invalid-conversion'),
    ('int f(){const char*p="xy";char a[3]=p;return 0;}', 'cpp.invalid-array-initializer'),
    ('struct S{char a[2];};int f(){S s={"xy"};return 0;}', 'cpp.too-many-initializers'),
    ('struct R{int n;char a[3];};int f(){char x[3]="ab";R r={1,x};return 0;}', 'cpp.invalid-conversion'),
    ('int f(){int x[2]={1,2};int y[2][2]={x,x};return 0;}', 'cpp.invalid-conversion'),
    ('int f(){int y[2]={"ab"};return 0;}', 'cpp.invalid-conversion'),
    ('struct P{int a;};int f(){P p[2]={{1},{2},{3}};return 0;}', 'cpp.too-many-initializers'),
    ('struct P{int a;};int f(){P p[]={};return 0;}', 'cpp.invalid-array-bound'),
    ('struct P{int a;};int f(){P q[2];P p[2]=q;return p[1].a;}', 'cpp.unsupported.class-array-initialization'),
    ('struct P{int a;};int f(){const P p[1];return p[0].a;}', 'cpp.unsupported.class-array-lifetime'),
    ('struct P{const int a;};int f(){P q[2];return 0;}', 'cpp.deleted-default-constructor'),
    ('struct P{int&a;};int f(){P q[2];return 0;}', 'cpp.unsupported.references'),
    ('struct P{int a;};int f(){const P q[2];return 0;}', 'cpp.unsupported.class-array-lifetime'),
)
GAPS = (
    ('struct P{int a,b;};int f(){P p[]={1,2,3,4};return p[1].a;}', 'cpp.unsupported.array-brace-elision'),
    ('struct C{C(int);};struct S{C c;int x;};int f(){S s{42,1};return s.x;}', 'cpp.unsupported.class-initialization'),
    ('int f(){char a[]=("xy");return 0;}', 'cpp.unsupported.array-bound-deduction'),
    ('int f(){wchar_t a[]=L"xy";return 0;}', 'cpp.unsupported.array-bound-deduction'),
    ('int f(){char a[][3]={"xy","z"};return sizeof a;}', 'cpp.unsupported.array-brace-elision'),
    ('const char a[]="xy";int f(){return sizeof(a);}', 'cpp.unsupported.static-initialization-analysis'),
    ('static char a[]="xy";int f(){return a[1];}', 'cpp.unsupported.static-initialization-analysis'),
    ('template<class T>int f(T t){char a[]="xy";return a[0]+t;}int g(){return f(1);}', 'cpp.unsupported.array-templates'),
    ('int f(){static char a[]="xy";return a[1];}', 'cpp.unsupported.static-initialization-analysis'),
    ('struct P{int a;P(int n):a(n){}};int f(){P p[]={1,2};return p[1].a;}', 'cpp.unsupported.class-array-initialization'),
    ('struct P{int a;~P(){}};int f(){P p[1]={{1}};return p[0].a;}', 'cpp.unsupported.class-array-lifetime'),
    ('struct P{int a;};int f(){P p[]={1,2};return p[1].a;}', 'cpp.unsupported.array-brace-elision'),
    ('struct P{int a=3;};int f(){P p[2]={{}};return p[1].a;}', 'cpp.unsupported.class-array-lifetime'),
    ('struct P{int a;P(){}};struct Q{P p;};int f(){Q q[2];return 0;}', 'cpp.unsupported.class-array-lifetime'),
    ('struct P{virtual int f();};int f(){P q[2];return 0;}', 'cpp.unsupported.class-array-lifetime'),
    ('struct P{virtual int f();};int f(){P q[2]={};return 0;}', 'cpp.unsupported.class-array-lifetime'),
    ('struct P{int a=1;};struct Q{P p;};int f(){Q q[2];return q[0].p.a;}', 'cpp.unsupported.default-member-initializer-path'),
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


@pytest.mark.parametrize('source', ADMITTED)
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, output
