"""Range-based for statements and the placeholder type of their declarations.

N4659 [stmt.ranged], [dcl.spec.auto], [temp.deduct.call]. The range is
evaluated once and lives as long as the loop. Its positions come from an
array, from members or from argument-dependent lookup.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY as LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = [
    ('arrays', 42, '''
static int check(){int a[4]={1,2,3,4};int s=0;for(int x:a)s+=x;for(int&x:a)x*=2;for(auto x:a)s+=x;for(const auto&x:a)s+=x;for(auto&&x:a)x+=1;return s+a[3]-10-20-20-9;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('lists', 42, '''
#include <initializer_list>
static int check(){int s=0;for(int x:{1,2,3})s+=x;for(auto x:{4L,5L})s+=x;std::initializer_list<int> l={7,8};for(const int&x:l)s+=x;auto m={1,2};s+=m.size();return s-32;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('member-positions', 42, '''
struct It{int*p;int&operator*()const{return *p;}It&operator++(){++p;return *this;}bool operator!=(const It&o)const{return p!=o.p;}};
struct R{int d[3];It begin(){return It{d};}It end(){return It{d+3};}};
static int check(){R r={{1,2,3}};int s=0;for(int&x:r){if(x==2)continue;s+=x;x=9;}for(auto x:r)s+=x;return s-24;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('associated-positions', 42, '''
namespace n{struct R{int d[3];};int*begin(R&r){return r.d;}int*end(R&r){return r.d+3;}}
static int check(){n::R r={{1,2,3}};int s=0;for(auto x:r){s+=x;if(s==3)break;}return s-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('adl-only-positions', 42, '''
namespace n {
struct R { int d[2]; };
int *begin(R &r) { return r.d; }
int *end(R &r) { return r.d + 2; }
}
int *begin(n::R &r) { return r.d + 1; }
int cpp_test_entry() {
    n::R r = {{10, 12}};
    int end = 10, total = 0;
    for (auto value : r) total += value + end;
    return total;
}
'''),
    ('temporary-range', 42, '''
static int c=0;
struct S{int k;S(int k):k(k){c++;}~S(){c--;}const int*begin()const{return &k;}const int*end()const{return &k+1;}};
static S mk(){return S(5);}
static int check(){int s=0;for(int x:mk()){s+=x+c;}return s-6+c;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('rows', 42, '''
static int check(){int a[2][3]={{1,2,3},{4,5,6}};int s=0;for(int i=0;i<2;i++)for(int x:a[i])s+=x;return s-21;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('placeholders', 42, '''
static int check(){int x=3;auto&r=x;r=4;auto*p=&x;*p+=1;const auto&c=x;auto&&f=x;f+=1;auto&&g=7;g++;const auto*q=&x;auto y=x,z=y+1;auto w{x};auto v(x);return x+c+g+*q+y+z+w+v-6-6-8-6-6-7-6-6;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('vector', 42, '''
#include <vector>
static int check(){std::vector<int> v(3,7);v.push_back(1);int s=0;for(auto x:v)s+=x;for(auto&x:v)x=1;for(int x:v)s+=x;return s-26;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('template', 42, '''
template<class T>int f(const T&v){int s=0;for(auto&x:v)s+=x;return s;}
struct R{int d[3];const int*begin()const{return d;}const int*end()const{return d+3;}};
static int check(){R r={{1,2,3}};int a[2]={4,5};int s=0;for(int x:a)s+=x;return f(r)+s-15;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('body-block', 42, '''
static int check(){int a[2]={1,2};for(int&x:a){{int x=3;(void)x;}x++;}return a[0]+a[1]-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('scalar-lists', 42, '''
static int check(){int a{3};int b={4};int c{};double d{1.5};const int e{5};int*p{&a};int*q{nullptr};unsigned char u{200};bool t{true};return a+b+c+(d==1.5)+e+*p+(q==nullptr)+u-200+t-18;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('floating-lists', 42, '''
float f(){float a{1.5};float b={0.1};float c[2]={0.1,2};return a+b+c[0];}
static int check(){float g=f();return !(g>1.69f&&g<1.71f);}
int cpp_test_entry() { return 42 + check(); }
'''),
]
INVALID = [
    ('namespace n{struct R{};} int*begin(n::R&);int*end(n::R&);int main(){n::R r;for(int x:r){}}',
     'cpp.invalid-range'),
    ('int main(){int a[2]={1,2};for(int x:a){int x=3;}return 0;}', 'cpp.redeclaration'),
    ('int main(){int s=0;for(int x:5)s+=x;return s;}', 'cpp.invalid-range'),
    ('struct R{int x;};int main(){R r{1};int s=0;for(int x:r)s+=x;return s;}', 'cpp.invalid-range'),
    ('int main(){auto x={1,2.5};return 0;}', 'cpp.invalid-placeholder'),
    ('int main(){auto a=1,b=2.5;return 0;}', 'cpp.invalid-placeholder'),
    ('int main(){auto x=x;return 0;}', 'cpp.invalid-placeholder'),
    ('int main(){auto &r=5;return 0;}', 'cpp.invalid-reference-binding'),
    ('int main(){const int c=4;auto&r=c;r=5;return 0;}', 'cpp.const-assignment'),
    ('int f(int a){for(int x:{a,a+1,a+2}){if(x==4)return x;}return 0;}int main(){return f(3)-4+f(9);}', 'cpp.missing-initializer-list'),
    ('int main(){double d=2;int a{d};return a;}', 'cpp.narrowing-conversion'),
    ('int main(){int a{1,2};return a;}', 'cpp.too-many-initializers'),
]
GAPS = [
]


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))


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


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
