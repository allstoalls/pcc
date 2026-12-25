"""Calls of constexpr functions in constant expressions.

N4659 [expr.const]/2, [dcl.constexpr], [temp.expl.spec]/6,12. The value of a
call comes from its body, bound with the values of its arguments. GAPS are
valid C++17 without a modeled value; INVALID must be rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

TARGETS = ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu')

PROGRAMS = (
    ('constant-and-runtime-calls', 25, '''
template <class T, class U> struct Same { enum { value = 0 }; };
template <class T> struct Same<T, T> { enum { value = 1 }; };
template <class T, class U> static inline constexpr bool IsSame() { return Same<T, U>::value; }
template <class T> static inline constexpr bool IsLane() { return false; }
template <> inline constexpr bool IsLane<signed char>() { return true; }
template <> constexpr bool IsLane<unsigned long>() { return true; }
template <class T> static inline constexpr bool IsInteger() { return IsLane<T>() || IsSame<T, wchar_t>(); }
static_assert(IsInteger<signed char>() && IsInteger<wchar_t>() && !IsInteger<float>(), "");
static constexpr unsigned long FloorLog2(unsigned long x) { return x == 1 ? 0 : FloorLog2(x >> 1) + 1; }
static_assert(FloorLog2(1ul << 20) == 20, "");
constexpr int fib(int n) { return n < 2 ? n : fib(n - 1) + fib(n - 2); }
static_assert(fib(25) == 75025, "");
constexpr int classify(int n) {
    if (n < 0) return -1; else if (n == 0) return 0;
    const int big = n > 100;
    { using I = int; if (big) return I(2); }
    return 1;
}
static_assert(classify(-5) == -1 && classify(0) == 0 && classify(7) == 1 && classify(700) == 2, "");
template <class T> constexpr T twice(T v) { static_assert(sizeof(T) <= 8, ""); return v + v; }
int table[twice(4)];
static_assert(sizeof table == 32, "");
int runtime(int x) { return twice(x) + classify(x) + (int)FloorLog2(x) + IsInteger<char>() + fib(5); }
int cpp_test_entry() { return runtime(8); }
'''),
    ('explicit-specializations-define-inline-functions', 127, '''
template <class T> constexpr int kind(T) { return 1; }
template <> constexpr int kind<short>(short v) { return v > 3 ? 20 : 30; }
template <> constexpr int kind<char>(char);
template <> constexpr int kind<char>(char v) { return v == 'a' ? 5 : 6; }
static_assert(kind(1) == 1 && kind(short(4)) == 20 && kind('a') == 5, "");
int cpp_test_entry() {
    short s = 2; char c = 'b';
    int (*address)(short) = kind<short>;
    return kind(s) * 3 + kind(c) + address(s) + kind(1L);
}
'''),
    ('braced-scalar-conversions', 1235, '''
constexpr unsigned long one = 1;
static_assert(unsigned{1} == 1u && int{} == 0 && sizeof(char{'a'}) == 1 && double{1.5} == 1.5, "");
template <class T> int size() { return sizeof(T{}); }
int cpp_test_entry() {
    using Byte = unsigned char;
    int x = 5;
    return int{Byte{200}} * 5 + int{x} + int{} + size<double>() * 25 + size<short>() * 15;
}
'''),
)
VALID = (
    'constexpr unsigned f(unsigned x){return x-1;} static_assert(f(0)==4294967295u,"");',
    'constexpr int f(signed char c){return c;} static_assert(f((signed char)200)==-56,"");',
    'constexpr bool f(int x){return x;} static_assert(f(7)==1,"");',
    'constexpr int f(int x){return x?1:1/x;} static_assert(f(1)==1,"");',
    'constexpr int f(int x){return x>0&&10/x>1;} static_assert(!f(0),"");',
    'constexpr int f(){return 3;} enum E{A=f()}; static_assert(A==3,"");',
    'constexpr int f(int x=4,long y=sizeof(int)){return x+y;} static_assert(f()==8&&f(1)==5&&f(1,1)==2,"");',
    'enum E{A=2}; constexpr int f(E x=A,bool y=7){return x+y;} static_assert(f()==3,"");',
    'enum class E:int{A=1,B=2}; constexpr int f(E e){return e==E::B?9:1;} static_assert(f(E::B)==9,"");',
    'constexpr double f(double x){return x*2;} static_assert(f(1.25)==2.5,"");',
    'constexpr int f(int x, int){return x;} static_assert(f(1,2)==1,"");',
    'constexpr int f(int x){return (x,5);} static_assert(f(1)==5,"");',
    'constexpr int f(int x){return sizeof(x)+alignof(int);} static_assert(f(1)==8,"");',
    'namespace n{constexpr int f(int x){return x;}} static_assert(n::f(2)==2,"");',
    'template<class T> constexpr T f(T a,T b){return a<b?a:b;} static_assert(f(3,2)==2&&f(1.5,2.5)==1.5,"");',
    'template<class T> constexpr bool f(){return T(-1)<T(0);} static_assert(f<int>()&&!f<unsigned>(),"");',
    # The bodies that constant_evaluation.py runs.
    'constexpr int f(int x){int y=0;y+=x;return y;} static_assert(f(2)==2,"");',
    'constexpr int f(int x){for(int i=0;i<3;i++)x+=i;return x;} static_assert(f(0)==3,"");',
    'constexpr int f(int n){switch(n){case 1:return 5;default:return 6;}} static_assert(f(1)==5,"");',
    'constexpr bool f(double x=4.0){return x>3;} static_assert(f(),"");',
    'constexpr int f(int x){return x==0?0:f(x-1)+1;} static_assert(f(200)==200,"");',
)
STATIC = 'cpp.nonconstant-static-assert'
INVALID = (
    ('constexpr int f(int x){return 1/x;} static_assert(f(0)==0,"");', STATIC),
    ('constexpr int f(int x){return x%0;} static_assert(f(1)==0,"");', STATIC),
    ('constexpr int f(int x){return x+1;} static_assert(f(2147483647)<0,"");', STATIC),
    ('constexpr int f(int x){return -x;} static_assert(f(-2147483647-1)!=0,"");', STATIC),
    ('constexpr int f(int x){return x<<33;} static_assert(f(1)==0,"");', STATIC),
    ('constexpr int f(int x){return (1/x,5);} static_assert(f(0)==5,"");', STATIC),
    ('constexpr int f(int x){const int y=1/x;return 3;} static_assert(f(0)==3,"");', STATIC),
    ('constexpr int f(int x){if(x>0)return 1;} static_assert(f(0)==0,"");', STATIC),
    ('int g(); constexpr int f(int x){return x?1:g();} static_assert(f(0)==0,"");', STATIC),
    ('int g(){return 1;} static_assert(g()==1,"");', STATIC),
    ('template<class T> bool f(){return true;} static_assert(f<int>(),"");', STATIC),
    ('int n; constexpr int f(int x){return x?n:1;} static_assert(f(1)==0,"");', STATIC),
    ('constexpr int f(int x){return x;} int n=3; static_assert(f(n)==3,"");', STATIC),
    ('constexpr int f(int x){return x;} static_assert(f(1)==2,"");', 'cpp.static-assertion-failed'),
    ('constexpr int f(int x){return x;} template<int N> struct S{}; int n; S<f(n)> s;',
     'cpp.nonconstant-template-argument'),
    # Each specialization decides for itself whether it is constexpr.
    ('template<class T> constexpr bool f(){return true;} template<> bool f<int>(){return true;} '
     'static_assert(f<int>(),"");', STATIC),
    ('template<class T> constexpr bool f(){return true;} template<> constexpr bool f<int>(); '
     'template<> bool f<int>(){return true;}', 'cpp.conflicting-constexpr'),
    ('template<class T> constexpr bool f(){return true;} template<> constexpr bool f<int>(){return true;} '
     'template<> constexpr bool f<int>(){return true;}', 'cpp.redefinition'),
    ('template<class T> constexpr bool f(){return true;} static_assert(f<int>(),""); '
     'template<> constexpr bool f<int>(){return false;}', 'cpp.specialization-after-instantiation'),
    ('int x=1; char f(){return char{x};}', 'cpp.narrowing-conversion'),
    ('int f(){return int{1,2};}', 'cpp.too-many-initializers'),
    ('int f(){return int{{1}};}', 'cpp.invalid-scalar-initializer'),
    ('int f(){return int{1.5};}', 'cpp.narrowing-conversion'),
)
VALUE = 'cpp.unsupported.static-assert'
GAPS = (
    ('constexpr int f(const wchar_t *s){int n=0;while(*s++)n++;return n;} static_assert(f(L"abc")==3,"");', VALUE),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


def parse(source, target='arm64-apple-darwin'):
    parser = CppParser(target_triple=target)
    parser.parse(units(source, target)[0][1], 'unit.cpp')
    return parser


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


@pytest.mark.parametrize('target', TARGETS)
@pytest.mark.parametrize('source', VALID)
def test_constant_assertions_hold(source, target):
    parse(source, target)


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in VALID] + [(source, True) for source, _ in GAPS]
                         + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
