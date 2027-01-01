"""Braced lists as arguments, returned values and std::initializer_list.

N4659 [dcl.init.list], [over.ics.list], [over.match.list]. The parameter of
the selected function decides what a list makes. Constructors that take a
std::initializer_list come before all others.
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
    ('temporary-array-expansion', 42, r'''
int order;
void push(int n) { order = order * 10 + n; }
template<class... T> void expand(T... arg) {
    using Items = int[];
    (void) Items{0, (push(arg), 0)...};
}
int cpp_test_entry() {
    expand();
    expand(3, 7);
    using Items = int[];
    using Pair = int[2];
    if (Pair{1}[1] != 0 || Items{1, 2}[1] != 2) return 1;
    return order + Items{5}[0];
}
'''),
    ('sum', 42, '''
#include <initializer_list>
int sum(std::initializer_list<int> l){int s=0;for(const int*p=l.begin();p!=l.end();++p)s+=*p;return s;}
static int check(){return sum({1,2,3})+sum({})+sum({4})-10;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('constructor-order', 42, '''
#include <initializer_list>
struct V{int n;V(std::initializer_list<int> l):n(0){for(int x:l)n+=x;}V(int a,int b):n(100){}V():n(-1){}};
int f(V v){return v.n;}
static int check(){V v={1,2,3};V w{4,5};V x(4,5);V y{};V z({1,1});return v.n+w.n-15+x.n-100+y.n+1+z.n-2+f({5,5})+f({1,2,3,4})-20;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('aggregate-parameters', 42, '''
struct P{int a,b;};
struct Q{int k;Q(const P&p,int c):k(p.a+p.b+c){}};
int f(const P&p){return p.a*10+p.b;}
int g(P p,int z){return p.a+z;}
static int check(){Q q({1,2},3);Q r{{4,5},6};return q.k+r.k-21+f({1,2})-12+g({3,4},5)-8;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('vector', 42, '''
#include <vector>
struct S{unsigned long n;const char*b;};
static int check(){std::vector<S> v(4,{0,nullptr});std::vector<int> w={1,2,3};std::vector<int> u{4,5};std::vector<int> t(2,9);return v.size()-4+(v[3].b!=nullptr)+w.size()+u.size()+t.size()-7+w[2]-3+u[1]-5+t[1]-9;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('scalar-parameters', 42, '''
int f(int){return 1;}
int f(double){return 2;}
int g(const int&x){return x;}
static int check(){return f({1})*10+f({1.5})+g({7})-19;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('overloads-by-element', 42, '''
#include <initializer_list>
int f(std::initializer_list<int>){return 1;}
int f(std::initializer_list<double>){return 2;}
int f(int){return 3;}
static int check(){return f({1})*100+f({1.5})*10+f({1,2})-121;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('deduction', 42, '''
#include <initializer_list>
template<class T>int f(std::initializer_list<T> l){int s=0;for(auto x:l)s+=sizeof(x);return s;}
template<class T>int g(T a,std::initializer_list<T> l){return a+l.size();}
static int check(){return f({1,2,3})+f({1.5,2.5})+g(3,{1,2})-33;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('elements-with-destructors', 42, '''
int c=0;
struct S{int k;S(int k):k(k){c++;}S(const S&o):k(o.k){c++;}~S(){c--;}};
#include <initializer_list>
int f(std::initializer_list<S> l){int s=c*100;for(const S&x:l)s+=x.k;return s;}
static int check(){int r=f({S(1),S(2),3});return r-306+c;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('returned-lists', 42, '''
struct A{int x,y;};
struct B{int k;B(int a):k(a){}B(int a,int b):k(a*b){}};
A f(){return {1,2};}
B g(){return {3,4};}
B h(){return {5};}
B i(){return 6;}
static int check(){A a=f();return a.x+a.y-3+g().k-12+h().k-5+i().k-6;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('returned-objects', 42, '''
static int d=0;
struct A{int a;A(int x,int y):a(x*y){}A(const A&o):a(o.a+100){}~A(){d++;}};
static A f(){return {3,4};}
static A g(int c){if(c)return {1,2};return A(5,6);}
static int check(){int s=f().a+g(1).a+g(0).a;return s-44+d-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('empty-classes', 42, '''
struct E{};
int f(int a,E){return a;}
E g(){return {};}
int run(){g();return f(3,{});}
static int check(){return run()-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('empty-class-arguments', 42, '''
struct A{};
struct V{int k;V(A,int x):k(x){}V(const A&,const A&):k(7){}};
static int check(){V v{A{},3};V w{{},4};V z{A(),A()};return v.k+w.k+z.k-14;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('copies', 42, '''
struct A{int a;};
A f(A b){return {b};}
A h(const A&x){return {x};}
A g(){return {f({4})};}
static int check(){return g().a+h({3}).a-7;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('copy-constructor', 42, '''
struct At{long v;At(long d):v(d){}At(const At&o):v(o.v+1){}};
static int check(){At b{5};At c{b};At d={c};return c.v+d.v-13;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('class-clauses', 42, '''
struct A{int a;A(int x):a(x){}};
struct B{int k;B(const A&x,const A&y):k(x.a-y.a){}};
static int check(){A a{5},b(2);B x{a,b};B y={b,a};return x.k*2+y.k-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('move-from-a-list', 42, '''
struct S{int v;S(int x):v(x){}S(const S&o):v(o.v+10){}S(S&&o):v(o.v+100){}~S(){}};
static int check(){S a(1);S b=static_cast<S&&>(a);S c{static_cast<S&&>(a)};S d{b};S e({5});return b.v+c.v+d.v-101-101-111+e.v-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('scalar-before-aggregate', 42, '''
struct S{int a;};
int f(int){return 1;}
int f(S){return 2;}
static int check(){return f({1})-1;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('array-elements', 42, '''
#include <initializer_list>
int f(std::initializer_list<const char*> l){int s=0;for(auto p:l)s+=p[0];return s;}
static int check(){const char a[]="b";return f({"a",a,&"xc"[1]})-97-98-99;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('list-of-the-class-itself', 42, '''
#include <initializer_list>
struct S{int k;S(std::initializer_list<S> l):k(l.size()){}S(int a):k(a){}};
static int check(){S s{1,2,3};S t{{1,2},{3,4}};S u{};return 0;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('nested-lists', 42, '''
#include <initializer_list>
struct S{int a,b;S(int a,int b):a(a),b(b){}};
struct V{int n;V(std::initializer_list<S> l):n(0){for(const S&s:l)n+=s.a*s.b;}};
static int check(){V v{{1,2},{3,4}};V w={{5,6}};return v.n-14+w.n-30;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('temporaries-as-clauses', 42, '''
struct A{int k;A(int k):k(k){}~A(){}};
struct S{int k;S(const A&a,const A&b):k(a.k*10+b.k){}};
int f(const S&s){return s.k;}
static int check(){S s{A(1),2};return s.k-12+f({3,A(4)})-34;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('list-constructor-templates', 19532110, r'''
#include <initializer_list>
#include <string>
struct Sum { int total; int kind; template<class T> Sum(std::initializer_list<T> l) : total(0), kind(1) {
  for (T v : l) total += int(v); } Sum(int a, int b) : total(a * b), kind(2) {} Sum() : total(5), kind(3) {} };
  struct Both { int kind; template<class T> Both(std::initializer_list<T>, int k = 4) : kind(k) {}
  Both(std::initializer_list<int>) : kind(6) {} Both(std::string, int) : kind(7) {} }; int cpp_test_entry() {
  Sum a{1, 2, 3}, b{4, 5}, c(4, 5), d{}, e = {'a', 'b'}; Both f{1, 2}, g{1.5, 2.5}, h{std::string("x"), 3};
  Sum *n = new Sum{7}; int r = a.total + b.kind * 10 + c.total * 100 + d.kind * 10000 + e.total * 100000 + n->total;
  delete n; return r + f.kind * 3 + g.kind * 5 + h.kind * 7; }
'''),
]
INVALID = [
    ('using Pair = int[2]; int main() { (void) Pair{1,2,3}; }', 'cpp.too-many-initializers'),
    ('struct E{int k;explicit E(int k):k(k){}};int f(E e){return e.k;}int main(){return f({3});}', 'cpp.explicit-copy-list'),
    ('int f(int x){return x;}int main(){return f({1.5});}', 'cpp.narrowing-conversion'),
    ('struct A{int a,b;};struct B{int a,b;};int f(A){return 1;}int f(B){return 2;}int main(){return f({1,2});}', 'cpp.ambiguous-overload'),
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
