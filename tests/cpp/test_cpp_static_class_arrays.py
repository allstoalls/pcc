"""Arrays of classes with static storage and constant initializers.

N4659 [basic.start.static], [dcl.init.aggr], [expr.const]. NumPy's casts.cpp
describes each cast by an array of slots that hold function addresses as
`void *`. The element class has trivial special members, so its elements need no
constructor call. GAPS are valid C++17 that stays diagnosed; INVALID must be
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
    ('addresses-unions-and-nested-arrays', 1127596872, r'''
typedef struct { int slot; void *function; } Entry;
struct Point { short x, y; };
struct Shape { Point corners[2]; const char *name; const Shape *parent; unsigned char flags; };
union Word { unsigned int bits; float value; };
static int answer(int x) { return x + 42; }
static long answer(long x) { return x * 2; }
template <int N> static int shifted(int x) { return x << N; }
static int storage[4] = {10, 20, 30, 40};
static Entry entries[] = {
    {7, (void *)&shifted<3>},
    {8, (void *)(int (*)(int))answer},
    {9, (void *)storage},
    {10, reinterpret_cast<void *>(storage)},
    {0, nullptr},
};
extern Shape shapes[];
static const Shape root[1] = {{{{1, 2}, {3, 4}}, "root", nullptr, 255}};
Shape shapes[] = {{{{5, 6}}, "leaf", root, 1}, {{}, nullptr, (const Shape *)(const void *)root}};
Entry blank[3];
static Word words[2] = {{0x3f800000u}, {1u}};
static Point grid[2][2] = {{{1, 2}, {3, 4}}, {{5, 6}}}, one[1] = {{9, 9}};
extern "C" { Point shared[2] = {{1}, {-2, -3}}; }
namespace outer { namespace { Entry hidden[] = {{3, (void *)&storage}}; } const Point fixed[] = {{4, 5}, {6, 7}}; }
static const char *bytes = (const char *)&words;

int cpp_test_entry() {
    long result = 0;
    for (const Entry *entry = entries; entry->slot; ++entry) { result = result * 7 + entry->slot; }
    result = result * 5 + ((int (*)(int))entries[0].function)(5) + ((int (*)(int))entries[1].function)(1);
    result = result * 5 + ((int *)entries[2].function)[1] + (entries[2].function == entries[3].function);
    result = result * 5 + shapes[0].corners[0].y + shapes[0].corners[1].x + shapes[0].parent->corners[1].y * 10
             + shapes[1].parent->flags + shapes[1].flags + shapes[0].name[2] + (int)(sizeof(shapes) / sizeof(shapes[0]));
    result = result * 5 + blank[2].slot + (blank[1].function == nullptr);
    result = result * 5 + (int)(words[0].value * 8) + (int)words[1].bits + bytes[4];
    result = result * 5 + grid[1][0].y + grid[1][1].x + grid[0][1].x * 10 + one[0].x;
    result = result * 5 + shared[0].x + shared[0].y + shared[1].y + outer::hidden[0].slot + outer::fixed[1].y;
    grid[1][1].x = 77;
    storage[1] = 5;
    result = result * 5 + grid[1][1].x + *((int *)outer::hidden[0].function + 1);
    return (int)(result & 0x7fffffff);
}
'''),
    ('member-pointers-and-brace-elision', 7488, r'''
struct P { int base; int f() { return base + 5; } int g(int x) { return base * x; } };
struct H { int (P::*m)(); int k; int (P::*n)(int); };
static H hs[] = {{&P::f, 1, &P::g}, {&P::f, 2, &P::g}};
struct E { int v; };
static const E a[2] = {{1}, {7}};
static const E b[1] = {1};
int n = 12;
char *p = reinterpret_cast<char *>(&n);
char **f(int **q) { return reinterpret_cast<char **>(q); }
struct S { int n; }; S global[2];
int cpp_test_entry() {
    P object; object.base = 30;
    int x = 3, *y = &x;
    return (object.*hs[0].m)() * 10 + (object.*hs[1].n)(4) + hs[1].k + a[1].v * 1000 + b[0].v + *p + **f(&y) + global[1].n;
}
'''),
)
ADMITTED = (
    'struct S{int k; void *p;}; static int g(int){return 1;} static S a[]={{1,(void*)&g},{2,(void*)g},{0,nullptr}}; int main(){ return ((int(*)(int))a[1].p)(3)-1+sizeof(a)/sizeof(a[0])-3; }',
    'struct S{int k; void *p;}; int x; S a[2]={{1,&x},{2,(void*)&x}}; int main(){ return a[0].p==a[1].p?0:1; }',
    'struct S{int k; void *p;}; S a[2]; int main(){ return a[1].k; }',
    'struct S{int k;}; extern S a[]; S a[]={{1},{2}}; int main(){ return a[1].k-2; }',
    'struct S{int k;}; extern S a[2]; S a[]={{1}}; int main(){ return a[1].k+sizeof(a)-8; }',
    'struct S{int k;}; S a[2]={1,2}; int main(){ return a[1].k-2; }',
    'struct S{int k; int m;}; S a[2][2]={{{1,2},{3,4}},{{5,6},{7,8}}}; int main(){ return a[1][0].m-6; }',
    'struct T{short a,b;}; struct S{T t[2]; const char *s;}; static const S a[]={{{{1,2},{3,4}},"ab"},{{{5}},nullptr}}; int main(){ return a[0].t[1].b+a[1].t[0].a-9+a[0].s[1]-\'b\'; }',
    'struct S{int k;}; static S a[1]={{1}}, b[2]={{2},{3}}; int main(){ return b[1].k-3+a[0].k-1; }',
    'struct S{int k;}; S one[1]={{1}}, *q[1]={one}; int main(){ return q[0]->k-1; }',
    'struct S{int k; void *p;}; extern "C" { static S a[]={{1,0}}; } int main(){ return a[0].k-1; }',
    'typedef int (*F)(int); struct S{F f; void *q;}; int g(int x){return x+1;} double g(double); S a[]={{g,(void*)(F)g},{&g,(void*)(int(*)(int))&g}}; int main(){ return a[0].f(1)-2+((F)a[1].q)(2)-3; }',
    'int x; char *p=(char*)&x; const void *q=(const void*)&x; unsigned char *r=reinterpret_cast<unsigned char*>(&x); int main(){ x=1; return p[0]+r[0]-2+(q!=p); }',
    'int x; int *p=(int*)(char*)&x; int main(){ x=1; return *p-1; }',
    'template<class T> static int f(T x){return x+1;} void *p=(void*)&f<int>; void *q=(void*)f<short>; int main(){ return ((int(*)(int))p)(2)-3+(p==q); }',
    'union U{int a; float b;}; U u[2]={{1},{2}}; int main(){ return u[1].a-2; }',
    'class C{int k;}; C a[2]; int main(){ return sizeof(a)-8; }',
    'namespace N{ struct S{int k;}; namespace { S a[]={{4}}; } S b[]={{5}}; } int main(){ return N::a[0].k+N::b[0].k-9; }',
    'struct S{int n;};S global[2]; int main(){return 0;}',
    'struct P { int f() { return 0; } }; struct H { int (P::*m)(); int k; }; static H hs[] = {{&P::f, 1}, {nullptr, 2}}; int main() { P p; return (p.*hs[0].m)(); }',
    'struct E{int v;};static const E a[1]={1}; int main(){return a[0].v-1;}',
    'struct E{int v;};static const E a[1]={{1}}; int main(){return a[0].v-1;}',
    'int n;char*p=reinterpret_cast<char*>(&n); int main(){return p!=(char*)&n;}',
    'struct S{int a;};S s[]={{1},{2}}; int main(){return s[1].a-2;}',
    'char**f(int**p){return reinterpret_cast<char**>(p);} int main(){int x=3;int*p=&x;return *(int*)*f(&p)-3;}',
)
INVALID = (
    ('struct S{int k;}; const S a[2]; int main(){ return a[1].k; }', 'cpp.const-initializer'),
    ('struct S{int k; S()=delete;}; S a[2]; int main(){ return a[1].k; }', 'cpp.unsupported.class-array-lifetime'),
    ('struct S; S a[2]; int main(){ return 0; }', 'cpp.incomplete-class'),
    ('struct S{int k;}; S a[]; int main(){ return 0; }', 'cpp.unsupported.array-bound-deduction'),
    ('struct S{int k;}; S a[]={}; int main(){ return 0; }', 'cpp.invalid-array-bound'),
    ('struct S{int k;}; extern S a[2]; S a[3]={{1}}; int main(){ return 0; }', 'cpp.conflicting-object-type'),
    ('struct S{int k;}; S a[1]={{1},{2}}; int main(){ return 0; }', 'cpp.too-many-initializers'),
    ('struct S{char k;}; S a[1]={{300}}; int main(){ return 0; }', 'cpp.narrowing-conversion'),
)
GAPS = (
    ('struct S{int k; ~S(){}}; S a[2]; int main(){ return a[1].k; }', 'cpp.unsupported.class-array-lifetime'),
    ('struct S{int k; S(){}}; S a[2]; int main(){ return a[1].k; }', 'cpp.unsupported.class-array-lifetime'),
    ('struct S{int k=3;}; S a[2]; int main(){ return a[1].k; }', 'cpp.unsupported.class-array-lifetime'),
    ('struct S{int k=3;}; S a[2]={{1},{2}}; int main(){ return a[1].k; }', 'cpp.unsupported.class-array-lifetime'),
    ('struct S{int k;}; S a[]={1,2}; int main(){ return a[1].k-2; }', 'cpp.unsupported.array-brace-elision'),
    ('int main(){ int x=0; static void *p=(void*)&x; return p==nullptr; }', 'cpp.unsupported.static-initialization-analysis'),
    ('union U{char a; int b;}; U u[2]={{1},{2}}; int main(){ return u[1].a-2; }', 'cpp.unsupported.unions'),
    ('class C{int k; public: C()=default; int g()const{return k;}}; static C a[2]; int main(){ return a[1].g(); }', 'cpp.unsupported.class-array-lifetime'),
    ('struct S{int k;}; struct H{ static S t[2]; }; S H::t[2]={{1},{2}}; int main(){ return H::t[1].k-2; }', 'cpp.unsupported.class-array-lifetime'),
    ('struct P { int f() { return 5; } }; struct H { int (P::*m)(); int k; }; static H hs[] = {{&P::f, 1}, {nullptr, 2}}; int main() { P p; return (p.*hs[0].m)()-5 + (hs[1].m != nullptr) + hs[1].k-2; }', 'cpp.unsupported.member-pointers'),
    ('struct P { virtual int f() { return 5; } int g(){return 1;} }; struct H { int (P::*m)(); int k; }; static H hs[] = {{&P::f, 1}, {&P::g, 2}}; int main() { P p; return (p.*hs[0].m)()-5 + (p.*hs[1].m)()-1; }', 'cpp.unsupported.member-pointers'),
    ('int n=1;char*p=reinterpret_cast<char*>(n); int main(){return 0;}', 'cpp.unsupported.syntax'),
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
