"""Function templates that dispatch on tags, executed and compared with a reference compiler.

N4659 [temp.param]/9, [temp.arg.explicit]/3, [temp.dep.candidate]. NumPy's
clip.cpp takes `class T = typename Tag::type`, passes `Tag{}` and
`std::is_base_of<...>{}` to overloads, and calls compiler builtins on `T`.
ADMITTED also pins forms that moved to instantiation-time binding. GAPS are
valid C++17 that stays diagnosed; INVALID must be rejected by both compilers.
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
    ('tags', 52532456, '''
#include <type_traits>
struct integral_tag {};
struct floating_tag {};
struct int_tag : integral_tag { using type = int; };
struct double_tag : floating_tag { using type = double; };
typedef struct { double re, im; } Pair;
struct pair_tag { using type = Pair; };
template <class T> T low(T a, T b, integral_tag const &) { return a < b ? a : b; }
template <class T> T low(T a, T b, floating_tag const &) { return __builtin_isnan(a) ? a : a < b ? a : b; }
Pair low(Pair a, Pair b, pair_tag const &) { return a.re < b.re ? (a) : (b); }
template <class Tag, class T = typename Tag::type> T least(T const &a, T const &b) { return low(a, b, Tag{}); }
template <class T> T bounded(T value, T limit, std::true_type) { return value < limit ? limit : value; }
template <class T> T bounded(T value, T limit, std::false_type) { return limit; }
template <class Tag, class T> T clip(T const &value, T const &limit) {
    return bounded(value, limit, std::is_base_of<integral_tag, Tag>{});
}
template <class Tag, class T = typename Tag::type>
static inline void loop(char **args, long count, long step, std::false_type) {
    T limit = *(T *)args[1];
    char *in = args[0], *out = args[2];
    for (long i = 0; i < count; i++, in += step, out += step) *(T *)out = least<Tag>(*(T *)in, limit);
}
template <class Tag, class T = typename Tag::type>
static inline void loop(char **args, long count, long step, std::true_type) {
    loop<Tag>(args, count, step, std::false_type{});
}
template <class Tag, class T = typename Tag::type> static void run(char **args, long count) {
    return loop<Tag>(args, count, sizeof(T), std::is_base_of<floating_tag, Tag>{});
}
extern "C" void clip_int(char **args, long count) { return run<int_tag>(args, count); }
extern "C" void clip_double(char **args, long count) { return run<double_tag>(args, count); }
extern "C" void clip_pair(char **args, long count) { return run<pair_tag>(args, count); }
int cpp_test_entry() {
    int numbers[3] = {7, 2, 9}, bound = 5, whole[3];
    double zero = 0, values[3] = {zero / zero, 1.5, 8}, most = 4, part[3];
    Pair pairs[2], top, chosen[2];
    pairs[0].re = 1; pairs[0].im = 2; pairs[1].re = 6; pairs[1].im = 7; top.re = 3; top.im = 4;
    char *a[3] = {(char *)numbers, (char *)&bound, (char *)whole};
    char *b[3] = {(char *)values, (char *)&most, (char *)part};
    char *c[3] = {(char *)pairs, (char *)&top, (char *)chosen};
    clip_int(a, 3); clip_double(b, 3); clip_pair(c, 2);
    int total = whole[0] * 100 + whole[1] * 10 + whole[2];                        // 525
    total = total * 10 + (part[0] != part[0]) + (part[1] == 1.5) + (part[2] == 4); // 3
    total = total * 100 + int(chosen[0].im) * 10 + int(chosen[1].im);             // 24
    return total * 100 + clip<int_tag>(1, 5) * 10 + clip<double_tag>(1, 6);       // 56
}
'''),
    ('deduced-tags-and-const-parameters', 34541, '''
struct E {}; struct F {};
int kind(E) { return 1; }
int kind(F) { return 2; }
template <class T> int second(T, int a) { return a; }
template <class T> int read(T const a) { return a; }
template <class T> T product(T const a, T b) { T const c = a * b; b = c; return b; }
template <class T> int tagged(T const tag, int a) { return kind(tag) * 10 + second(tag, a); }
int cpp_test_entry() {
    return second(E{}, 3) * 10000 + read(4) * 1000 + int(product(2.5, 2.0)) * 100 + tagged(E{}, 5) + tagged(F{}, 6);
}
'''),
)
ADMITTED = (
    'struct S{template<class T>struct Tag{};};template<class T>int f(S::Tag<T>){return 1;}int run(){return f(S::Tag<int>());}',
    'template<class T>constexpr int g(T a,const int&c){return a+c;}int run(){int b[g(3,4)];return sizeof b;}',
    "struct D{using type=int;};template<class G,class T=typename G::type>int f(T const&a){return sizeof(T);}int run(){return f<D>(3)*10+f<D,char>('a');}",
    'template<class G,class T=typename G::type>int f(T const&a){return 1;}int run(){return f<int>(3);}',
    'struct D{using type=int;};template<class G,class T=const typename G::type>int f(T*a){return *a;}int run(){int x=4;return f<D>(&x);}',
    'struct D{using type=int;};template<class G,class T=typename G::type>T f(){return T();}int run(){return f<D>()+1;}',
    'struct D{using type=int;};template<class G,class T=typename G::type>T f(T a){return a;}int run(){return f<D>(3.7);}',
    'struct E{};template<class T>int f(T const&,int a){return a;}int run(){return f(E{},3);}',
    'struct E{};template<class T>int f(T*,E,int a){return a;}int run(){int x;return f(&x,E{},3);}',
    'struct E{};template<class T>T*f(T*p,E e,int a){E*q=&e;return q?p+a:p;}int run(){int x[4]={1,2,3,4};return *f(x,E{},3);}',
    'struct E{};struct F{};template<class T>int f(T const&a,E){return a;}template<class T>int f(T const&a,F){return a+1;}template<class T,class G>int g(T const&a){return f(a,G{});}int run(){return g<int,E>(3)*10+g<int,F>(3);}',
    'struct E{int v;};template<class T>int g(){return T{}.v;}int run(){return g<E>();}',
    'template<class T>int h(T const&a){return a+1;}template<class T>int g(T const&a){return h<T>(a);}int run(){return g(3);}',
    'template<class T>int h(T const&a);template<class T>int g(T const&a){return h<T>(a);}template<class T>int h(T const&a){return a+2;}int run(){return g(3);}',
    'template<class T>int g(T a){return __builtin_nosuch(a);}int run(){return 1;}',
    'struct C{int v;};template<class T>int f(T const&a,const C&c){return a+c.v;}int run(){C c;c.v=3;return f(4,c);}',
    'struct C{int v;};template<class T>int f(T const&a,C const&c){return a+c.v;}int run(){C c;c.v=3;return f(4,c);}',
    'struct C{int v;};template<class T>int f(T*a,C c){c.v++;return *a+c.v;}int run(){C c;c.v=3;int x=4;return f(&x,c)*10+c.v;}',
    'struct C{int v;};template<class T>int f(T const&a,int const&c){return a+c;}int run(){return f(4,3);}',
    'struct B{};struct D:B{};template<class T>int f(T*,B const&){return 1;}template<class T>int f(T*,D const&){return 2;}int run(){int x;D d;B b;return f(&x,d)*10+f(&x,b);}',
    'struct B{};struct D:B{};template<class T>int f(T const&,B){return 1;}template<class T>int f(T const&,D){return 2;}int run(){D d;B b;return f(3,d)*10+f(3,b);}',
    'struct B{};struct D:B{};template<class T>int f(T const&,B){return 1;}int f(int,D){return 2;}int run(){D d;B b;return f(3,d)*10+f(3,b);}',
    'struct B{};struct D:B{};template<class T>int f(T const&a){return 1;}int f(B const&){return 2;}int run(){D d;B b;return f(d)*10+f(b);}',
    'struct E{};template<class T>T const&f(T const&a,E){return a;}int run(){int x=3;return &f(x,E{})==&x;}',
    'struct D{};template<class G,class T=typename G::type>T f(T const&a,T const&b){return a+b;}int run(){return f<D>(3,4);}',
    'struct D{private:using type=int;};template<class G,class T=typename G::type>int f(T const&a){return 1;}int run(){return f<D>(3);}',
    'struct D{static int type;};template<class G,class T=typename G::type>int f(T const&a){return 1;}int run(){return f<D>(3);}',
    'template<class T>T g(T a){return __builtin_expect(a>T(3),1)?a:T(3);}int run(){return g(5)*10+g(1);}',
    'template<class T>T h(T a){return a+1;}template<class T>T g(T a){return h<T>(a);}int run(){return g(3);}',
    'template<class T>T h(const T&a){return a+1;}template<class T>T g(T a){return h<T>(a);}int run(){return g(3);}',
    'template<class T>struct S{T v;};template<class T>int g(const S<T>&s){return s.v;}int run(){S<int> s;s.v=3;return g(s);}',
    'struct C{int v;};template<class T>int g(T a,const C&c){return a+c.v;}int run(){C c;c.v=3;return g(1,c);}',
    'template<class T>int g(T a,const int&c){return a+c;}int run(){return g(3,4);}',
    'template<class T>void sw(T&a,T&b){T t=a;a=b;b=t;}int run(){int a=1,b=2;sw(a,b);return a*10+b;}',
    'struct E{};template<class T>int f(E,T const&a){return a;}template<>int f<int>(E,int const&a){return a+1;}int run(){return f(E{},3);}',
    'struct D{using type=int;};template<class G,class T=typename G::type>struct X{T v;};int run(){X<D> x;x.v=3;return x.v;}',
    'struct E{};template<class T>int g(){return sizeof(T{});}int run(){return g<E>()+g<int>();}',
    'template<class T>int g(){return T{};}int run(){return g<int>()+g<char>()+3;}',
    'struct D{using type=int;};template<class G,class T=typename G::type*>int f(T const&a){return *a;}int run(){int x=4;return f<D>(&x);}',
    'struct E{};template<class T>int f(T,int a){return a;}int run(){return f(E{},3);}',
    'template<class T>int g(T const a){return a;}int run(){return g(4);}',
)
INVALID = (
    ('template<class T>int g(T const a){a=1;return a;}int run(){return g(4);}', 'cpp.const-assignment'),
    ('struct E{};struct F{};template<class T>int f(T,T){return 1;}int run(){return f(E{},F{});}', 'cpp.no-viable-overload'),
    ('struct D{using type=int;};template<class T=typename G::type,class G=int>int f(T const&a){return 1;}int run(){return 1;}', 'cpp.not-a-namespace'),
    ('template<class T>int g(T const&a){return h<T>(a);}template<class T>int h(T const&a){return a+2;}int run(){return g(3);}', 'cpp.undeclared'),
)
GAPS = (
    ('struct A { template <class U> struct In { }; }; template <class T> int f(typename T::template In<int> *x) { return 1; } int run() { A::In<int> i; return f<A>(&i); }', 'cpp.unsupported.templates'),
)


def units(source, target='arm64-apple-darwin'):
    return (('tags.cpp', preprocess_cpp(source, target_triple=target, source_name='tags.cpp')),)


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
    assert run_reference_cpp((('tags.cpp', source),), tmp_path) == expected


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
