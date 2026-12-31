"""The owned <utility>, the <type_traits> it uses, and references that a class
temporary or a list binds.

N4659 [utility], [meta.trans], [dcl.init.list], [class.temporary]. `move` and
`forward` keep the object, `swap` moves, and `pair` takes its parts by
`const T &`. A temporary that such a parameter binds lives until the end of the
full-expression, also when the constructed object keeps its address.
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
    ('move', 42, '''
#include <utility>
struct S{int v;S(int x):v(x){}S(const S&o):v(o.v+10){}S(S&&o):v(o.v+100){}};
static int check(){S a(1);S b(a);S c(std::move(a));return b.v+c.v-112;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('forward', 42, '''
#include <utility>
int g(int&){return 1;}
int g(int&&){return 2;}
int g(const int&){return 3;}
template<class T>int h(T&&t){return g(std::forward<T>(t));}
static int check(){int a=0;const int b=0;return h(a)*100+h(3)*10+h(b)-123;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('pair', 42, '''
#include <utility>
static int check(){std::pair<int,double>p(1,2.5);std::pair<int,double>q=p;q.first=4;auto r=std::make_pair(3,'a');return p.first+(int)(p.second*2)+q.first+r.first+r.second-'a'-13;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('swap-moves', 42, '''
#include <utility>
struct S{int v;int c;S(int x):v(x),c(0){}S(S&&o):v(o.v),c(o.c+1){o.v=0;}S&operator=(S&&o){v=o.v;c=o.c+1;o.v=0;return*this;}};
static int check(){S a(1),b(2);std::swap(a,b);return a.v*1000+b.v*100+a.c*10+b.c-2112;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('pair-comparison', 42, '''
#include <utility>
static int check(){std::pair<int,int>a(1,2),b(1,3);int x=1,y=2;std::swap(x,y);return (a<b)+(a==a)*2+(a!=b)*4+(b<a)*8-7+(x-2)+(y-1);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('pair-of-a-pointer', 42, '''
#include <utility>
static int pr(std::pair<int*,bool>p){return *p.first+p.second;}
static std::pair<int*,bool>mk(int*p){return std::pair<int*,bool>(p,true);}
static int check(){int v=4;return pr(mk(&v))-5+(mk(&v).second?0:1);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('pair-from-lists', 42, '''
#include <utility>
static int check(){std::pair<int,int>p={1,2};std::pair<int,int>q{3,4};std::pair<int,int>z;return p.first+q.second-5+z.first+z.second;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('traits', 42, '''
#include <type_traits>
template<class T>typename std::enable_if<std::is_integral<T>::value,int>::type f(T){return 1;}
template<class T>std::enable_if_t<!std::is_integral<T>::value,int>f(T){return 2;}
static_assert(std::is_same<std::remove_cv<const volatile int>::type,int>::value,"");
static_assert(std::is_same<std::remove_pointer<int*const>::type,int>::value,"");
static_assert(std::is_same<std::remove_reference_t<int&&>,int>::value,"");
static int check(){return f(1)*10+f(1.5)-12;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('kept-address-of-a-scalar', 42, '''
struct V{const int*p;V(const int&x):p(&x){}int get()const{return *p;}};
int f(const V&v){return v.get();}
static V id(const V&v){return v;}
static int check(){int s=0;for(int i=0;i<3;i++)s+=f(V(i+1))+V(i).get()+id(V(i*2)).get();return s-15;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('kept-address-of-an-aggregate', 42, '''
struct A{int a,b;};
struct V{const A*p;V(const A&x):p(&x){}int get()const{return p->a+p->b;}};
static int check(){return V(A{1,2}).get()-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('kept-address-of-an-object', 42, '''
struct V{const int*p;V(const int&x):p(&x){}};
static int check(){const int a=3;V v(a);V w=V(a);return (v.p==&a)+(w.p==&a)-2;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('list-arguments', 42, '''
struct V{const int*p;int k;V(const int&x,const double&d):p(&x),k((int)d){}int get()const{return *p+k;}};
int f(V v){return v.get();}
static int check(){int s=0;for(int i=0;i<3;i++)s+=V{i+1,2}.get()+f(V{i*2,3.0});V w{4,5.5};return s-27+w.k-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('list-rvalue-reference', 42, '''
struct V{int k;V(int&&x):k(x){}};
static int check(){V v{4};int a=3;V w{static_cast<int&&>(a)};return v.k+w.k-7;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('list-overloads', 42, '''
struct V{int k;V(const int&x):k(x){}V(const double&x):k(-1){}};
static int check(){V v={4};V w={4.5};short s=2;V z={s};return v.k*10+w.k+z.k-41;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('list-reference-to-a-literal', 42, '''
struct V{V(const int&a){}};
static int check(){V v{1};return 0;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('reference-result-to-an-aggregate', 42, '''
struct S{int x;};
const S&f(const S&s){return s;}
int g(int k){return f(S{k}).x;}
static int check(){return g(3)+f(S{4}).x-7;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('reference-result-of-an-assignment', 42, '''
struct S{int x;S(int v):x(v){}S&operator=(const S&o){x=o.x+1;return *this;}};
static int check(){S a(1);S&r=a.operator=(S{42});r.x++;return a.x-44;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('pair-conversions', 11751631, r'''
#include <utility>
#include <memory>
#include <string>
struct E { int v; explicit E(int a) : v(a) {} };
int cpp_test_entry() { std::pair<std::string, long> p("ab", 3), q = std::make_pair("cd", 4);
  std::pair<int, std::unique_ptr<int>> u(1, std::make_unique<int>(6)); auto w = std::move(u);
  std::pair<E, long> e(5, 6), g(std::pair<int, int>(7, 8)); std::swap(p, q); std::pair<const char *, int> k(0, 1);
  static_assert(!std::is_convertible<std::pair<int, int>, std::pair<E, int>>::value);
  return int(p.first == "cd") + int(q.second) * 10 + *w.second * 100 + (u.second == nullptr) * 1000 + e.first.v * 10000 + g.first.v * 100000 + int(p > q) * 1000000 + int(p >= q) * 2000000 + int(p <= q) * 4000000 + (k.first == nullptr) * 8000000; }
'''),
    ('piecewise-pairs', 6503358, r'''
#include <map>
#include <memory>
#include <string>
#include <tuple>
#include <utility>
struct Pinned {
  int a;
  long b;
  Pinned() : a(7), b(8) {}
  Pinned(int x, long y) : a(x), b(y) {}
  Pinned(const Pinned &) = delete;
};
struct Ref {
  int &r;
  std::unique_ptr<int> p;
  Ref(int &x, std::unique_ptr<int> &&q) : r(x), p(std::move(q)) {}
};
struct Thrower {
  int v;
  Thrower(int x) : v(x) {}
  Thrower(const Thrower &o) : v(o.v + 100) {}
  Thrower(Thrower &&o) : v(o.v + 1) {}
};
struct Nothrow {
  int v;
  Nothrow(int x) : v(x) {}
  Nothrow(const Nothrow &o) : v(o.v + 100) {}
  Nothrow(Nothrow &&o) noexcept : v(o.v + 1) {}
};
struct OnlyMove {
  int v;
  OnlyMove(int x) : v(x) {}
  OnlyMove(OnlyMove &&o) : v(o.v + 1) {}
};
int cpp_test_entry() {
  int k = 5;
  std::pair<Pinned, Pinned> p(std::piecewise_construct, std::forward_as_tuple(1, 2L), std::forward_as_tuple());
  std::pair<const int, Ref> q(std::piecewise_construct, std::make_tuple(3),
                              std::forward_as_tuple(k, std::unique_ptr<int>(new int(9))));
  std::pair<std::string, Pinned> s(std::piecewise_construct, std::tuple<int, char>(4, 'x'),
                                   std::tuple<char, int>('a', 6));
  q.second.r += 10;
  Thrower t(1);
  Nothrow n(1);
  OnlyMove o(1);
  Thrower t2(std::move_if_noexcept(t));
  Nothrow n2(std::move_if_noexcept(n));
  OnlyMove o2(std::move_if_noexcept(o));
  return p.first.a + p.first.b * 2 + p.second.a * 3 + p.second.b * 5 + k * 7 + *q.second.p * 11 + q.first * 13 +
         (int)s.first.size() * 17 + s.second.a * 19 + s.second.b * 23 + t2.v * 1000 + n2.v * 200000 + o2.v * 3000000;
}
'''),
]
INVALID = [
    ('struct V{int k;V(const int&x):k(x){}};int main(){V v{1.5};return v.k;}', 'cpp.narrowing-conversion'),
    ('#include <type_traits>\nstd::enable_if<false,int>::type x;int main(){return 0;}', 'cpp.no-member'),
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
