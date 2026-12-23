"""Alias templates in the signatures and members of other templates.

N4659 [temp.alias]/2. An alias template-id with dependent arguments is
equivalent to its substituted type, so an argument of the alias can be deduced
where the type deduces it, and the mangled name does not mention the alias.
GAPS are valid C++17 that stays diagnosed; INVALID must be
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
    ('tags-base-types-and-blocks', 30910561, r'''
struct scalar_tag {};
struct complex_tag {};
struct Cf { float r, i; };
template <typename T> struct basetype { using type = T; };
template <> struct basetype<Cf> { using type = float; };
template <typename T> using basetype_t = typename basetype<T>::type;
template <typename T> struct tag { using type = scalar_tag; };
template <> struct tag<Cf> { using type = complex_tag; };
template <typename T> using tag_t = typename tag<T>::type;
template <typename T> using ptr = T *;
template <typename T, int N> struct block { T v[N]; };
template <typename T> using pair = block<T, 2>;
template <typename T> struct params {
    ptr<T> a;
    basetype_t<T> *w;
    basetype_t<T> norm;
    basetype_t<T> first() const { return w[0]; }
};
template <typename T> static basetype_t<T> abs2(T *p, int n, scalar_tag) {
    basetype_t<T> sum = 0;
    for (int i = 0; i < n; ++i) sum += p[i] * p[i];
    return sum;
}
template <typename T> static basetype_t<T> abs2(T *p, int n, complex_tag) {
    basetype_t<T> sum = 0;
    for (int i = 0; i < n; ++i) sum += p[i].r * p[i].r + p[i].i * p[i].i;
    return sum;
}
template <typename T> void fill(ptr<T> p, basetype_t<T> value, int n) { for (int i = 0; i < n; ++i) ((basetype_t<T> *)p)[i] = value + i; }
template <typename T> static int second(pair<T> *p) { return (int)p->v[1]; }
template <typename T> static int deep(ptr<ptr<T>> p) { return (int)**p; }
template <typename T> static int run(params<T> *p, T *data, int n) {
    fill(data, 1, n * (int)(sizeof(T) / sizeof(basetype_t<T>)));
    p->a = data;
    p->norm = abs2(p->a, n, tag_t<T>());
    p->w = &p->norm;
    return (int)p->first();
}
int cpp_test_entry() {
    double d[4];
    Cf c[3];
    float f[2];
    params<double> pd;
    params<Cf> pc;
    params<float> pf;
    pair<short> s = {{5, 6}};
    double *where = d;
    int h = run(&pd, d, 4);
    h = h * 100 + run(&pc, c, 3);
    h = h * 100 + run(&pf, f, 2);
    return h * 100 + second(&s) * 10 + deep(&where);
}
'''),
)
ADMITTED = (
    'extern "C" int puts(const char *);\ntemplate <class T> T plain(T x) { puts(__func__); return x; }\nint f(){return plain(1);}',
    'template<class T>using P=T*;template<class T>int f(P<T> p){return *p;}int g(int*p){return f(p);}',
    'template<class T>using P=T*;template<class T>int f(P<const T> p){return *p;}int g(int*p){return f(p);}',
    'template<class T>using I=T;template<class T>int f(I<T> p){return p;}int g(int p){return f(p);}',
    'template<class T>struct B{using type=T;};template<class T>using B_t=typename B<T>::type;template<class T>int f(T*p,B_t<T> q){return q;}int g(int*p){return f(p,2);}',
    'template<class T>struct B{using type=T;};template<class T>using B_t=typename B<T>::type;template<class T>B_t<T> f(T p){return p;}int g(int p){return f(p);}',
    'template<class T>struct B{using type=T;};template<class T>using B_t=typename B<T>::type;template<class T>B_t<T> f(B_t<T> p){return p;}int g(int p){return f<int>(p);}',
    'template<class T>struct B{using type=T;};template<class T>using B_t=typename B<T>::type;template<class T>struct H{B_t<T>*p;B_t<T> v;};int g(){H<int> h;h.v=3;h.p=&h.v;return *h.p;}',
    'template<class T>using P=T*;template<class T>struct H{P<T> p;P<const T> q;};int g(int*p){H<int> h={p,p};return *h.p+*h.q;}',
    'template<class T>using P=T*;template<class T>struct H{P<T> p;int get()const{P<T> q=p;return *q;}};int g(int*p){H<int> h={p};return h.get();}',
    'template<class T,int N>struct A{T v[N];};template<class T>using A2=A<T,2>;template<class T>int f(A2<T>*a){return a->v[1];}int g(A<int,2>*a){return f(a);}',
    'template<class T>using P=T*;template<class T>int f(P<P<T>> p){return **p;}int g(int**p){return f(p);}',
    'template<class T>using P=T*;template<class T>int f(P<T> p);template<class T>int f(T*p){return 2;}int g(int*p){return f(p);}',
    'template<class T>using V=void;template<class T>V<T> f(T*p){*p=1;}void g(int*p){f(p);}',
    'template<class T,class U>using F=U;template<class T>int f(T*p,F<T,int> x){return x;}int g(int*p){return f(p,1);}',
    'template<class T>using R=T&;template<class T>int f(R<T> x){return ++x;}int g(int x){return f(x);}',
    'template<class T>using R=const T&;template<class T>int f(R<T> x){return x;}int g(int x){return f(x);}',
    'template<class T>using P=T*;template<class T>struct H{P<T> p;};template<class T>int f(H<P<T>>*h){return **h->p;}int g(H<int*>*h){return f(h);}',
    'template<class T>using P=T*;template<class T>struct H{static int f(P<T> p){return *p;}};int g(int*p){return H<int>::f(p);}',
    'template<class T>using P=T*;template<class T>T f(P<T> p){return *p;}template<>int f(int*p){return 3;}int g(int*p){return f(p);}',
)
INVALID = (
    ('template<class T>using P=T*;template<class T>int f(P<T> p){return *p;}int g(int p){return f(p);}', 'cpp.no-viable-overload'),
    ('template<class T>struct B{using type=T;};template<class T>using B_t=typename B<T>::type;template<class T>B_t<T> f(B_t<T> p){return p;}int g(int p){return f(p);}', 'cpp.no-viable-overload'),
    ('template<class T,int N>struct A{T v[N];};template<class T>using A2=A<T,2>;template<class T>int f(A2<T>*a){return a->v[1];}int g(A<int,3>*a){return f(a);}', 'cpp.no-viable-overload'),
    ('template<class T>using P=T*;template<class T>int f(P<T> p){return 1;}template<class T>int f(T*p){return 2;}', 'cpp.redefinition'),
)
GAPS = (
    ('extern "C" int printf(const char *, ...);\ntemplate <class T> T plain(T x) { printf("abc\\\n"); return x; }\nint f(){return plain(1);}', 'cpp.unsupported.array-templates'),
    ('extern "C" int printf(const char *, ...);\ntemplate <class T> T plain(T x) { printf("%s\\\n","abc"); return x; }\nint f(){return plain(1);}', 'cpp.unsupported.array-templates'),
    ('namespace n{template<class T>using P=T*;}template<class T>int f(n::P<T> p){return *p;}int g(int*p){return f(p);}', 'cpp.unsupported.class-templates'),
    ('template<int N>using A=int[N];template<int N>int f(A<N>*p){return (*p)[0]+N;}int g(){int a[3]={1};return f(&a);}', 'cpp.unsupported.array-bound-analysis'),
    ('template<class T>using Fn=T(*)(T);template<class T>int f(Fn<T> p,T x){return p(x);}int h(int x){return x;}int g(){return f(h,3);}', 'cpp.unsupported.function-pointers'),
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
