"""Lambda-expressions: captures, results, and closures in templates and members.

N4659 [expr.prim.lambda]. A name in the body denotes the entity of the
enclosing function. If the closure captures it by copy, the name denotes the
copy. Each lambda-expression has a type of its own, also as a template argument.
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
    ('copy', 42, '''
static int check(){int x=3;auto f=[x](int y)->int{return x+y;};x=100;return f(4)-7;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('reference', 42, '''
static int check(){int x=3;auto f=[&x](int y){x+=y;return x;};f(4);return f(1)+x-16;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('default-reference', 42, '''
static int check(){int x=3,z=2;auto f=[&](int y){x+=y*z;};f(4);z=1;f(1);return x-12;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('default-copy', 42, '''
static int check(){int x=3,z=2;auto f=[=](int y){return x*z+y;};x=9;z=9;return f(1)-7;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('arguments', 42, '''
template<class F>int call(F f,int n){return f(n);}
static int check(){int k=2;return call([k](int a){return a*k;},21)-42+call([](int a){return a;},3)-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('retained-member-template', 42, '''
template<class T>struct C{T a;T b;};
template<class T>struct S{T v;template<class U>U run(const U*cc,unsigned long ido)const{auto CC=[cc,ido](unsigned long a,unsigned long b)->const U&{return cc[a+ido*b];};auto W=[cc](unsigned long i){return cc[i];};return CC(1,1)+W(0)+(U)v;}};
static int check(){double d[4]={1,2,4,8};S<int> s{5};return (int)s.run(d,2)-14;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('this', 42, '''
struct S{int v;int get()const{return v;}int run(int n){auto f=[this,n]{return v+get()+n;};v=10;auto g=[&]{v+=n;return this->v;};return f()+g();}};
static int check(){S s{1};return s.run(2)-22-12;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('class-objects', 42, '''
struct P{int a,b;};
static int check(){P p{1,2};auto f=[p]{return p;};auto g=[&p]()->P&{return p;};p.a=5;g().b=7;return f().a*10+f().b+p.a+p.b-24;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('nested', 42, '''
static int check(){int n=0;auto f=[&](int i){auto g=[&,i](int j){n+=i*j;return n;};return g(2)+g(3);};return f(4)+n-28-20;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('constants', 42, '''
static int check(){const int n=4;auto f=[](int i){return i+n;};constexpr long m=3;auto g=[](long i){long a[m]={1,2,3};return a[i]+m;};return f(1)+(int)g(2)-11;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('mutable', 42, '''
static int check(){int c=0;auto f=[c]()mutable{return ++c;};f();f();auto g=f;return f()*10+g()+c-33;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('init-captures', 42, '''
static int check(){int a=2;auto f=[b=a*3,&r=a](int x){r+=x;return b+r;};return f(4)+a-18;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('class-template-argument', 42, '''
template<class H>struct W{H h;explicit W(const H&x):h(x){}int go(int v)const{return h(v);}static int two(){return 2;}};
static int check(){int k=3;auto h=[k](int v){return v*k;};W<decltype(h)> w(h);k=9;return w.go(4)+w.two()-14;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('function-pointer', 42, '''
static int apply(int(*f)(int),int x){return f(x);}
static int twice(int x){return 2*x;}
static int check(){int(*p)(int)=twice;auto f=[p](int x){return apply(p,x)+p(x);};return f(3)-12;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('array-reference', 42, '''
static int check(){int a[3]={1,2,3};auto s=[&a]{int t=0;for(int i:a)t+=i;return t;};a[0]=10;return s()-15;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('deduced-results', 42, '''
static int check(){auto f=[](int i){if(i<0)return 1.5;return 2.5;};auto v=[]{};v();return (int)(f(-1)*2+f(1)*2)-8;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('local-class', 42, '''
static int check(){struct L{int a;long b;};L l{3,4};auto f=[&l](int x){l.a+=x;return l;};L m=f(2);return m.a+l.a+(int)m.b-14;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('reference-entities', 42, '''
int g(int&x){auto f=[x]{return x;};auto h=[&x]{x=8;};h();return f()*10+x;}
static int check(){int q=5;return g(q)-58;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('butterfly', 42, '''
#include <cstddef>
template<typename T>struct cx{T r,i;cx&operator+=(const cx&o){r+=o.r;i+=o.i;return *this;}};
template<typename T0>struct K{template<bool fwd,typename T>void pass(size_t ido,const T*cc,T*ch,const cx<T0>*wa)const{
auto CH=[ch,ido](size_t a,size_t b)->T&{return ch[a+ido*b];};auto CC=[cc,ido](size_t a,size_t b)->const T&{return cc[a+ido*b];};
auto WA=[wa,ido](size_t x,size_t i){return wa[i-1+x*(ido-1)];};
for(size_t i=0;i<ido;++i){CH(i,0)=CC(i,1);CH(i,0)+=CC(i,0);if(i>0)CH(i,0).r*=WA(0,i).r*(fwd?1:-1);}}};
static int check(){cx<double> in[4]={{1,2},{3,4},{5,6},{7,8}};cx<double> out[2]={{0,0},{0,0}};cx<double> w[2]={{2,0},{3,0}};K<double> k;k.pass<true>(2,in,out,w);return (int)(out[0].r+out[0].i+out[1].r+out[1].i)-46;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('called-at-once', 42, '''
static int check(){int x=1;return [&]{x=5;return x;}()+[](int a){return a;}(3)+x-13;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('copies-of-a-closure', 42, '''
static int check(){int x=3;auto f=[&x](int y){return x+y+x;};auto c=f;const auto d=c;x=1;return c(1)+d(2)-7;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('forwarded-callables', 42, '''
template<class F>void each(int n,F&&f){for(int i=0;i<n;++i)f(i);}
template<class F>void once(const F&f){f();}
static int check(){int s=0;each(4,[&](int i){s+=i;});once([&]{s*=2;});auto g=[&s](int i){s-=i;};each(3,g);return s-9;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('destructors-in-the-body', 42, '''
struct S{S(int a):v(a){}~S(){--n;}int v;static int n;};
int S::n=0;
static int check(){int r=0;auto f=[&r](int k){S s(k);S::n++;if(k>1)return s.v;r=7;return 0;};int a=f(3)+f(0);return a+r-10+S::n;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('class-results', 42, '''
struct A{int v;A(int x):v(x){}A(const A&o):v(o.v){}~A(){}};
static int check(){A a(3);auto f=[&a](int k){return A(a.v+k);};A b=f(2);auto g=[&]{A c(b);c.v++;return c;};return f(1).v+b.v+g().v-15;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('associated-functions', 42, '''
namespace n{struct T{int k;};int use(T t){return t.k;}}
static int check(){n::T t{4};auto f=[t]{return use(t);};auto g=[&]{return use(t)+t.k;};return f()+g()-12;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('base-members', 42, '''
struct B{int b;int bm(){return b;}static int s(){return 1;}};
struct D:B{int d;int go(){auto f=[this]{return b+d+bm()+s();};auto g=[&]{d=4;return [this]{return d+b;}();};return f()+g();}};
static int check(){D x;x.b=2;x.d=3;return x.go()-14;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('constructor-and-destructor', 42, '''
struct S{int v;S(int k):v(0){auto f=[this,k]{v=k;};f();}~S(){auto g=[&]{v=0;};g();}};
static int check(){S s(5);return s.v-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('template-body', 42, '''
template<class T>static T run(T x){struct L{T v;};L l{x};auto f=[&l](int k)->T{l.v+=k;return l.v;};f(1);return f(2);}
static int check(){return run(3)+(int)run(1.5)-10;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('init-capture-types', 42, '''
static int check(){int i=1;auto f=[i=i+1,j=2.5f](int k){return i*k+j;};return (int)f(3)-8;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('loops', 42, '''
static int check(){int t=0;for(int i=0;i<3;++i){auto f=[i,&t]{t+=i*i;};f();}int k=3;while([&]{return k>0;}()){--k;t++;}return t-8;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('addresses', 42, '''
static int check(){int x=1;auto f=[&x](){return &x;};*f()=9;const int c=2;auto g=[c]{return &c;};auto h=[&c]{return c;};return x-9+*g()-2+h()-2;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('guard', 42, '''
#include <utility>
template<class F>struct Guard{F f;Guard(F&&g):f(std::move(g)){}~Guard(){f();}};
static int check(){int r=1;{auto f=[&r]{r=5;};Guard<decltype(f)> g(std::move(f));if(r!=1)return 1;}return r-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('namespace-objects', 42, '''
enum E{A,B=5};
int glob=3;
static int sg=4;
static int check(){auto f=[](E e){static_assert(B==5,"");return e+glob+sg+A;};return f(B)-12;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('reference-result', 42, '''
static int check(){int a=1,b=2;auto f=[&a,b]()mutable->int&{a+=b;b+=10;return a;};f()+=100;return f()-115;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('captured-closures', 42, '''
static int check(){int n=3;auto fact=[](int k){int r=1;for(;k>1;--k)r*=k;return r;};auto twice=[&fact](int k){return 2*fact(k);};auto thrice=[&fact,n](int k){return n*fact(k);};return twice(3)+thrice(3)-30;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('scalar-kinds', 42, '''
static int check(){double d=1.5;float g=0.5f;const char*s="ab";bool q=true;auto f=[=](long k){return q?d+g+s[k]:0.0;};return (int)f(1)-100;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('shadowing', 42, '''
static int check(){int x=2;auto f=[&](int x){return x*2;};auto g=[&]{int x=7;return x;};return f(5)+g()+x-19;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('static-object', 42, '''
static int check(){auto f=[]{static int k=3;return ++k;};f();return f()-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('mutable-inside', 42, '''
static int check(){int x=1;auto f=[&x]{auto g=[x]()mutable{x++;return x;};return g()+x;};return f()-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('move-only-object', 42, '''
struct M{int a;M(int a):a(a){}M(M&&o):a(o.a){o.a=0;}};
static int check(){M m(3);auto f=[&m]{return m.a;};return f()-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('generic-forms', 572047, r'''
#include <cstddef>
struct P { int a; int id() const { return a; } };
int cpp_test_entry() { auto twice = [](auto v) { return v + v; }; auto add = [](auto a, auto b) { return a + b; }; auto id = [](const auto &p) { return p.id(); }; auto bump = [](auto &x) { x += 1; }; auto fwd = [](auto &&x) { return sizeof(x); }; auto ptr = [](const auto *p) { return *p; }; int n = 4; long l = 5; bump(n); bump(l); P p{9}; int r = twice(3) + int(twice(2.5)) * 10; r = r * 10 + int(add(n, l)); r = r * 10 + id(p); r = r * 10 + int(fwd(l)) + int(fwd('c')) + ptr(&n); auto mixed = [](int k, auto v, double d) -> long { return long(k * v + d); }; return r * 10 + int(mixed(2, 3u, 1.5)); }
'''),
    ('generic-captures', 45819, r'''
struct S { int base = 7; int run(int k) { auto f = [this, k](auto v) { return base * k + int(v); }; auto g = [&](auto v) mutable { k += int(v); base++; return k; }; int r = f(2) + f(1.5); r = r * 100 + g(3) + g(2L); return r * 10 + base + k; } };
int cpp_test_entry() { S s; int total = 0; const int fixed = 6; auto acc = [&total](auto v, bool twice) { total += int(v) * (twice ? 2 : 1); }; acc(3, true); acc(4L, false); acc('a', false); auto by = [=](auto v) { return v * total + fixed; }; int r = by(2); total = 0; r += by(1L); auto init = [q = r + 1](auto v) { return q - v; }; return s.run(3) + r + int(init(5)); }
'''),
    ('generic-algorithms', 2510, r'''
#include <algorithm>
#include <utility>
struct Item { int id; int w; }; template <class F, class... A> auto apply(F &&f, A &&...a) { return f(std::forward<A>(a)...); }
int cpp_test_entry() { Item items[4] = {{4, 1}, {8, 2}, {15, 3}, {16, 4}}; int wanted = 15; auto *it = std::find_if(items, items + 4, [wanted](const auto &m) { return m.id == wanted; }); int n = int(it - items); auto none = std::find_if(items, items + 4, [&](const auto &m) { return m.w > 9; }); auto sum = [](auto... xs) { return (xs + ... + 0); }; auto count = [](auto &&...xs) { return sizeof...(xs); }; int r = apply([](auto a, auto b) { return a * b; }, 6, 7L); auto nested = [](auto a) { return [a](auto b) { return a - b; }; }; return n * 1000 + int(none - items) * 100 + sum(1, 2L, 3) * 10 + int(count(1, 'c', 2.0)) + r + int(nested(9)(4)); }
'''),
    ('generic-results', 5424, r'''
#include <type_traits>
int cpp_test_entry() { auto pick = [](auto a) { if constexpr (std::is_pointer_v<decltype(a)>) return *a; else return a; }; int x = 5; static_assert(std::is_same_v<decltype(pick(&x)), int>, ""); static_assert(std::is_same_v<decltype(pick(1.5)), double>, ""); static_assert(std::is_invocable_v<decltype(pick), int>, ""); auto fact = [](auto self, int n) -> int { return n < 2 ? 1 : n * self(self, n - 1); }; auto nothing = [](auto) {}; nothing(3); nothing("s"); static_assert(noexcept(nothing) , ""); return pick(&x) * 1000 + int(pick(2.5)) * 200 + fact(fact, 4); }
'''),
    ('namespace-constants', 11, r'''
inline constexpr bool yes = [] { return sizeof(long) == 8; }(); constexpr int n = [](int a) { int s = 0; for (int i = 0; i <= a; ++i) s += i; return s; }(4); static_assert(yes && n == 10, ""); int cpp_test_entry() { return n + yes; }
'''),
    ('variable-template-instances', 127, r'''
#include <limits>
template <class T> inline constexpr bool small = [] { using L = std::numeric_limits<T>; if constexpr (L::is_specialized && !L::is_integer) { return L::digits < 30; } else { return false; } }(); static_assert(small<float> && !small<double> && !small<int>, ""); template <class T> constexpr int width = [](int k) { return int(sizeof(T)) * k; }(3); int cpp_test_entry() { return small<float> * 100 + width<long> + width<char>; }
'''),
    ('namespace-closures', 1841, r'''
namespace lib { static const auto twice = [](int x) { return x * 2; }; const auto add = [](auto a, auto b) { return a + b; }; } struct S { static constexpr auto op = [](int v) { return v + 1; }; static constexpr int start = [] { return 7; }(); }; int start = [] { int r = 1; for (int i = 0; i < 5; ++i) r *= 2; return r; }();
int cpp_test_entry() { int s = lib::twice(4) + lib::add(1, 2) + int(lib::add(1.5, 2.0) * 2); return s * 100 + start + S::op(1) + S::start; }
'''),
    ('closures-of-class-templates', 6612, r'''
template <class T> struct Holder { static constexpr auto size = [](int k) { return int(sizeof(T)) * k; }; static constexpr int three = [] { return int(sizeof(T)) + 3; }(); }; int cpp_test_entry() { return Holder<long>::size(2) * 100 + Holder<char>::size(5) + Holder<short>::three * 1000 + Holder<int>::three; }
'''),
    ('static-members', 7030812, r'''
#include <atomic>
struct G { static std::atomic<const int *> state; static bool on; static int n; static void set(const int *p);
  static int all(int k) { auto f = [&](int a) { return n * a + k + (on ? 1 : 0); }; auto g = [=] { return n + k; };
  auto h = [] { return n; }; return f(2) + g() * 100 + h() * 10000; } }; std::atomic<const int *> G::state{nullptr};
  bool G::on{false}; int G::n = 3;
void G::set(const int *p) { static bool once [[maybe_unused]] = [&]() { state.store(p, std::memory_order_release);
  on = true; return true; }(); }
int cpp_test_entry() { static int v = 7; G::set(&v); return *G::state.load() * 1000000 + G::all(5); }
'''),
]
INVALID = [
    ('int main(){int x=3;int secret=4;auto f=[x](int y){return x+y+secret;};return f(1);}', 'cpp.lambda-uncaptured'),
    ('int main(){int x=3;auto f=[x](int y){return x+y;};return f.x;}', 'cpp.no-member'),
    ('int main(){int x=3;auto f=[x](int y){return x+y;};auto c=f;f=c;return 0;}', 'cpp.deleted-function'),
    ('int main(){int x=3;auto f=[x](int x){return x;};return f(1);}', 'cpp.lambda-capture-parameter'),
    ('int main(){int x=3;auto f=[x]{x=4;};f();return 0;}', 'cpp.const-assignment'),
    ('int main(){int x=3;auto f=[x,x]{return x;};return f();}', 'cpp.invalid-lambda-capture'),
    ('int main(){int x=3;auto f=[&,&x]{return x;};return f();}', 'cpp.invalid-lambda-capture'),
    ('int main(){int x=3;auto f=[=,x]{return x;};return f();}', 'cpp.invalid-lambda-capture'),
    ('int g=1;int main(){auto f=[g]{return g;};return f();}', 'cpp.invalid-lambda-capture'),
    ('int main(){auto f=[](int a){if(a)return 1;return 2.0;};return f(1);}', 'cpp.invalid-placeholder'),
    ('struct S{int v;int run(){auto f=[]{return v;};return f();}};int main(){S s{1};return s.run();}', 'cpp.lambda-uncaptured'),
    ('int main(){auto f=[this]{return 1;};return f();}', 'cpp.this-outside-member'),
    ('int main(){return sizeof([]{return 1;});}', 'cpp.lambda-unevaluated'),
    ('int main(){auto f=[]{return 1;};decltype(f) g;return g();}', 'cpp.deleted-function'),
    ('int main(){auto f=[](int a)->int{return a;};return f();}', 'cpp.no-viable-overload'),
    ('int main(){auto f=[]{return {1,2};};return 0;}', 'cpp.invalid-placeholder'),
    ('int main(){auto f=[y]{return 1;};return 0;}', 'cpp.undeclared'),
    ('int main(){const int x=3;auto f=[&x]{x=4;};f();return 0;}', 'cpp.const-assignment'),
    ('int main(){auto f=[]{return 1;};decltype(f) g{};return g();}', 'cpp.deleted-function'),
    ('int main(){auto f=[](int a)->void{return a;};f(1);return 0;}', 'cpp.return-value-in-void'),
    ('int main(){auto f=[](auto a,auto b){return a+b;};return f(1);}', 'cpp.no-viable-overload'),
    ('int main(){int x=3;auto f=[x](auto x){return x;};return f(1);}', 'cpp.lambda-capture-parameter'),
    ('template<class T>struct B{T v;};int main(){auto f=[](B<auto> b){return b.v;};return f(B<int>{0});}',
     'cpp.unsupported.lambda'),
    ('int main(){int x=3;auto f=[](auto a){return a+x;};return f(1);}', 'cpp.lambda-uncaptured'),
    ('int main(){int x=3;auto f=[x](auto a){x=a;return x;};return f(1);}', 'cpp.const-assignment'),
    ('struct S{int v;int run()const{auto f=[this]{v=2;};f();return 1;}};int main(){S s{1};return s.run();}', 'cpp.const-assignment'),
    ('int n=3;auto f=[=]{return n;};int main(){return f()-3;}', 'cpp.invalid-lambda-capture'),
]
GAPS = [
    ('int main(){int(*p)(int)=[](auto a){return a;};return p(1)-1;}', 'cpp.unsupported.class-values'),
    ('auto f=[n=5]()mutable{return ++n;};int main(){return f()-6;}', 'cpp.unsupported.static-class-lifetime'),
    ('struct S{int v;int run(){auto f=[*this]{return v;};v=9;return f();}};int main(){S s{1};return s.run()-1;}', 'cpp.unsupported.lambda'),
    ('int main(){int a[2]={1,2};auto f=[a]{return a[1];};a[1]=5;return f()-2;}', 'cpp.unsupported.lambda'),
    ('int f(int a=[]{return 3;}()){return a;}int main(){return f()-3;}', 'cpp.unsupported.lambda'),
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
