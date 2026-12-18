"""Addresses of function template specializations and templates that another unit defines.

N4659 [over.over]/4, [temp.names]/4-5, [temp.explicit]. NumPy's quicksort
declares its SIMD kernels as templates, takes the address of
`np::highway::qsort_simd::template QSort<T>` and calls it through a pointer.
The kernels are explicit instantiations in other units, so the names must be
those of the reference compiler. GAPS are valid C++17 that stays diagnosed;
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

USE = '''
#include <stdint.h>
typedef int64_t wide;
typedef uint64_t uwide;
struct Half { unsigned short bits; };
template <class T> struct Width { using Type = T; };
template <> struct Width<long> { using Type = wide; };
template <> struct Width<unsigned long> { using Type = uwide; };
namespace simd { namespace inner {
template <typename T> void sort(T *values, long count);
template <typename T> void sort(T *values, long count);
template <typename T> T *find(const T *values, long count, const T &key);
template <typename T, int N> long sum(T *values);
} }
int enabled;
extern "C" int features(int wanted) { return enabled & wanted; }
template <typename T> inline bool dispatch(T *start, long num) {
    using TF = typename Width<T>::Type;
    void (*call)(TF *, long) = nullptr;
    if constexpr (sizeof(T) == sizeof(short)) {
        (features(1)) ? (void)(call = simd::inner::template sort<TF>) : ((void)0);
    }
    else if constexpr (sizeof(T) == sizeof(int) || sizeof(T) == sizeof(long)) {
        (features(2)) ? (void)(call = simd::inner::template sort<TF>) : ((void)0);
    }
    if (call) { (*call)(reinterpret_cast<TF *>(start), num); return true; }
    return false;
}
template <typename T> static long order(const T *values, long n) { long r = 0; for (long i = 0; i < n;
    i++) r = r * 7 + (long)values[i]; return r; }
template <typename T> static long check(int on) {
    enabled = on;
    T values[5]; for (int i = 0; i < 5; i++) values[i] = (T)((i * 3 + 2) % 5);
    long first = order(values, 5);
    bool used = dispatch(values, 5);
    return first * 3 + order(values, 5) * 5 + (used ? 1 : 0);
}
int cpp_test_entry() {
    long r = 0;
    for (int on = 0; on < 4; on++) {
        r = r * 31 + check<short>(on); r = r * 31 + check<unsigned short>(on); r = r * 31 + check<int>(on);
        r = r * 31 + check<float>(on); r = r * 31 + check<long>(on); r = r * 31 + check<unsigned long>(on);
        r = r * 31 + check<double>(on); r = r * 31 + check<unsigned char>(on); r = r % 1000003;
    }
    Half halves[3]; halves[0].bits = 7; halves[1].bits = 3; halves[2].bits = 5;
    enabled = 1; bool used = dispatch(halves, 3);
    r = r * 31 + halves[0].bits * 100 + halves[1].bits * 10 + halves[2].bits + (used ? 1000 : 0);
    int data[4] = {4, 8, 15, 16};
    int high = 15, low = 8;
    int *(*find)(const int *, long, const int &) = &simd::inner::find<int>;
    r = r * 31 + (find(data, 4, high) - data) + (simd::inner::template find<int>(data, 4, low) - data);
    long (*sum)(int *) = simd::inner::sum<int, 3>;
    r = r * 31 + sum(data) + simd::inner::sum<int, 4>(data);
    return (int)(r % 1000003);
}
'''
DEFINE = '''
#include <stdint.h>
typedef int64_t wide;
typedef uint64_t uwide;
struct Half { unsigned short bits; };
static inline bool before(const Half &a, const Half &b) { return a.bits < b.bits; }
template <typename T> static inline bool before(const T &a, const T &b) { return a < b; }
namespace simd { namespace inner {
template <typename T> void sort(T *values, long count) {
    for (long i = 1; i < count; i++) for (long j = i; j > 0 && before(values[j], values[j - 1]); j--) {
        T t = values[j]; values[j] = values[j - 1]; values[j - 1] = t; }
}
template <typename T> T *find(const T *values, long count, const T &key) { for (long i = 0; i < count;
    i++) if (values[i] == key) return (T *)&values[i]; return 0; }
template <typename T, int N> long sum(T *values) { long r = 0; for (int i = 0; i < N; i++) r += values[i];
    return r; }
template void sort<short>(short *, long);
template void sort<unsigned short>(unsigned short *, long);
template void sort<int>(int *, long);
template void sort<float>(float *, long);
template void sort<double>(double *, long);
template void sort<wide>(wide *, long);
template void sort<uwide>(uwide *, long);
template void sort<Half>(Half *, long);
template int *find<int>(const int *, long, const int &);
template long sum<int, 3>(int *);
template long sum<int, 4>(int *);
} }
'''
PROGRAMS = (
    ('addresses', 432103, '''
template <class T> int next(T *p) { return (int)*p + 1; }
template <class T> T twice(T p) { return p * 2; }
template <int N> int number() { return N; }
template <class T, class U> int both(T *p, U u) { return (int)*p * 10 + (int)u; }
template <class T> inline int outer(T *x) { int (*g)(T *) = next<T>; return g(x) * 3; }
template <class T> int later(T *p);
struct Tag { using type = long; };
template <class T> int member(typename T::type *p) { return (int)*p - 1; }
namespace a { namespace b { template <class T> int deep(const T &p) { return (int)p + 7; }
    template <class T> struct Box { T v; }; } }
int (*table[2])(int *) = {next<int>, &next<int>};
double (*chosen)(double) = twice<double>;
static int calls;
static int apply(int (*g)(int *), int *x) { calls++; return g(x); }
int cpp_test_entry() {
    int x = 6; long y = 40; long long z = 900; short s = 5; double d = 2.75;
    int r = 0;
    int (*g)(int *) = next<int>; r = r * 7 + g(&x);
    g = &next<int>; r = r * 7 + (*g)(&x);
    r = r * 7 + (next<long>)(&y) + (*next<long long>)(&z) + (&next<short>)(&s);
    r = r * 7 + apply(next<int>, &x) + apply(&next<int>, &x) + calls;
    r = r * 7 + table[0](&x) + table[1](&x) + (table[0] == table[1]) + (g == table[1]);
    r = r * 7 + (int)chosen(d) + (chosen == twice<double> ? 1 : 0);
    int (*n)() = number<7>; int (*m)() = number<-3>; r = r * 7 + n() * 100 + m() + (n != m);
    int (*both_)(int *, long) = both<int, long>; r = r * 7 + both_(&x, 3);
    r = r * 7 + outer(&x) + outer(&y);
    int (*l)(int *) = later<int>; r = r % 1000003 * 7 + l(&x) + later(&y);
    int (*t)(long *) = member<Tag>; r = r * 7 + t(&y) + member<Tag>(&y);
    int (*deep)(const int &) = a::b::template deep<int>;
        r = r % 1000003 * 7 + deep(4) + a::b::template deep<short>(s) + ::a::b::template deep<char>('a');
    a::b::template Box<int> box{31}; r = r * 7 + box.v;
    int hits = 0; (hits == 0) ? (void)(g = next<int>, hits = 5) : ((void)0); r = r * 7 + hits + g(&x);
    bool truth = next<int>; r = r * 7 + truth + !next<int>;
    next<int>; (void)&next<int>;
    return r % 1000003 + (int)sizeof(&next<int>);
}
template <class T> int later(T *p) { return (int)*p * 11; }
'''''),
    ('two-units', 330564, USE),
)
ADMITTED = (
    'template<class T> int f(T *p); int run(){int (*g)(int*)=f<int>;return g!=nullptr;} template<class T> int f(T *p){return *p;} ',
    'namespace a{template<class T> int f(T *p){return *p+1;}} int run(){int (*g)(int*)=a::template f<int>;int x=4;return g(&x);}',
    'namespace a{template<class T> int f(T *p){return *p+1;}} int run(){int x=4;return a::template f<int>(&x);}',
    'namespace a{template<class T> struct B{T v;};} int run(){a::template B<int> b{5};return b.v;}',
    'template<class T> int f(T *p){return *p+1;} int run(){f<int>;return 3;}',
    'template<class T> int f(T *p){return *p+1;} int run(){(void)f<int>;return 3;}',
    'template<class T> int f(T *p){return *p+1;} int run(){return sizeof(&f<int>);}',
    'template<class T> int f(T *p){return *p+1;} int apply(int (*g)(int*),int *x){return g(x);} int run(){int x=6;return apply(f<int>,&x)+apply(&f<int>,&x);}',
    'template<class T> int f(T *p){return *p+1;} int (*table[2])(int*)={f<int>,&f<int>}; int run(){int x=6;return table[0](&x)+table[1](&x);}',
    'template<class T> int f(T *p){return *p+1;} int run(){bool b=f<int>;return b;}',
    'template<class T> int f(T *p){return *p+1;} int run(){int c=0;(c==0)?(void)(c=f<int>!=nullptr):((void)0);return c;}',
    'template<class T> int f(typename T::type *p){return *p+1;} struct A{using type=int;}; int run(){int (*g)(int*)=f<A>;int x=4;return g(&x);}',
    'template<class T> int f(const T &p){return p+1;} int run(){int (*g)(const int&)=f<int>;return g(4);}',
    'template<class T> int f(T *p){return *p+1;} template<class T> inline int outer(T *x){int (*g)(T*)=f<T>;return g(x);} int run(){int x=1;return outer(&x);}',
    'template<class T> int f(T *p){return *p+1;} template<class T> int outer(T x){int (*g)(T*)=f<T>;return g(&x);} int run(){return outer(1);}',
    'template<class T> int f(T *p){return *p+1;} template<class T> int f(T *p); int run(){int x=3;return f(&x);}',
    'template<class T> int f(T *p); template<class T> int f(T *p); template<class T> int f(T *p){return *p+1;} int run(){int x=3;return f(&x);}',
    'template<class T> int f(T *p); int f(int *p){return *p+9;} int run(){int x=3;return f(&x);}',
    'template<class T> int f(T *p); int f(long *p){return int(*p)+9;} int run(){long x=3;return f(&x);}',
    'template<class T> T *f(T *p); int run(){return 3;}',
    'template<class T> void f(T *p); int run(){return sizeof(f((int*)0),1);}',
    'template<class T> int f(T *p); int run(){return int(sizeof(f((int*)0)));}',
    'template<class T> T f(T *p); int run(){return int(sizeof(f((long*)0)));}',
    'template<class T> int g(T*); struct D{int *p;~D(){*p=1;}}; int run(){int x=3;{D d{&x};g(&x);}return x;}',
    'template<class T> int g(T*); struct D{int *p;~D(){*p=1;}}; int run(){int x=3;{D d{&x};int (*h)(int*)=g<int>;h(&x);}return x;}',
    'template<class T> int g(T*); namespace n{enum E{a,b};} int run(){n::E e=n::b;return g(&e);}',
    'template<class T> int g(const T*,const T&); int run(){int x=1;return g(&x,x);}',
    'template<class T> int g(T*)  ; template<class T> int g(T*,T*); int run(){int x=1;return g(&x)+g(&x,&x);}',
    'template<class T> __attribute__((visibility("hidden"))) int g(T*); int run(){int x=1;return g(&x);}',
    'template<class T> struct H; template<class T> int g(H<T>*); int run(){return g((H<int>*)0);}',
    'template<class T> struct H{T v;}; template<class T> int g(H<T>*); int run(){H<int> h{3};return g(&h);}',
    'template<class T> int g(T*); int (*table)(int*)=g<int>; int run(){return table!=nullptr;}',
    'template<class T> int g(T*); template<class T> int h(T *p){return g(p);} int run(){int x=1;return h(&x);}',
    'template<int N> int f(int*p){return N;} template<class T> int f(T*p){return 1;} int run(){int(*g)(int*)=f<int>;return g!=nullptr;}',
    'template<int N> int f(int*p){return N;} template<class T> int f(T*p){return 1;} int run(){int(*g)(int*)=f<5>;return g!=nullptr;}',
    'template<int N> int f(int*p){return N;} template<class T> int f(T*p){return 1;} int run(){int x;return f<5>(&x)+f<int>(&x);}',
    'namespace a{template<class T>struct H{using type=T;};} int run(){typename a::template H<int>::type x=3;return x;}',
    'namespace a{template<class T>struct H{static int f(){return 4;}};} int run(){return a::template H<int>::f();}',
    'namespace a{template<class T> int f(T*p){return 1;}} int run(){int x;return ::a::template f<int>(&x);}',
    'namespace a{template<class T> int f(T*p){return 1;}} using namespace a; int run(){int(*g)(int*)=f<int>;return g!=nullptr;}',
    'namespace a{template<class T> int f(T*p){return 1;}} using a::f; int run(){int(*g)(int*)=f<int>;return g!=nullptr;}',
    'namespace a{template<class T> int f(T*p){return 1;}} namespace b=a; int run(){int(*g)(int*)=b::template f<int>;return g!=nullptr;}',
    'template<class T> int f(T*p){return 1;} int run(){int(*g)(int*)=(f<int>);return g!=nullptr;}',
    'template<class T> int f(T*p){return 1;} int run(){int(*g)(int*)=&(f<int>);return g!=nullptr;}',
    'template<class T> int f(const T*p){return 1;} int run(){int(*g)(const int*)=f<int>;return g!=nullptr;}',
    'template<class T> int f(T*p){return 1;} int run(){switch(1){case 1:return (bool)f<int>;}return 0;}',
    'template<class T> int f(T*p){return 1;} int run(){return f<int> ? 2:3;}',
    'template<class T> int f(T*p){return 1;} int run(){return (true?f<int>:f<int>)!=nullptr;}',
    'template<class T> int f(T*p){return 1;} int run(){return (true?f<int>:nullptr)!=nullptr;}',
    'template<class T> T f(T*p); int run(){return f<void>!=nullptr;}',
    'template<class T> int g(T*); template<> int g<int>(int*p){return *p;} int run(){int x=1;return g(&x);}',
)
INVALID = (
    ('template<class T> int f(T *p){return *p+1;} int run(){int (*g)(long*)=f<int>;return g!=nullptr;}', 'cpp.invalid-conversion'),
    ('template<class T> int f(T *p){return *p+1;} int run(){void *g=f<int>;return g!=nullptr;}', 'cpp.invalid-conversion'),
    ('namespace a{int f(int *p){return *p+1;}} int run(){int (*g)(int*)=a::template f<int>;int x=4;return g(&x);}', 'cpp.invalid-template-name'),
    ('namespace a{template<class T> int f(T *p){return *p+1;}} int run(){int x=4;return a::template f(&x);}', 'cpp.invalid-template-name'),
    ('namespace a{int v;} int run(){return a::template v;}', 'cpp.invalid-template-name'),
    ('template<class T> int f(T *p){return *p+1;} int run(){return sizeof(f<int>);}', 'cpp.invalid-sizeof'),
    ('template<class T> int f(T *p){return *p+1;} int run(){return f<int,int>!=nullptr;}', 'cpp.no-matching-function'),
    ('template<class T> int f(typename T::type *p){return *p+1;} int run(){int (*g)(int*)=f<int>;int x=4;return g(&x);}', 'cpp.no-matching-function'),
    ('template<class T> int f(T *p)=delete; int run(){int (*g)(int*)=f<int>;return g!=nullptr;}', 'cpp.template-definition'),
    ('template<class T> int f(T*p){return 1;} int run(){return f<3>!=nullptr;}', 'cpp.template-argument-kind'),
    ('template<int N> int f(int*p){return N;} int run(){return f<int>!=nullptr;}', 'cpp.template-argument-kind'),
    ('namespace a{template<class T>struct H{T v;};} int run(){a::template H h;return 1;}', 'cpp.invalid-template-name'),
    ('template<class T> int f(T*p){return 1;} int run(){const int(*g)(int*)=f<int>;return g!=nullptr;}', 'cpp.invalid-conversion'),
    ('template<class T> int f(const T*p){return 1;} int run(){int(*g)(int*)=f<int>;return g!=nullptr;}', 'cpp.invalid-conversion'),
    ('template<class T> int f(T*p){return 1;} int run(){f<int> =nullptr;return 1;}', 'cpp.invalid-conversion'),
    ('template<class T> int f(T*p){return 1;} int run(){return f<int&>!=nullptr;}', 'cpp.invalid-reference-type'),
    ('template<class T> T f(T*p){return *p;} int run(){return f<void>!=nullptr;}', 'cpp.invalid-dereference'),
)
UNDEFINED = (
    'template<class T> static int f(T *p); int run(){int (*g)(int*)=f<int>;return g!=nullptr;}',
    'template<class T> inline int f(T *p); int run(){int (*g)(int*)=f<int>;return g!=nullptr;}',
)
GAPS = (
    ('template<class T> int f(T p){return p+1;} int run(){int (*g)(int)=f;return g(4);}', 'cpp.unsupported.function-pointers'),
    ('template<class T,class U> int f(T *p,U u){return *p+int(u);} int run(){int (*g)(int*,long)=f<int>;int x=4;return g(&x,3);}', 'cpp.unsupported.template-id-values'),
    ('template<class T> int f(T *p){return *p+1;} template<class T> int f(T *p,int n){return *p+n;} int run(){int (*g)(int*,int)=f<int>;int x=4;return g(&x,7);}', 'cpp.unsupported.template-id-values'),
    ('template<class T> int f(T *p) noexcept; int run(){int (*g)(int*)=f<int>;return g!=nullptr;}', 'cpp.unsupported.exceptions'),
    ('template<class T> struct S{static int f(T *p){return *p+1;}}; int run(){int (*g)(int*)=S<int>::f;int x=3;return g(&x);}', 'cpp.unsupported.class-templates'),
    ('struct S{template<class T> static int f(T *p){return *p+1;}}; int run(){int (*g)(int*)=S::f<int>;int x=3;return g(&x);}', 'cpp.unsupported.template-id-values'),
    ('struct S{template<class T> static int f(T *p){return *p+1;}}; int run(){int (*g)(int*)=S::template f<int>;int x=3;return g(&x);}', 'cpp.unsupported.template-id-values'),
    ('template<class T> int f(T *p=nullptr); int run(){return 3;}', 'cpp.unsupported.default-argument-context'),
    ('template<class T=int> int f(T *p); int run(){return 3;}', 'cpp.unsupported.template-default-arguments'),
    ('template<class T> extern int f(T *p); int run(){return 3;}', 'cpp.unsupported.function-storage'),
    ('template<class T>struct H{T v;}; int run(){::template H<int> h;h.v=3;return h.v;}', 'cpp.unsupported.templates'),
    ('template<class T> int f(T*p){return 1;} int run(){int(&g)(int*)=f<int>;return 1;}', 'cpp.unsupported.references'),
    ('template<class T> int f(T*p){return 1;} int run(){return static_cast<int(*)(int*)>(f<int>)!=nullptr;}', 'cpp.unsupported.function-pointers'),
    ('template<class T> int f(T*p){return 1;} int run(){return reinterpret_cast<long>(f<int>)!=0;}', 'cpp.unsupported.function-pointers'),
    ('template<class T> int g(T*,int(*)(T)); int run(){return 1;}', 'cpp.unsupported.function-pointers'),
    ('template<class T> int g(T*); int run(){static int (*table)(int*)=&g<int>;return table!=nullptr;}', 'cpp.unsupported.static-initialization-analysis'),
)


def units(source, target='arm64-apple-darwin'):
    rows = [('use.cpp', source)] + ([('define.cpp', DEFINE)] if source is USE else [])
    return tuple((name, preprocess_cpp(text, target_triple=target, source_name=name)) for name, text in rows)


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
    rows = (('use.cpp', source), ('define.cpp', DEFINE)) if source is USE else (('use.cpp', source),)
    assert run_reference_cpp(rows, tmp_path) == expected


@pytest.mark.parametrize('source', ADMITTED)
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(source)


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects(units(source), tmp_path)
    assert rejected is not valid, output


@pytest.mark.parametrize('source', UNDEFINED)
def test_a_template_that_no_other_unit_can_define_needs_a_definition(source):
    """[basic.def.odr]/4: clang only warns here, and the link fails."""
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == 'cpp.template-definition'


@pytest.mark.parametrize('target,code', (('arm64-apple-darwin', 'x'), ('x86_64-unknown-linux-gnu', 'l')))
def test_both_units_name_the_kernel_of_a_fixed_width_type_alike(target, code):
    for name, text in units(USE, target):
        parser = CppParser(target_triple=target)
        parser.parse(text, name)
        names = {getattr(entry.value, 'c_name', None) for entry in parser.instance_registry.entries.values()}
        assert '_ZN4simd5inner4sortI' + code + 'EEvPT_l' in names
