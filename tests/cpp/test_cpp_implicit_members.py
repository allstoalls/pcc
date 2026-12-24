"""Special member functions that the class does not define.

N4659 [class.ctor], [class.dtor], [class.copy.ctor], [class.copy.assign].
An implicit or defaulted member works on the bases and then on the members in
declaration order, with the function that overload resolution selects for each.
It is deleted if one of them has no usable function. The traced programs
compare each call with a literal that the reference compiler must also produce.

INVALID programs are ill-formed. GAPS are valid C++17 that is not implemented.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PRELUDE = '''static char trace[4096];
static int length;
static void put(char c) { trace[length++] = c; }
static void number(long n) {
    if (n < 0) { put('-'); n = -n; }
    if (n > 9) number(n / 10);
    put((char)('0' + n % 10));
}
static void print(const char *f, long a, long b, long c, long d) {
    for (; *f; ++f) {
        if (*f != '%') { put(*f); continue; }
        if (*++f == 'c') put((char)a); else number(a);
        a = b; b = c; c = d;
    }
}
static void print(const char *f) { print(f, 0, 0, 0, 0); }
static void print(const char *f, long a) { print(f, a, 0, 0, 0); }
static void print(const char *f, long a, long b) { print(f, a, b, 0, 0); }
static void print(const char *f, long a, long b, long c) { print(f, a, b, c, 0); }
static void print(const char *f, const char *s) {
    for (; *f; ++f) {
        if (*f != '%') { put(*f); continue; }
        ++f;
        while (*s) put(*s++);
    }
}
static int differs(const char *expected) {
    int i = 0;
    for (; expected[i]; ++i) if (trace[i] != expected[i]) return i + 1;
    return i != length;
}
'''

PROGRAMS = [
    ('each-member-is-copied-moved-and-assigned', '', '''
struct A{int v;A(int x):v(x){print("A%d ",v);}A(const A&o):v(o.v){print("copy%d ",v);}A(A&&o):v(o.v){o.v=0;print("move%d ",v);}A&operator=(const A&o){v=o.v;print("ca%d ",v);return *this;}A&operator=(A&&o){v=o.v;o.v=0;print("ma%d ",v);return *this;}~A(){print("~%d ",v);}};
struct B{A a;int k;A b;int arr[3];B(int x):a(x),k(x),b(x+1){arr[0]=x;arr[1]=x+1;arr[2]=x+2;}};
static B make(int x){B r(x);r.k=9;return r;}
static B pick(int x){B p(x),q(x+10);if(x>3)return p;return q;}
static void run() {
    B b(3);B c(b);B d(static_cast<B&&>(b));c=d;c=static_cast<B&&>(d);B e=make(5);e=make(7);B f=pick(4);print("%d %d %d %d ",c.arr[2],e.k,f.arr[1],b.a.v);
}
static int check() {
    run();
    return differs("A3 A4 copy3 copy4 move3 move4 ca3 ca4 ma3 ma4 A5 A6 A7 A8 ma7 ma8 ~0 ~0 A4 A5 A14 A15 move4 move"
    "5 ~15 ~14 ~0 ~0 5 9 5 0 ~5 ~4 ~8 ~7 ~0 ~0 ~4 ~3 ~0 ~0 ");
}
'''),
    ('default-constructor-and-destructor', '', '''
struct A{int v;A():v(7){print("A ");}~A(){print("~%d ",v);}};
struct B{int k;A a;A b;};
struct D:B{int z;};
struct E{B b;int q=4;};
static void run() {
    B b;b.k=1;D d;d.z=2;E e;B*p=new B;p->a.v=1;delete p;B v=B();print("%d %d %d ",v.k,e.q,d.a.v);
}
static int check() {
    run();
    return differs("A A A A A A A A ~7 ~1 A A 0 4 7 ~7 ~7 ~7 ~7 ~7 ~7 ~7 ~7 ");
}
'''),
    ('empty-list-zeroes-the-aggregate-and-constructs', '', '''
struct A{int v;A():v(7){print("A ");}~A(){print("~%d ",v);}};
struct B{int k;A a;A b;};
static void run() {
    B l{};print("%d ",l.k);print("%d ",B{}.k);
}
static int check() {
    run();
    return differs("A A 0 A A 0 ~7 ~7 ~7 ~7 ");
}
'''),
    ('copy-that-throws-destroys-the-copied-members', '', '''
struct A{int v;A(int x):v(x){}A(const A&o):v(o.v){if(v==5)throw 1;}~A(){print("~%d ",v);}};
struct B{A a;A b;B(int x,int y):a(x),b(y){}};
static void run() {
    B b(4,5);try{B c(b);}catch(int e){print("caught %d ",e);}
}
static int check() {
    run();
    return differs("~4 caught 1 ~5 ~4 ");
}
'''),
    ('member-initializers-and-new', '', '''
struct A{int v;A(int x):v(x){print("A%d ",v);}A(const A&o):v(o.v){print("copy%d ",v);}A(A&&o):v(o.v){o.v=0;print("move%d ",v);}A&operator=(const A&o){v=o.v;print("ca%d ",v);return *this;}A&operator=(A&&o){v=o.v;o.v=0;print("ma%d ",v);return *this;}~A(){print("~%d ",v);}};
struct B{A a;B(int x):a(A(x)){}B(const A&x):a(x){}};
static void run() {
    B b(1);B c(A(2));B*p=new B(c);print("%d ",p->a.v);delete p;
}
static int check() {
    run();
    return differs("A1 A2 copy2 ~2 copy2 2 ~2 ~2 ~1 ");
}
'''),
    ('results-temporaries-and-exceptions', '', '''
struct A{int v;explicit A(int x=6):v(x){}A(const A&o):v(o.v){print("copy%d ",v);}~A(){print("~%d ",v);}};
struct B{A a;int k;};
static B f(){B b;b.k=2;return b;}
static int g(const B&b){return b.a.v+b.k;}
static void run() {
    print("%d ",g(f()));print("%d ",f().k);B x=f();B y=B();print("%d %d ",x.k,y.k);try{throw x;}catch(B&e){print("e%d ",e.a.v);}
}
static int check() {
    run();
    return differs("8 ~6 2 ~6 2 0 copy6 e6 ~6 ~6 ~6 ");
}
'''),
    ('bases-are-copied-first', '', '''
struct A{int v;A(int x):v(x){print("A%d ",v);}A(const A&o):v(o.v){print("copy%d ",v);}A(A&&o):v(o.v){o.v=0;print("move%d ",v);}A&operator=(const A&o){v=o.v;print("ca%d ",v);return *this;}A&operator=(A&&o){v=o.v;o.v=0;print("ma%d ",v);return *this;}~A(){print("~%d ",v);}};
struct M{int m;M():m(1){}M(const M&o):m(o.m){print("M%d ",m);}};
struct D:A{M m;int k;D():A(3),k(4){}};
static void run() {
    D d;D e(d);D f(3 ? e : d);D g(static_cast<D&&>(e));g=d;print("%d %d ",g.k,e.v);
}
static int check() {
    run();
    return differs("A3 copy3 M1 copy3 M1 move3 M1 ca3 4 0 ~3 ~3 ~0 ~3 ");
}
'''),
    ('polymorphic-classes-keep-their-vptr', '', '''
struct V{int k;int m;V():k(3),m(0){}V(const V&o):k(o.k+1),m(0){}virtual int f(){return k;}};
struct W:V{int z;int y;W():z(5),y(0){}int f()override{return k+z;}};
static int check() {
    W w;W x(w);V&r=x;V y(w);V&s=y;W u;u=x;V&t=u;return (r.f()-9)|(s.f()-4)|(t.f()-9);
}
'''),
    ('slicing', '', '''
struct P{virtual int f(){return 1;}int a;int c;P():a(1),c(0){}};
struct Q:P{int f()override{return 2;}int b;int d;Q():b(2),d(0){}};
static int check() {
    Q q;P p(q);P&r=p;P z;z=q;P&s=z;Q q2;P&base=q2;Q o;o.a=9;o.b=8;base=o;return (r.f()-1)|(s.f()-1)|(q2.f()-2)|(q2.a-9)|(q2.b-2);
}
'''),
    ('derived-object-initializes-and-assigns-its-base', '', '''
struct D{int v;D(int x):v(x){}};
struct A:D{A():D(3){}};
struct B{A a;int k;B():k(1){}B(const D&d):k(d.v){}};
static int check() {
    A a;D d(a);D e(1);e=a;B b(a);B c(b);struct L{A a;int z;};L l;l.z=1;L m(l);m=l;return d.v-3+e.v-3+b.k-3+c.k-3+m.a.v-3;
}
'''),
    ('arrays-unions-and-bit-fields', '', '''
struct V{int v;V(int x):v(x){}V(const V&o):v(o.v+1){}V&operator=(const V&o){v=o.v+2;return *this;}};
enum E{X,Y};
struct A{int a[2][3];union{int i;float f;};const char*s;double d;bool b:1;E e;int(*p)(int);V v;A():s("q"),d(1.5),b(true),e(Y),p(nullptr),v(1){for(int i=0;i<6;++i)a[i/3][i%3]=i;this->i=77;}};
static int check() {
    A x;A y(x);A z;z.d=0;z.a[1][2]=0;z.i=0;z=y;return y.a[1][2]-5+y.i-77+(y.d!=1.5)+!y.b+(y.e!=Y)+y.v.v-2+z.a[1][2]-5+z.i-77+(z.d!=1.5)+z.v.v-4+(z.s[0]!='q');
}
'''),
    ('empty-bases-and-members', '', '''
struct E{};
struct A{int v;A(int x):v(x){}A(const A&o):v(o.v+1){}};
struct B:E{A a;E e;B(int x):a(x){}};
static int check() {
    B b(1);B c(b);c=b;return c.a.v-1;
}
'''),
    ('defaulted-moves-of-an-owner', '#include <utility>\n', '''
struct A{int*p;A():p(new int(1)){}A(A&&o):p(o.p){o.p=nullptr;}A&operator=(A&&o){int*t=p;p=o.p;o.p=t;return *this;}~A(){delete p;}};
struct B{A a;B(){}B(B&&)=default;B&operator=(B&&)=default;};
static int check() {
    B b;B c(std::move(b));if(b.a.p)return 1;b=std::move(c);return c.a.p?1:*b.a.p-1;
}
'''),
    ('move-only-members', '#include <utility>\n', '''
struct U{int*p;U():p(nullptr){}explicit U(int*q):p(q){}U(U&&o):p(o.p){o.p=nullptr;}U(const U&)=delete;U&operator=(U&&o){delete p;p=o.p;o.p=nullptr;return *this;}~U(){delete p;}};
struct S{U a,b;int n;S(int x):a(new int(x)),b(new int(x+1)),n(x){}};
static S mk(int x){S s(x);return s;}
static int check() {
    S s(3);S t(std::move(s));if(s.a.p||*t.b.p!=4)return 1;s=std::move(t);if(t.a.p||*s.a.p!=3)return 2;s=mk(8);return *s.b.p-9;
}
'''),
    ('move-assignment-from-a-value', '#include <utility>\n', '''
struct A{int v;A(int x):v(x){}A&operator=(A&&o){v=o.v;o.v=0;return *this;}};
struct B{A a;B():a(1){}};
static int check() {
    B b,c;c.a.v=5;b=std::move(c);b=B();return b.a.v-1+c.a.v;
}
'''),
    ('copy-that-takes-a-nonconst-reference', '', '''
struct A{int v;A(int x):v(x){}A(A&o):v(o.v+1){o.v=10;}};
struct B{A a;B(int x):a(x){}};
static int check() {
    B a(1);B b(a);return b.a.v-2+a.a.v-10;
}
'''),
    ('user-assignment-of-another-type-keeps-the-implicit-one', '', '''
struct A{int v;A(int x):v(x){}A(const A&o):v(o.v+1){}A&operator=(int x){v=x;return *this;}};
struct B{A a;B():a(1){}};
static int check() {
    A a(1),b(2);a=b;if(a.v!=2)return 1;a=7;B c,d;d.a=9;c=d;return c.a.v-9;
}
'''),
    ('protected-copy-of-a-base', '', '''
struct A{int v;A(int x):v(x){}protected:A(const A&o):v(o.v+1){}};
struct D:A{D():A(3){}};
static int check() {
    D f;D g(f);return g.v-4;
}
'''),
    ('const-members-are-copied', '', '''
struct U{int a;U(int x):a(x){}};
struct X{U u;const int k;X():u(1),k(2){}};
static int check() {
    X x;X y(x);const X z(y);X w=z;return w.u.a+w.k-3;
}
'''),
    ('declared-noexcept-on-defaulted-members', '#include <utility>\n', '''
struct A{A(){}A(const A&){}A(A&&)noexcept{}A&operator=(const A&){return *this;}};
struct N{A a;N(){}N(const N&)=default;N(N&&)noexcept=default;N&operator=(const N&)=default;N&operator=(N&&)noexcept=default;};
struct T{int v;T():v(0){}T(const T&o):v(o.v){if(v==3)throw 1;}};
struct M{T t;M(){}M(const M&)noexcept=default;};
static int check() {
    N n;N m(n);N k(std::move(n));m=k;k=std::move(m);M a;a.t.v=2;M b(a);return b.t.v-2;
}
'''),
    ('constructed-in-place', '', '''
struct A{int v;A(int x):v(x){}~A(){v=0;}};
struct B{A a;B(int x):a(x){}};
struct C{B b;int n;C():b(4),n(1){}};
static C g(){return C();}
static int check() {
    C c=g();C d{c};C*p=new C(g());int r=p->b.a.v+d.b.a.v+c.b.a.v;delete p;return r-12;
}
'''),
]
USES = [
    'struct M{~M(){}};struct O{M member;};void f(){O o{};}',
    'struct V{V(const int&a){}};int main(){V*v=new V(1);return 0;}',
    'struct M{int v;M(int x):v(x){}M(const M&o):v(o.v){}};struct A{M m;A(int x):m(x){}};static A f(const A&x){return x;}int main(){A a(1);A b=f(a);return b.m.v;}',
    'struct S{int v;S(int x):v(x){}S(const S&o):v(o.v+100){}~S(){v=0;}int get()const{return v;}};struct M{int v;M&operator=(const M&o){v=o.v;return *this;}};struct H{M m;H(){}~H(){}};void f(H&a,H&b){a=b;}',
    'struct S{int v;S(int x):v(x){}S(const S&o):v(o.v+100){}~S(){v=0;}int get()const{return v;}};struct W{int v;W(int x):v(x){}W&operator=(const char*){return *this;}};void f(W&a){a=5;}',
    'struct M{M(int n=1){}~M(){}};struct O{M member;O(){}};',
    'struct M{M(int n=1){}~M(){}};struct Middle{M member;};struct O{Middle member;O(){}~O(){}};',
    'struct M{~M(){}};struct O{M member;};void f(O*p){p->~O();}',
    'struct S{S(int){} };int f(){S a(1);S b(a);return 0;}',
    'struct S{S(int){}S(const S&,int){} };int f(){S a(1);S b(a);return 0;}',
    'struct S{S();};S::S(){}int f(){S s;S t=s;return 0;}',
    'struct S{S();};struct A{S s;};int f(){A a{};return 0;}',
    'struct M{M(){}};struct S{S()=default;M m;};',
    'struct B{B(){}};struct S:B{S()=default;};',
    'struct B{int x=1;};struct S:B{S()=default;};',
    'struct L{~L(){}};struct M{L leaf;};struct S{M member;~S()=default;};void f(S*p){p->~S();}',
    'int g_;struct R{R(){g_++;}~R(){g_--;}};struct Q{R r;int k;Q():k(2){}};int main(){{Q q;if(g_!=1||q.k!=2)return 1;}return g_;}',
    'struct S{S&operator=(int)=delete;int x;};int main(){S a;a.x=0;S b;b=a;return b.x;}',
    'template<class T>struct A{A(){}};template<class T>struct B:A<T>{};int run(){B<int> b;return 3;}',
    'struct S{~S();};struct A{S s;};int f(){A a;return 0;}',
    'struct S{~S();};struct A{S s;};int f(){A a{};return 0;}',
    'struct S{~S();};int f(){S a;S b=a;return 0;}',
    'struct S{S(int);};int f(){S a=42;S b=a;return 0;}',
    'struct S{S(int);};int f(){S a=42;S b={a};return 0;}',
    'struct B{B(){} virtual int f(){return 1;}};struct D:B{};',
    'struct T{~T(){}};struct S{T value;};int f(){S s;return 0;}',
    'struct M{M(){}~M(){}};struct O{M m;O():m(){}};',
    'struct M{M(int){}};struct O{M m;O(const O&other):m(other.m){}};',
    'struct M{~M(){}};struct O{M member;};void f(){O o;}',
    'struct M{~M(){}};struct Middle{M member;};struct O{Middle member;~O(){}};',
    'struct S{int v;S(int x):v(x){}S(S&&o):v(o.v+1){}};S*f(S&&s){return new S(static_cast<S&&>(s));}int main(){S a(4);S*p=f(static_cast<S&&>(a));int r=p->v;delete p;return r-5;}',
    'struct S{int v;S(int x):v(x){}S(S&&o):v(o.v+1){}~S(){}};struct T{S s;T(int x):s(x){}};int main(){T a(4);T b(static_cast<T&&>(a));return b.s.v-5;}',
    'template<class T>struct Box{Box(int);};void f(Box<int>*p){Box<int>b(*p);}',
    'template<class T>struct A{A(){}};template<class T>struct B:A<T>{};int main(){B<int> b;return 0;}',
    'struct B{B(){} virtual int f(){return 1;}};struct D:B{D(){}};int g(){D d;B b=d;return b.f();}',
    'struct B{int x;B(){x=1;}};struct D:B{};int f(){D d;return d.x;}',
]
INVALID = [
    ('struct A{int v;A(int x):v(x){}A(const A&)=delete;};struct B{A a;B():a(1){}};int main(){B b;B c(b);return c.a.v;}', 'cpp.use-of-deleted-function'),
    ('struct A{int v;A(int x):v(x){}};struct B{A a;};int main(){B b;return b.a.v;}', 'cpp.deleted-default-constructor'),
    ('class A{int v;A(const A&o):v(o.v){}public:A():v(1){}};struct B{A a;};int main(){B b;B c(b);return 0;}', 'cpp.use-of-deleted-function'),
    ('struct A{int v;A(int x):v(x){}A(A&o):v(o.v+1){}};struct B{A a;B(int x):a(x){}};int main(){const B a(1);B b(a);return b.a.v;}', 'cpp.no-viable-overload'),
    ('struct A{const int v;A(int x):v(x){}A(const A&o):v(o.v+1){}};struct B{A a;int k;B(int x):a(x),k(2){}};int main(){B a(1),b(2);b=a;return b.a.v;}', 'cpp.use-of-deleted-function'),
    ('struct U{int*p;U(U&&o):p(o.p){}U():p(nullptr){}};struct S{U a;};int main(){S s;S t(s);return 0;}', 'cpp.use-of-deleted-function'),
    ('struct U{int*p;U(U&&o):p(o.p){}U():p(nullptr){}};struct S{U a;~S(){}};int main(){S s;S t(static_cast<S&&>(s));return 0;}', 'cpp.use-of-deleted-function'),
    ('struct A{int v;A(int x):v(x){}protected:A(const A&o):v(o.v+1){}};struct D{A a;D():a(3){}};int main(){D f;D g(f);return g.a.v;}', 'cpp.use-of-deleted-function'),
    ('struct A{int v;A(int x):v(x){}A&operator=(A&&o){v=o.v;return *this;}};struct B{A a;B():a(1){}};int main(){B b,c;b=c;return 0;}', 'cpp.use-of-deleted-function'),
    ('struct A{A(){}private:~A(){}};struct B{A a;};int main(){B b;return 0;}', 'cpp.deleted-default-constructor'),
]
GAPS = [
    ('struct A{int v;A(int x):v(x){}A(const A&o):v(o.v){}~A(){}};struct B{A a;};int main(){B b{1};B c=b;return c.a.v-1;}', 'cpp.unsupported.class-initialization'),
    ('struct A{int v;A(int x):v(x){}A(A&)=default;};int main(){A a(1);A b(a);return b.v-1;}', 'cpp.unsupported.class-initialization'),
    ('struct A{A(const A&)=default;int v;};int main(){return 0;}', 'cpp.unsupported.class-initialization'),
    ('struct A{int v;A():v(1){}A(const A&o):v(o.v){}};struct B{A a[2];};int main(){B b;return b.a[0].v-1;}', 'cpp.unsupported.class-array-members'),
]


def text(headers, body):
    return headers + PRELUDE + body + 'int cpp_test_entry() { return 42 + check(); }\n'


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


@pytest.mark.parametrize('name,headers,body', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, headers, body):
    linux = units(text(headers, body), 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(linux) == compile_host_cpp(linux)


@pytest.mark.parametrize('name,headers,body', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, headers, body, tmp_path, monkeypatch):
    assert run_owned_cpp(units(text(headers, body)), tmp_path, monkeypatch) == 42


@pytest.mark.parametrize('name,headers,body', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, headers, body, tmp_path):
    assert run_reference_cpp((('unit.cpp', text(headers, body)),), tmp_path) == 42


@pytest.mark.integration
@pytest.mark.parametrize('name,headers,body', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_programs_run_on_linux_with_pcc_support_units(name, headers, body, tmp_path):
    from tests.cpp.owned_execution import Execution, assert_exact, run_executable, write_host_executable
    binary = tmp_path / 'owned'
    write_host_executable(compile_host_cpp(units(text(headers, body), 'x86_64-unknown-linux-gnu')), binary)
    assert_exact(run_executable(binary), Execution(42, (42).to_bytes(4, 'little'), b''))


@pytest.mark.parametrize('source', USES)
def test_each_use_of_an_implicit_member_defines_it(source):
    from pcc.frontends.c.evaluator.c_evaluator import _compile_preprocessed_translation_unit_artifact
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        text = units(source, target)[0][1]
        assert _compile_preprocessed_translation_unit_artifact('unit.cpp', text, target_triple=target)['ir_text']


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in USES] + [
    (source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message

