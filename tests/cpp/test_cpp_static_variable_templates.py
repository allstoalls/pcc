"""Variable templates with internal linkage: `template<typename T> static S v[] = {...};`.

N4659 [temp]/1, [temp.inst]/6, [basic.start.static]. NumPy's casts.cpp has one
array of slots for each pair of types. A use instantiates the type and the
constant initializer. GAPS are valid C++17 that stays diagnosed; INVALID must
be rejected by both compilers.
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
    ('slots-constants-and-counters', 1018076067, r'''
enum Kind { SMALL = 2, LARGE = 70 };
enum class Mode : unsigned char { OFF, ON = 9 };
struct Slot { int id; void *function; };
typedef long (*Function)(const void *, int);
template <Kind kind> static int tag(int x) { return x + kind; }
template <typename T, typename Wide, Kind kind>
static Wide total(const void *data, int count) {
    const T *values = (const T *)data;
    Wide result = 0;
    for (int i = 0; i < count; ++i) { result += values[i]; }
    return result * (int)kind;
}
// The initializer names functions of the same arguments.
template <typename T, typename Wide, Kind kind>
static Slot slots[] = {
    {(int)kind, (void *)&total<T, Wide, kind>},
    {sizeof(T), (void *)tag<kind>},
    {0, nullptr},
};
template <typename T, typename Wide, Kind kind>
static Slot *table() { return slots<T, Wide, kind>; }
static long run(const Slot *slot, const void *data, int count) {
    Function function = (Function)slot[0].function;
    int (*named)(int) = (int (*)(int))slot[1].function;
    return function(data, count) + named(slot[0].id) + slot[1].id + (slot[2].function == nullptr);
}
namespace inner {
template <typename T, int N = 3> static const T limits[N] = {N, N + 1};
namespace { template <typename T> static T counter; }
template <typename T> static T *where = &counter<T>;
int bump() { return ++counter<int> + (int)++counter<long> * 10 + (where<int> == &counter<int>) * 100; }
}
template <typename T> static const int width = sizeof(T) * 8;
template <Mode mode> static const char *names[] = {"off", "on"};
template <Mode mode> static const int flags[] = {mode == Mode::ON, mode == Mode::ON ? 30 : 40};
template <typename T> static const char *labels[2] = {"first", "second"};
static int increment(int x) { return x + 1; }
struct Step { int (*function)(int); int scale; };
template <int (*first)(int), int (*second)(int) = nullptr>
static Step steps[] = {{first, 1}, {second, 2}, {increment, 3}};
template <typename T> int use_in_template(T x) { return width<T> + labels<T>[1][0] + x; }
template <typename T> struct Cell { T value; short mark; };
template <typename T> static Cell<T> cells[2][2] = {{{1, 2}, {3, 4}}, {{5, 6}, {7, 8}}};

int cpp_test_entry() {
    const signed char bytes[3] = {1, -2, 7};
    const unsigned short words[3] = {1000, 2000, 60000};
    long result = run(table<signed char, long, SMALL>(), bytes, 3) + run(table<unsigned short, long, LARGE>(), words, 3);
    slots<signed char, long, SMALL>[0].id += 5;
    result = result * 3 + table<signed char, long, SMALL>()[0].id + table<unsigned short, long, LARGE>()[0].id;
    result = result * 3 + inner::limits<int>[0] + inner::limits<int>[1] * 10 + inner::limits<int>[2] * 100
             + inner::limits<short, 9>[1] + (int)sizeof(inner::limits<short, 9>);
    result = result * 3 + inner::bump() + inner::bump();
    int sized[width<int>];
    result = result * 3 + (int)sizeof(sized) + width<char>;
    result = result * 3 + use_in_template((short)4) + use_in_template(5LL);
    result = result * 3 + steps<increment>[0].function(6) + (steps<increment>[1].function == nullptr)
             + steps<nullptr, increment>[1].function(8) + (steps<nullptr>[0].function == nullptr) * 7;
    result = result * 3 + cells<long>[1][0].value * 10 + cells<char>[1][1].mark + (int)sizeof(cells<unsigned long long>);
    result = result * 3 + names<Mode::ON>[1][1] + flags<Mode::ON>[0] + flags<Mode::ON>[1] + flags<Mode::OFF>[1] + (&labels<int> != nullptr);
    return (int)(result & 0x7fffffff);
}
'''),
)
ADMITTED = (
    'struct S{int k; void *p;}; template<typename T> static int f(T x){return x+sizeof(T);} template<typename T> static S v[]={{1,(void*)&f<T>},{2,(void*)f<T>},{0,nullptr}}; int main(){ return ((int(*)(int))v<int>[0].p)(1)-5+sizeof(v<int>)/sizeof(S)-3+v<char>[1].k-2; }',
    'template<typename T> static const int v=sizeof(T); int a[v<int>]; int main(){ return sizeof(a)-16; }',
    'template<typename T,int N> static T v[N]={N,N+1}; int main(){ return v<int,4>[1]-5+v<short,3>[2]; }',
    'template<typename T,int N=3> static T v[N]={1}; int main(){ return sizeof(v<int>)-12+v<int>[0]-1+sizeof(v<char,9>)-9; }',
    'enum E{A=3,B}; template<E e> static int v[]={e,B}; int main(){ return v<A>[0]-3+v<B>[0]-4; }',
    'template<typename T> static int v[]={sizeof(T)}; template<typename T> static int g(){return v<T>[0];} int main(){ return g<int>()-4+g<short>()-2; }',
    'template<typename T> static int v[]={sizeof(T)}; template<typename T> int g(T x){return v<T>[0]+x;} int main(){ return g<int>(1)-5+g<short>(2)-4; }',
    'template<typename T> static int v[]={sizeof(T)}; template<typename T> int g(T x){return v<int>[0]+x;} int main(){ return g<int>(1)-5+g<short>(2)-6; }',
    'template<typename T> static const char *v[]={"a","bc"}; int main(){ return v<int>[1][1]-\'c\'+v<char>[0][0]-\'a\'; }',
    'template<typename T> static int w=sizeof(T); template<typename T> static int *v=&w<T>; int main(){ return *v<int>-4+*v<char>-1; }',
    'template<typename T> static int v[2]={1,2}; int *p=v<int>; int main(){ return p[1]-2; }',
    'namespace N{ template<typename T> static int v[2]={1,2}; int g(){return v<int>[0];} } int main(){ return N::v<int>[1]-2+N::g()-1; }',
    'namespace { template<typename T> static int v[2]={1,2}; } int main(){ return v<int>[1]-2; }',
    'template<typename T> static T &v=*(T*)0; int main(){ return 0; }',
    'int g(int x){return x+1;} struct S{int (*f)(int);}; template<int (*f)(int)=nullptr> static S v[]={{f},{g}}; int main(){ return v<g>[0].f(1)-2+(v<>[0].f!=nullptr)+v<>[1].f(3)-4; }',
    'template<typename T> struct H{ T a; int b; }; template<typename T> static H<T> v[]={{1,2},{3,4}}; int main(){ return v<int>[1].a-3+v<short>[1].b-4; }',
    'template<typename T> static int v[]={1,2,3}; struct U{ int f(){ return v<int>[2]; } }; int main(){ U u; return u.f()-3; }',
    'struct U{int k; int f();}; template<typename T> static U v[]={{1},{2}}; int U::f(){ return v<int>[1].k; } int main(){ U u={0}; return u.f()-2; }',
    'template<typename T> static const T v=T(3); int main(){ return v<int>-3+v<char>-3; }',
    'template<typename T> static int v[3]; int main(){ return v<int>[2]; }',
    'template<typename T> static int v=3; int main(){ return v<int> < 3; }',
    'template<typename T> static int v=3; int main(){ return (v<int> > 3); }',
)
INVALID = (
    ('template<typename T> static int v; int main(){ v<int>=3; v<char>=4; return v<int>-3+v<char>-4; }', 'cpp.unsupported.syntax'),
    ('template<typename T> static int v=3; int main(){ return v; }', 'cpp.template-argument-count'),
    ('template<typename T> static int v=3; int main(){ return v<int,int>; }', 'cpp.template-argument-count'),
    ('template<typename T> static int v=3; int main(){ return v<3>; }', 'cpp.template-argument-kind'),
    ('template<typename T> static int v=3; int main(){ return v<>; }', 'cpp.template-argument-count'),
    ('template<typename T> static int v=3; template<typename T> static int v=4; int main(){ return v<int>; }', 'cpp.redeclaration'),
    ('template<typename T> static T v=3; int main(){ return v<void>; }', 'cpp.invalid-object-type'),
    ('template<typename T> static double v=1.5; int main(){ return v<int>==1.5?0:1; }', 'cpp.unsupported.syntax'),
    ('template<typename T> static int (*v[])(T)={later}; static int later(int x){return x+1;} int main(){ return v<int>[0](1)-2; }', 'cpp.unsupported.function-pointers'),
    ('template<typename T> static int v=3; int main(){ v<int>=5; int *p=&v<int>; *p+=1; return v<int>-6; }', 'cpp.unsupported.syntax'),
    ('template<typename T> static int v=3, w=4; int main(){ return v<int>-3; }', 'cpp.unsupported.variable-templates'),
    ('template<typename T> static const int v[3]; int main(){ return v<int>[2]; }', 'cpp.const-initializer'),
)
GAPS = (
    ('template<typename T> static int v=3; template<> int v<int> =4; int main(){ return v<int>-4; }', 'cpp.unsupported.explicit-specialization'),
    ('template<typename T> static int v=3; template<typename T> static int v<T*> =4; int main(){ return v<int*>-4; }', 'cpp.unsupported.variable-templates'),
    ('int n(); template<typename T> static int v=n(); int main(){ return v<int>; }', 'cpp.unsupported.dynamic-initialization'),
    ('template<typename T> static int v[]={&v<T>!=nullptr}; int main(){ return v<int>[0]; }', 'cpp.unsupported.variable-templates'),
    ('template<typename T> static void *v[]={(void*)&v<T>}; int main(){ return v<int>[0]==nullptr; }', 'cpp.unsupported.variable-templates'),
    ('template<typename T> static int v[2]={1,2}; int *p=v<int>; int *q=&v<int>[0]; int main(){ return p==q?0:1; }', 'cpp.unsupported.static-initialization-analysis'),
    ('template<typename T> int v[2]={1,2}; int main(){ return v<int>[1]-2; }', 'cpp.unsupported.array-templates'),
    ('struct S{ template<typename T> static int v; }; template<typename T> int S::v=3; int main(){ return S::v<int>-3; }', 'cpp.unsupported.static-data-members'),
    ('int g(int x){return x+1;} template<int (*f)(int)=nullptr> static int (*v)(int)=f; int main(){ return v<g>(1)-2+(v<> !=nullptr); }', 'cpp.unsupported.enum-templates'),
    ('static int later(int); template<typename T> static int (*v[])(T)={later}; static int later(int x){return x+1;} int main(){ return v<int>[0](1)-2; }', 'cpp.unsupported.function-pointers'),
    ('template<typename T> static constexpr int v=3; int main(){ return v<int>-3; }', 'cpp.unsupported.constexpr-templates'),
    ('template<typename T> static inline int v=3; int main(){ return v<int>-3; }', 'cpp.unsupported.inline-declarations'),
    ('template<typename T> static int v=3; template int v<int>; int main(){ return v<int>-3; }', 'cpp.unsupported.explicit-instantiation'),
    ('template<class T> struct K{ static int get(){ return 5; } }; template<class T> static int (*v)()=&K<T>::get; int main(){ return v<int>()-5; }', 'cpp.unsupported.function-pointers'),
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
