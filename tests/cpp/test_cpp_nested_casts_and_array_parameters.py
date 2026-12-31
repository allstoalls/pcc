"""reinterpret_cast of nested pointers, array parameters with bounds in templates,
value-initialization by an empty list and the classification functions.

N4659 [expr.const.cast]/7, [expr.reinterpret.cast]/2, [dcl.fct]/5,
[dcl.init.list]/3.4, [c.math.fpclass]. INVALID must be rejected by
both compilers.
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
    ('casts-bounds-guards-and-classification', 73476, r'''
#include <cmath>
enum Level { LOW = 1, HIGH = 6 };
struct Item { int value; };
static Item items[2] = {{5}, {8}};
static Item *pointers[2];
static void *raw() { return (void *)pointers; }
static char *memory() { return (char *)raw(); }
static Item **typed() { return reinterpret_cast<Item **>(memory()); }
static const Item *const *guarded() { return reinterpret_cast<const Item *const *>(memory()); }
static Item *const *partly(int **source) { return reinterpret_cast<Item *const *>(source); }
const int COUNT = 2;
template <Level level>
static int resolve(Item *given[2], int loop[COUNT], int const strides[], int limits[COUNT + 1]) {
    loop[0] = given[1]->value;
    loop[1] = given[0]->value * 2;
    return (int)level * strides[1] + limits[2];
}
template <typename T> static T last(T values[3], T *list[sizeof(int)]) { return values[2] + *list[0]; }
class Guard {
public:
    explicit Guard() : state(++live) {}
    Guard(const Guard &) = delete;
    Guard(Guard &&other) = delete;
    Guard &operator=(const Guard &) = delete;
    ~Guard() { --live; }
    int held() const { return state; }
    static int live;
private:
    int state;
};
int Guard::live = 0;
static int guarded_search(int wanted) {
    for (int i = 0; i < 4; ++i) {
        if (i == wanted) {
            Guard guard{};
            return guard.held() * 10 + Guard::live;
        }
    }
    return Guard::live;
}
template <typename T> static int kinds(T zero) {
    T huge = T(1e30f), infinite = huge;
    for (int i = 0; i < 12; ++i) { infinite = infinite * infinite; }
    T missing = infinite - infinite;
    return std::isnan(missing) + 2 * std::isinf(infinite) + 4 * std::isinf(-infinite) + 8 * std::isfinite(huge)
           + 16 * std::isnan(infinite) + 32 * std::isinf(missing) + 64 * std::isfinite(missing) + 128 * std::isfinite(zero)
           + 256 * std::isfinite(infinite) + 512 * (sizeof(std::isinf(zero)) == sizeof(bool));
}
int cpp_test_entry() {
    pointers[0] = &items[0];
    pointers[1] = &items[1];
    long result = typed()[1]->value + 10 * guarded()[0]->value + 100 * partly((int **)memory())[1]->value;
    Item *given[2] = {&items[0], &items[1]};
    int loop[2] = {0, 0};
    int strides[2] = {3, 4}, limits[3] = {1, 2, 9};
    result = result * 3 + resolve<HIGH>(given, loop, strides, limits) + loop[0] * 2 + loop[1];
    int numbers[3] = {1, 2, 3}, extra = 40;
    int *list[4] = {&extra, nullptr, nullptr, nullptr};
    result = result * 3 + last(numbers, list);
    result = result * 3 + guarded_search(2) + guarded_search(7) * 5 + Guard::live;
    result = result * 3 + kinds(0.0f) + kinds(0.0) * 2;
    return (int)(result & 0x7fffffff);
}
'''),
    ('dependent-array-parameters', 2512066, r'''
template<typename T> static T f(T a[2][3]) { return a[1][2]; }
template<typename T, int N> T g(T a[][N], int i) { return a[i][N - 1] + N; }
template<typename T, int N> int h(const T (*a)[N]) { return sizeof(*a) + a[1][0]; }
int cpp_test_entry() { int a[2][3] = {{1, 2, 3}, {4, 5, 6}}; long b[2][2] = {{7, 8}, {9, 10}};
 return f(a) + g(a, 0) * 10 + int(g(b, 1)) * 1000 + h(b) * 100000; }
'''),
    ('array-parameters-in-every-template', 9709053, r'''
template<typename T> T first(T a, int b[2]) { return a + b[1]; }
template<typename T> T attributed([[maybe_unused]] T a, T b) { return b; }
template<typename T> int rows(T (*a)[3], int n) { int s = 0; while (n--) s += a[n][2]; return s; }
template<typename T, typename U = int> U named(const T a[], U (&b)[2]) { return a[1] - b[0]; }
int cpp_test_entry() { int b[2] = {1, 2}; int c[2][3] = {{1, 2, 3}, {4, 5, 6}}; const char *t = "ab";
 return first(1, b) + attributed(1, 5) * 10 + rows(c, 2) * 1000 + named(t, b) * 100000; }
'''),
)
ADMITTED = (
    'struct A{int x;}; struct B; void *g(); A **f(){ return reinterpret_cast<A **>((int *)g()); }',
    'struct A{int x;}; const A **f(int *p){ return reinterpret_cast<const A **>(p); }',
    'struct A{int x;}; A *const *f(int *p){ return reinterpret_cast<A *const *>(p); }',
    'struct A{int x;}; const A *const *f(int **p){ return reinterpret_cast<const A *const *>(p); }',
    'struct A{int x;}; const A *f(int *const *p){ return reinterpret_cast<const A *>(p); }',
    'struct A{int x;}; const A *f(const int **p){ return reinterpret_cast<const A *>(p); }',
    'struct A{int x;}; A *f(const int **p){ return reinterpret_cast<A *>(p); }',
    'struct A{int x;}; A ***f(int **p){ return reinterpret_cast<A ***>(p); }',
    'struct A{int x;}; A *const *const *f(int ***p){ return reinterpret_cast<A *const *const *>(p); }',
    'struct A{int x;}; A **const *f(int ***p){ return reinterpret_cast<A **const *>(p); }',
    'template<typename T> static T f(T *a[2], T b[3]){ return *a[1] + b[2]; } int g(){ int x=1; int *a[2]={&x,&x}; int b[3]={1,2,3}; return f(a,b); }',
    'enum E{A,B}; template<E e> static int f(int *a[2], int){ return *a[1]; } int g(){ int x=1; int *a[2]={&x,&x}; return f<B>(a,1); }',
    'const int N=4; template<typename T> static T f(T a[N]){ return a[3]; } int g(){ int a[4]={1,2,3,4}; return f(a); }',
    'template<typename T> static T f(T a[sizeof(int)]){ return a[3]; } int g(){ int a[4]={1,2,3,4}; return f(a); }',
    'template<typename T,int N> static T f(T a[N]){ return a[3]; } int g(){ int a[4]={1,2,3,4}; return f<int,4>(a); }',
    'template<typename T> static int f(T a, int b[2]){ return b[1]; } int g(){ int b[2]={1,2}; return f(1.5,b); }',
    'struct G{ int s; G():s(3){} G(const G&)=delete; G(G&&)=delete; G&operator=(const G&)=delete; }; int f(){ G g{}; return g.s; }',
    'struct G{ int s; explicit G():s(3){} G(const G&)=delete; }; int f(){ G g{}; return g.s; }',
    'struct G{ int s; G():s(3){} G(const G&)=delete; ~G(){} }; int f(int n){ while(n--){ if(n==2){ G g{}; return g.s; } } return 0; }',
)
INVALID = (
    ('struct A{int x;}; A **f(const int *p){ return reinterpret_cast<A **>(p); }', 'cpp.invalid-reinterpret-cast'),
    ('struct A{int x;}; const A **f(int **p){ return reinterpret_cast<const A **>(p); }', 'cpp.invalid-reinterpret-cast'),
    ('struct A{int x;}; A **f(const int **p){ return reinterpret_cast<A **>(p); }', 'cpp.invalid-reinterpret-cast'),
    ('struct A{int x;}; A **f(int *const *p){ return reinterpret_cast<A **>(p); }', 'cpp.invalid-reinterpret-cast'),
    ('struct A{int x;}; A *f(int *const *p){ return reinterpret_cast<A *>(p); }', 'cpp.invalid-reinterpret-cast'),
    ('struct A{int x;}; A *const **f(int ***p){ return reinterpret_cast<A *const **>(p); }', 'cpp.invalid-reinterpret-cast'),
    ('template<typename T> static T f(T a[0]){ return a[3]; } int g(){ int a[4]={1,2,3,4}; return f(a); }', 'cpp.invalid-array-bound'),
    ('template<typename T> static T f(T a[-1]){ return a[3]; } int g(){ int a[4]={1,2,3,4}; return f(a); }', 'cpp.invalid-array-bound'),
    ('int n=3; template<typename T> static T f(T a[n]){ return a[3]; } int g(){ int a[4]={1,2,3,4}; return f(a); }', 'cpp.nonconstant-array-bound'),
    ('struct G{ int s; explicit G():s(3){} G(const G&)=delete; }; int f(){ G g={}; return g.s; }', 'cpp.explicit-copy-list'),
    ('struct G{ int s; G(int x):s(x){} G(const G&)=delete; }; int f(){ G g{}; return g.s; }', 'cpp.no-viable-overload'),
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


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, output
