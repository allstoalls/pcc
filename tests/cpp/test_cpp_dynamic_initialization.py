"""Constant and dynamic initialization of namespace-scope objects.

N4659 [basic.start.static], [basic.start.dynamic], [expr.const], [conv.fpint].
An initializer that is proven to be no constant runs before `main`, in the order
of the definitions. One whose constancy is not modeled stays diagnosed, because
a program can observe the difference. GAPS are valid C++17 that stays diagnosed; INVALID must be
rejected by both compilers.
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
    ('order-of-initialization', 668856, r'''
extern int late;
static int early() { return late * 10 + 1; }
int first = early();
int seven() { return 7; }
int late = seven();
int second = early();
int counter = 0;
static int next() { return ++counter; }
int order[4] = {next(), next(), next()};
struct Pair { int a; const long b; double c; };
static Pair pair = {next(), next(), 0.5 * next()};
const Pair fixed = {1, 2, 0.1};
Pair pairs[2] = {{next(), 1, 2}, {3, next(), counter * 1.5}};
struct Deep { int v[2]; struct { float f; int *where; } in; };
static Deep deep = {{next(), 2}, {counter * 0.5f, &counter}};
struct Zero { int a; double b; void *c; Zero *next; };
Zero zero;
double half = 0.5, third = 1.0 / 3, sum = half + third;
float narrow = 0.1, tiny = 1e-40, huge = 3.4e38;
constexpr double pi = 3.141592653589793;
constexpr double tau = pi * 2 + 0 * 1.5;
constexpr float unit = 0.1f;
static_assert(unit != 0.1, "float keeps fewer digits");
static_assert((int)(tau * 100) == 628, "tau");
int cents = (int)(tau * 100), truth = 0.25 > 0.2, *where = &order[0] + seven() - 5;
bool positive = pi > 3;
long wide = 2.9e18;
unsigned char small = 200.7;
int scaled[(int)2.5 + 1] = {(int)-1.9, 3, counter};
int (*pick)(void) = counter > 100 ? next : seven;
const char *text = counter ? "yes" : "no";
namespace N { namespace { int hidden = next(); } int shown = hidden * 2; }
int again = N::shown + counter;
static long bits(const void *p, int n) {
    long h = 7;
    for (int i = 0; i < n; ++i) h = (h * 31 + ((const unsigned char *)p)[i]) % 1000003;
    return h;
}
int cpp_test_entry() {
    long h = first + second * 3 + late * 5;
    for (int i = 0; i < 4; ++i) h = h * 11 % 1000003 + order[i];
    h = h * 11 % 1000003 + pair.a + pair.b * 3 + (long)(pair.c * 2) * 5;
    h = h * 11 % 1000003 + pairs[0].a + pairs[0].b * 3 + (long)pairs[0].c * 5;
    h = h * 11 % 1000003 + pairs[1].a + pairs[1].b * 3 + (long)(pairs[1].c * 2) * 5;
    h = h * 11 % 1000003 + deep.v[0] + deep.v[1] * 3 + (long)(deep.in.f * 2) * 5 + (deep.in.where == &counter);
    h = h * 11 % 1000003 + zero.a + (zero.b == 0) + (zero.c == nullptr) + (zero.next == nullptr);
    double values[] = {half, third, sum, pi, tau, fixed.c, (double)narrow, (double)tiny, (double)huge, (double)unit};
    h = h * 11 % 1000003 + bits(values, sizeof values);
    h = h * 11 % 1000003 + cents + truth * 3 + *where * 5 + positive * 7 + wide % 1009 + small;
    h = h * 11 % 1000003 + scaled[0] + scaled[1] * 3 + scaled[2] * 5 + pick() + text[0];
    h = h * 11 % 1000003 + N::shown + again * 3 + counter;
    return (int)(h % 1000003);
}
'''),
)
ADMITTED = (
    'constexpr double n=1.5;constexpr double m=n*2+1;static_assert(m==4.0,"");',
    'constexpr double n=1.5;static_assert(n<2&&n>=1.5&&n!=0&&-n<0,"");',
    'constexpr float n=0.1f;static_assert(n!=0.1,"");',
    'constexpr int n=1.5;',
    'constexpr int n=(int)1.5;static_assert(n==1,"");',
    'constexpr bool b=0.5;static_assert(b,"");',
    'constexpr double d=1?1.5:2;static_assert(d==1.5,"");',
    'constexpr double d=-0.0;static_assert(d==0,"");',
    'constexpr float f=3.0e-46f;',
    'static_assert(0.1f+0.2f==0.3f,"");',
    'static_assert(1.0/3*3==1.0,"");',
    'enum{A=(int)2.5};static_assert(A==2,"");',
    'int a[(int)2.5];static_assert(sizeof a==8,"");',
    'void f(int x){switch(x){case (int)1.5:;}}',
    'int x=1;int*p=&x;int y=*p;int*q=p+1;int z=p[0];int w=q-p;',
    'struct S{int a;double b;};S s={1,2.5};S t{3};S u={};S v;const S w={4,5};',
    'struct S{};const S s;',
    'struct S{int a;};const S s{};',
    'struct S{int a[2];struct{int b;}c;};S s={{1,2},{3}};',
    'struct S{private:int a;};S s;',
    'struct S{private:int a;};S s={};',
    'struct S{const char*a;void*b;};S s={"abc",nullptr};S t={0,0};S u={"x",(void*)0};',
    'union U{int a;float b;};U u={1};',
    'union U{int a;float b;};U u;',
    'namespace{double v=1.5;}double g(){return v;}',
    'extern const double v=1.5;',
    'static double v=1.5,w=v;',
    'double v();int n=v();',
    'float f=1;int i=2.7;bool b=0.1;char c=65.5;unsigned u=3e9;',
    'int x=1;int y=x=2;',
    'int x;int*p=&x;int*q=p?p:0;',
    'int*p=(int*)16;const void*q=(void*)0;char*r=(char*)(void*)0;',
    'int f(int);int(*p)(int)=f;int(*q)(int)=p;int v=p(1);',
    'int v=sizeof(double)*1.5;',
    'struct S{const int a;};S s[2]={{1}};',
    'struct E{};struct S{E e;};const S s;',
)
INVALID = (
    ('int f();const int n=f();int a[n];', 'cpp.nonconstant-array-bound'),
    ('int f();const int n=f();template<int N>int h(){return N;}int g(){return h<n>();}', 'cpp.nonconstant-template-argument'),
    ('int f();constexpr int n=f();', 'cpp.unsupported.dynamic-initialization'),
    ('int f();constexpr double n=f();', 'cpp.unsupported.static-initialization-analysis'),
    ('constexpr float n=0.1f;static_assert((double)n==0.1,"");', 'cpp.static-assertion-failed'),
    ('constexpr double z=0.0;constexpr double q=1.0/z;', 'cpp.unsupported.static-initialization-analysis'),
    ('constexpr int n{1.5};', 'cpp.unsupported.namespace-object-initialization'),
    ('float x{1.5};float y{0.1};float z{1e40};', 'cpp.unsupported.namespace-object-initialization'),
    ('const double d=0.1;float x{d};', 'cpp.unsupported.namespace-object-initialization'),
    ('double d=0.1;float x{d};', 'cpp.unsupported.namespace-object-initialization'),
    ('int n{2};double d{n};', 'cpp.unsupported.namespace-object-initialization'),
    ('constexpr int n=16777217;float f{n};', 'cpp.unsupported.namespace-object-initialization'),
    ('constexpr long n=9007199254740993;double d{n};', 'cpp.unsupported.namespace-object-initialization'),
    ('constexpr char c=(char)300.0;', 'cpp.unsupported.dynamic-initialization'),
    ('constexpr int c=(int)3e10;', 'cpp.unsupported.dynamic-initialization'),
    ('constexpr unsigned c=(unsigned)-1.0;', 'cpp.unsupported.dynamic-initialization'),
    ('constexpr bool b{0.5};', 'cpp.unsupported.namespace-object-initialization'),
    ('static_assert(0.1+0.2==0.3,"");', 'cpp.static-assertion-failed'),
    ('enum{A=2.5};', 'cpp.enum-initializer-type'),
    ('int a[2.5];', 'cpp.invalid-array-bound'),
    ('struct S{int a;};const S s;', 'cpp.const-initializer'),
    ('struct S{const int a;};S s;', 'cpp.deleted-default-constructor'),
    ('struct S{S()=delete;int a;};S s;', 'cpp.unsupported.static-class-lifetime'),
    ('struct S{private:int a;};S s={1};', 'cpp.unsupported.class-constructors'),
    ('struct S{int a;};constexpr S s;', 'cpp.invalid-constexpr-object'),
    ('struct S{int a;};int f();constexpr S s={f()};', 'cpp.unsupported.constexpr-objects'),
    ('struct S{int a;};extern S s;S s={1};S s={2};', 'cpp.redefinition'),
    ('struct S{int a;};extern S s;S s;S s;', 'cpp.redefinition'),
    ('struct S{int a;};static S s;static S s;', 'cpp.redefinition'),
    ('struct S{char a[4];};S s={"abc"};S t={"abcd"};', 'cpp.too-many-initializers'),
    ('struct S{int a,b;};S s={.b=1};', 'cpp.unsupported.syntax'),
    ('extern double v;double v=1.5;double v=2;', 'cpp.redefinition'),
    ('struct S{const int a;};S s[2];', 'cpp.deleted-default-constructor'),
    ('struct S{int a;};const S s[2];', 'cpp.const-initializer'),
)
GAPS = (
    ('int f();inline int v=f();', 'cpp.unsupported.inline-declarations'),
    ('int f();inline double v=1.5;', 'cpp.unsupported.inline-declarations'),
    ('inline double v=1.5;double g(){return v;}', 'cpp.unsupported.inline-declarations'),
    ('constexpr double z=1e308;constexpr double q=z*10;', 'cpp.unsupported.static-initialization-analysis'),
    ('constexpr double d=0.1;float x{d};float y={d};', 'cpp.unsupported.namespace-object-initialization'),
    ('constexpr int n=3;double d{n};float f{n};', 'cpp.unsupported.namespace-object-initialization'),
    ('template<int N>struct S{static const int v=N;};int g(){return S<(int)2.5>::v;}', 'cpp.unsupported.class-templates'),
    ('int a[3];int*p=a+1;int*q=&a[2];int*r=&a[0]+2;', 'cpp.unsupported.static-initialization-analysis'),
    ('int a[3];const int i=1;int*p=&a[i];int j=2;int*q=&a[j];', 'cpp.unsupported.static-initialization-analysis'),
    ('struct S{int a;};S s(S{1});', 'cpp.unsupported.syntax'),
    ('struct S{int a;};S f();S s=f();', 'cpp.unsupported.static-class-lifetime'),
    ('struct S{int a;};S f();S s{f()};', 'cpp.unsupported.class-initialization'),
    ('struct S{int a;};S s={1};S t=s;', 'cpp.unsupported.static-class-lifetime'),
    ('struct S{int a;int&r;};int x;S s={1,x};', 'cpp.unsupported.references'),
    ('struct S{int a=1;};S s;', 'cpp.unsupported.static-class-lifetime'),
    ('struct S{int a=1;};S s={};', 'cpp.unsupported.static-class-lifetime'),
    ('struct S{int a=1;};const S s;', 'cpp.unsupported.static-class-lifetime'),
    ('struct S{S(){}int a;};S s;', 'cpp.unsupported.static-class-lifetime'),
    ('struct S{S()=default;int a;};S s;', 'cpp.unsupported.static-class-lifetime'),
    ('struct S{S()=delete;int a;};S s={};', 'cpp.unsupported.static-class-lifetime'),
    ('struct S{int a;~S();};S s;', 'cpp.unsupported.static-class-lifetime'),
    ('struct S{int a;};constexpr S s={1};static_assert(s.a==1,"");', 'cpp.unsupported.constexpr-objects'),
    ('struct S{float a;};constexpr S s={1.5f};', 'cpp.unsupported.constexpr-objects'),
    ('struct A{int a;};struct S:A{int b;};S s={{1},2};', 'cpp.unsupported.static-class-lifetime'),
    ('struct S{union{int a;float b;};};S s;', 'cpp.unsupported.classes'),
    ('double v(1.5);int n(3);', 'cpp.unsupported.syntax'),
    ('int g(){static double v=1.5;return v;}', 'cpp.unsupported.static-initialization-analysis'),
    ('int f();int g(){static int v=f();return v;}', 'cpp.unsupported.dynamic-initialization'),
    ('int g(int x){static int v=x;return v;}', 'cpp.unsupported.dynamic-initialization'),
    ('int x=1;int&r=x;int y=r;', 'cpp.unsupported.references'),
    ('template<class T>T v=T(1.5);double g(){return v<double>+v<int>;}', 'cpp.unsupported.variable-templates'),
    ('int f();template<class T>T v=f();int g(){return v<int>;}', 'cpp.unsupported.variable-templates'),
    ('struct S{};const S s[2];', 'cpp.unsupported.class-array-lifetime'),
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
