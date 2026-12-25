"""Static data members that are floating constants or class objects, and members of
explicit specializations.

N4659 [class.static.data], [temp.expl.spec]/5, [dcl.constexpr]/9. NumPy's
umath_linalg.cpp keeps the constants of each element type in an explicitly
specialized `numeric_limits`. A constexpr member of floating type can be read
but not referred to. GAPS are valid C++17 that stays diagnosed; INVALID must be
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
    ('conditional-lvalues-of-constants', 111212, r'''
struct S { static constexpr int x = 1; static constexpr int y = 2; };
const int *address(bool b) { return &(b ? S::x : S::y); }
int read(bool b) { const int &r = b ? S::x : S::y; return r; }
bool same(bool b) { const int &r = b ? S::x : S::y; return &r == (b ? &S::x : &S::y); }
int cpp_test_entry() {
    return (address(false) == &S::y) * 20000 + (address(true) == &S::x) * 10000 + same(true) * 40000 + same(false) * 40000
         + *address(true) * 1000 + *address(false) * 100 + read(true) * 10 + read(false);
}
'''),
    # The conditional is an lvalue, so the reference sees the later store to z.
    ('conditional-lvalue-of-a-constant-and-an-object', 172, r'''
struct S { static constexpr int x = 1; };
int z = 5;
int read(bool b) { const int &r = b ? S::x : z; z = 7; return r; }
const int *address(bool b) { return &(b ? S::x : z); }
int cpp_test_entry() {
    int constant = read(true); z = 5; int object = read(false);
    return constant * 100 + object * 10 + (address(false) == &z) + (address(true) == &S::x);
}
'''),
    ('integral-template-default', 42, r'''
#include <cstddef>
template<typename T> struct Width {
    static constexpr std::size_t count = 1;
    static constexpr bool active = true;
    static constexpr T converted = 2;
};
static_assert(Width<int>::count == 1, "");
static_assert(Width<bool>::converted, "");
int cpp_test_entry() {
    return Width<long>::count + Width<char>::converted + Width<int>::active + 38;
}
'''),
    ('limits-of-each-type', 918168, r'''
template <typename T> struct limits;
static inline float below() { return -1.5f; }
static double count = 0;
static double step() { return ++count; }
struct Cf { float r, i; };
template <> struct limits<float> {
    static constexpr float one = 1.0f;
    static constexpr float zero = 0.0f;
    static constexpr float tenth = 0.1;
    static const float low;
    static const float nan;
};
template <> struct limits<double> {
    static constexpr double one = 1;
    static constexpr double zero = 0.0;
    static constexpr double tenth = 0.1;
    static const double low;
    static double moving;
};
template <> struct limits<Cf> {
    static constexpr Cf one = {1.0f, 0.0f};
    static constexpr Cf zero = {};
    static const Cf low;
    static const float table[2];
};
const float limits<float>::low = below();
const float limits<float>::nan = limits<float>::zero / limits<float>::zero;
const double limits<double>::low = step() + limits<float>::low;
double limits<double>::moving = limits<double>::low * 2;
const Cf limits<Cf>::low = {limits<float>::low, (float)step()};
const float limits<Cf>::table[] = {step() > 0 ? 3.f : 4.f, 5};
template <typename T> static T sign(T x) { return x < limits<T>::zero ? -limits<T>::one : limits<T>::one; }
template <typename T> static T select(int c) { return c ? limits<T>::one : limits<T>::tenth; }
template <typename T> static bool isnan(T x) { return !(x == x); }
struct Plain {
    static constexpr float f = 2.5f;
    static constexpr double d = f * 2;
    static constexpr double e = -d;
    static const Cf pair;
    static Cf open;
    int a[(int)f];
};
const Cf Plain::pair = {Plain::f, Plain::d};
Cf Plain::open;
static_assert(Plain::d == 5 && Plain::e < 0 && sizeof(Plain) == 8, "folded");
int cpp_test_entry() {
    float lows[] = {limits<float>::low, limits<Cf>::low.r, limits<Cf>::low.i, limits<Cf>::one.r, limits<Cf>::zero.i};
    long h = 0;
    for (int i = 0; i < 5; ++i) h = h * 13 + (long)(lows[i] * 4) + 20;
    h = h * 13 + (long)(sign(-2.5f) + sign(3.0) * 2) + 5;
    h = h * 13 + (long)(select<float>(1) * 10 + select<double>(0) * 1000);
    h = h % 1000003 * 13 + isnan(limits<float>::nan) + (long)(limits<double>::moving * 2) + 9;
    h = h * 13 + (long)(limits<Cf>::table[1] + limits<Cf>::table[0] * 2);
    h = h * 13 + (long)(Plain::f * 2 + Plain::d + Plain::e * 2) + 10;
    h = h % 1000003 * 13 + (long)(Plain::pair.r * 2 + Plain::pair.i) + (long)Plain::open.r;
    Plain::open.i = 4;
    const Cf *p = &Plain::pair;
    return (int)((h + (long)p->i + (long)Plain::open.i + (limits<float>::tenth == 0.1f)) % 1000003);
}
'''),
    ('in-unnamed-namespaces-internal-members', 129061842, r'''
namespace {
struct H {
static int count;
static const char *name;
static thread_local int each;
static int list[3];
static const int fixed = 6;
static int next() { return ++count + each++; } };
int H::count = 4;
const char *H::name = "xyz";
thread_local int H::each = 10;
int H::list[] = {1, 2, 3};
const int H::fixed;
struct Unused {
static int never; }; }
int cpp_test_entry() { H h; H::list[1] = 9;
const int *p = &H::fixed; return H::next() + H::next() * 100 + h.count * 10000 + H::name[1] + H::list[1] * 1000000 + sizeof(H::list) * 10000000 + *p; }
'''),
    ('in-unnamed-namespaces-internal-objects', 385385, r'''
namespace {
struct V { int a; };
int start() { return 8; }
class K {
static V v;
static int later;
static V w;
public: static int sum() { return v.a + later * 10 + w.a * 100; }
static K &get() {
static K k; return k; } };
V K::v = {5};
int K::later = start();
V K::w = {3}; }
int cpp_test_entry() { return K::sum() + K::get().sum() * 1000; }
'''),
    ('in-unnamed-namespaces-handler', 21, r'''
struct Handler { virtual ~Handler() {} virtual int run() { return 1; } };
struct Other : Handler { int run() override { return 2; } };
namespace {
class Thread { public: static Handler *get() { return handler_; }
static void set(Handler *h) { handler_ = h; } private: static thread_local Handler *handler_; };
thread_local Handler *Thread::handler_ = nullptr; }
int cpp_test_entry() { Other o;
int r = Thread::get() == nullptr; Thread::set(&o); return r + Thread::get()->run() * 10; }
'''),
    ('in-unnamed-namespaces-internal-reference', 6, r'''
namespace {
struct H {
static const int fixed = 6; };
const int H::fixed;
int get(const int &r) { return r; } }
int cpp_test_entry() { return get(H::fixed); }
'''),
    ('in-unnamed-namespaces-later-definition', 73, r'''
namespace {
struct H {
static int v;
static const int c = 3;
static int get() { return v; } };
const int *at() { return &H::c; } }
int cpp_test_entry() { return H::get() * 10 + *at(); }
namespace { int H::v = 7;
const int H::c; }
'''),
    ('in-unnamed-namespaces-unevaluated', 10, r'''
namespace {
struct H {
static int v; }; extern int w; }
int cpp_test_entry() { decltype(H::v) a = 1; return sizeof(H::v) + sizeof(w) + a + noexcept(H::v); }
'''),
)
ADMITTED = (
    'struct C{float r,i;};\nextern "C" int f(C a[], C *b);\nint g(C *p){return f(p,p);}',
    'struct C{float r,i;};\nint f(C a[3]){return (int)a[1].r;}\nint g(){C x[3]={{1,2},{3,4},{5,6}};return f(x);}',
    'template<class T> struct L;\ntemplate<> struct L<float>{static constexpr float one=1.0f;};\nconstexpr float L<float>::one;\nfloat g(){return L<float>::one;}',
    'struct C{float r,i;};\ntemplate<class T> struct L;\ntemplate<> struct L<C>{static constexpr C one={1.0f};static constexpr C m={-1.0f,0.0f};};\nconstexpr C L<C>::one;\nfloat g(){C c=L<C>::one;return c.r+L<C>::m.r;}',
    'template<class T> struct L;\ntemplate<> struct L<float>{static const float nan;};\nconst float L<float>::nan=2.0f;\nfloat g(){return L<float>::nan;}',
    'static inline float h(){const union{unsigned i;float f;}b={0x7fc00000u};return b.f;}\nstruct L{static const float nan;};\nconst float L::nan=h();\nfloat g(){return L::nan;}',
    'struct A{int a;long b;};\nstatic A mk(int x){return {x,2};}\nint g(){A a=mk(3);return a.a;}',
    'template<class T> struct B{using type=T;};\ntemplate<class T> using B_t=typename B<T>::type;\ntemplate<class T> struct P{T*a;B_t<T>*w;int n;};\nstatic int call(P<float>*p){return p->n;}\nstatic int call(P<double>*p){return p->n+1;}\nint g(){P<float> p;p.n=3;return call(&p);}',
    'template<class T> struct B{using type=T;};\ntemplate<class T> using B_t=typename B<T>::type;\ntemplate<class T> static B_t<T> f(T*p,int n){B_t<T> r=0;for(int i=0;i<n;i++)r+=p[i];return r;}\nint g(){double a[2]={1,2};return (int)f(a,2);}',
    'extern "C" int puts(const char*);\nint g(){puts(__FUNCTION__);puts(__func__);return 0;}',
    'static void *a[]={(void*)0,(void*)0};\nint g(){return a[0]==a[1];}',
    'static int ex(void*p){return p!=0;}\nstruct S{int s;void*v;};\nstatic S a[]={{2,(void*)ex},{0,0}};\nint g(){return a[0].v!=0;}',
    'struct M{struct{long r;}b;const char*n;long s;};\nstatic struct M m={{0},"x",3};\nM*g(){return &m;}',
    'template<class T> struct L;\ntemplate<> struct L<int>{static int x;static const int a[2];static const char*const n;};\nint L<int>::x;const int L<int>::a[]={1,2};const char*const L<int>::n="ab";\nint g(){return L<int>::x+L<int>::a[1]+L<int>::n[0];}',
    'namespace N{template<class T> struct L;\ntemplate<> struct L<int>{static int x;};}\nint N::L<int>::x=4;int g(){return N::L<int>::x;}',
    'struct S{static constexpr float x=1.5f;};float g(bool b){return b?S::x:2.5f;}',
    'struct S{static constexpr int x=1;};int z;int g(bool b){return b?S::x:z;}',
    'struct S{static constexpr int x=1;static constexpr int y=2;};void g(bool b){b?S::x:S::y;(b?S::x:S::y);}',
    'struct S{static constexpr int x=1;static constexpr int y=2;};int a[(true?S::x:S::y)+1];static_assert(sizeof a==8,"");',
    'struct S{static constexpr int x=1;static constexpr long y=2;};long g(bool b){return b?S::x:S::y;}',
    'struct S{static constexpr float x=1.5f;};static_assert(S::x>1&&S::x<2,"");',
    'struct S{static constexpr float x=1.5;static constexpr float y=x*2;};static_assert(S::y==3,"");',
    'struct S{static const int x;};const int S::x=2;int a[S::x];',
    'struct T;struct S{static T t;static const T u;};struct T{int a;};T S::t;const T S::u={3};int g(){return S::t.a+S::u.a;}',
    'struct T{int a;};struct S{static T u;static S s;int k;};S S::s={2};int g(){return S::s.k;}',
    'template<class T>struct L;template<>struct L<int>{static int x;int f(){return x;}};int L<int>::x=5;int g(){L<int> l;return l.f()+l.x;}',
    'struct S{static constexpr int x=1;static constexpr int y=2;};const int*g(bool b){return &(b?S::x:S::y);}',
    'struct S{static constexpr int x=1;static constexpr int y=2;};int g(bool b){const int&r=b?S::x:S::y;return r;}',
    'struct S{static constexpr int x=1;};int z;int g(bool b){const int&r=b?S::x:z;return r;}',
)
INVALID = (
    ('template<class T> struct L{static constexpr int x=3;};\nconstexpr int L<int>::x;\nint g(){return L<int>::x;}', 'cpp.unsupported.class-template-static-constant'),
    ('template<class T> struct L{static constexpr int x=3;};\nconstexpr long L<int>::x;\nint g(){return L<int>::x;}', 'cpp.conflicting-object-type'),
    ('template<class T> struct L{static constexpr int x=3;};\nconstexpr int L<int>::y;\nint g(){return L<int>::x;}', 'cpp.no-matching-member'),
    ('template<class T> struct L{static constexpr int x=3;};\nconst int L<int>::x=4;', 'cpp.unsupported.explicit-specializations'),
    ('template<class T> struct L;\ntemplate<> struct L<int>{static int x;};\nint L<int>::x;int L<int>::x;', 'cpp.redefinition'),
    ('template<class T> struct L;\ntemplate<> struct L<int>{static int x;};\nlong L<int>::x;', 'cpp.conflicting-object-type'),
    ('template<class T> struct L;\ntemplate<> struct L<int>{static const int x;};\nconst int L<int>::x;', 'cpp.const-initializer'),
    ('template<class T> struct L;\ntemplate<> struct L<int>{static int x;};\nstatic int L<int>::x;', 'cpp.invalid-member-storage'),
    ('template<class T> struct L;\ntemplate<> struct L<int>{static int x;};\nint L<int>::y=2;', 'cpp.no-matching-member'),
    ('template<class T> struct L;\ntemplate<> struct L<int>{static constexpr float x=1;};\nconstexpr float L<int>::x=1;', 'cpp.redefinition'),
    ('namespace N{template<class T> struct L;\ntemplate<> struct L<int>{static int x;};}\nnamespace M{int N::L<int>::x=4;}', 'cpp.member-definition-namespace'),
    ('template<class T> struct L{static int x;};\nint L<int>::x=4;', 'cpp.unsupported.explicit-specializations'),
    ('struct S{static constexpr int x=1;static constexpr int y=2;};void g(bool b){(b?S::x:S::y)=3;}', 'cpp.const-assignment'),
    ('struct S{static constexpr float x;};', 'cpp.unsupported.static-data-members'),
    ('float f();struct S{static constexpr float x=f();};', 'cpp.unsupported.static-data-members'),
    ('struct S{static const float x=1.5f;};', 'cpp.invalid-member-initializer'),
    ('struct S{static const float x;};const float S::x=1.5f;constexpr float y=S::x;', 'cpp.unsupported.static-initialization-analysis'),
    ('struct S{static const float x;};const float S::x;', 'cpp.const-initializer'),
    ('struct T;struct S{static T t;};T S::t;', 'cpp.incomplete-class'),
    ('struct T{int a;};struct S{static const T u;};const T S::u;', 'cpp.const-initializer'),
    ('struct T{int a;};struct S{static T u;};T S::u={1};T S::u={2};', 'cpp.redefinition'),
    ('struct T{int a;};struct S{static T u;};int S::u=1;', 'cpp.conflicting-object-type'),
    ('struct T{int a;};class S{static T u;};T S::u={1};int g(){return S::u.a;}', 'cpp.member-access'),
    ('template<class T>struct L;template<>struct L<int>{static const int x;};template<>const int L<int>::x=2;', 'cpp.invalid-explicit-specialization'),
    ('template<class T>struct L;template<>struct L<int>{static int x;};namespace N{int L<int>::x=2;}', 'cpp.member-definition-namespace'),
    ('template<class T,class U>struct L;template<class T>struct L<T,int>{static int x;};int L<char,int>::x=2;', 'cpp.unsupported.explicit-specializations'),
)
GAPS = (
    ('template<class T> struct L;\ntemplate<> struct L<int>{static const float x;};\nconstexpr float L<int>::x=1;float g(){return L<int>::x;}', 'cpp.unsupported.inline-variables'),
    ('struct S{static constexpr float x=1.5f;};const float*p=&S::x;', 'cpp.unsupported.static-data-members'),
    ('struct S{static constexpr float x=1.5f;};float f(const float&r){return r;}float g(){return f(S::x);}', 'cpp.unsupported.static-data-members'),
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
