"""throw-expressions, try blocks and the destruction of objects on the way out.

N4659 [except.throw], [except.ctor], [except.handle], [except.spec]. Every
automatic object and temporary that is complete when an exception passes is
destroyed in the reverse order of construction, and so are the complete bases
and members of an object whose constructor fails. A new-expression then calls
the matching deallocation function. The programs note each step in `trace` and
compare it with a literal that the reference compiler must also produce.

INVALID programs are ill-formed. GAPS are valid C++17 that is not implemented.
"""
import signal
import subprocess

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
    ('abstract-catch', '', '''
struct Error { virtual int number() const = 0; };
struct Concrete : Error { int number() const override { return 42; } };
static int check() {
    try { throw Concrete(); }
    catch (const Error &e) { return e.number() - 42; }
    return 1;
}
'''),
    ('exception-ptr', '#include <exception>\n', '''
// C++17 [propagation]. Dependent throws may overlap the original handler.
struct Saved {
    int n;
    static int live;
    Saved(int n): n(n) { ++live; }
    Saved(const Saved &other): n(other.n) { ++live; }
    ~Saved() { --live; }
};
int Saved::live = 0;
static int check() {
    std::exception_ptr saved;
    if (saved || std::current_exception()) return 1;
    try { throw Saved(41); }
    catch (Saved &first) {
        saved = std::current_exception();
        std::nested_exception holder;
        if (holder.nested_ptr() != saved) return 6;
        try { holder.rethrow_nested(); }
        catch (Saved &again) { if (&again != &first) return 7; }
        try { std::rethrow_exception(saved); }
        catch (Saved &second) {
            if (&first != &second || saved != std::current_exception()) return 2;
            ++second.n;
        }
        if (saved != std::current_exception()) return 3;
    }
    if (Saved::live != 1 || std::current_exception()) return 4;
    std::exception_ptr copy(saved);
    saved = nullptr;
    try { std::rethrow_exception(copy); }
    catch (Saved &again) {
        copy = nullptr;
        if (again.n != 42 || Saved::live != 1) return 5;
    }
    return Saved::live;
}
'''),
    ('uncaught-values-pass-through-callers', '', '''
int f(int x){ if(x>2) throw x; return x; }
int g(int x){ return f(x)+1; }
static void run() {
  for(int i=0;i<5;++i){
    try { print("%d/", g(i)); }
    catch(int e){ print("caught %d/", e); }
  } }
static int check() {
    run();
    return differs("1/2/3/caught 3/caught 4/");
}
'''),
    ('objects-are-destroyed-in-reverse', '', '''
struct D{ int n; D(int k):n(k){print("+%d ",n);} ~D(){print("-%d ",n);} };
void h(int x){ D a(x); D b(x+1); if(x==2) throw 1.5; if(x==3) throw "text"; D c(x+2); if(x==4) throw x; }
static void run() {
  for(int i=0;i<5;++i){
    D outer(100+i);
    try { D t(50); h(i); print("ok "); }
    catch(int e){ print("int %d ", e); }
    catch(const char*s){ print("str %s ", s); }
    catch(...){ print("other "); }
    print("/");
  } }
static int check() {
    run();
    return differs("+100 +50 +0 +1 +2 -2 -1 -0 ok -50 /-100 +101 +50 +1 +2 +3 -3 -2 -1 ok -50 /-101 +102 +50 +2 +3 -"
    "3 -2 -50 other /-102 +103 +50 +3 +4 -4 -3 -50 str text /-103 +104 +50 +4 +5 +6 -6 -5 -4 -50 int "
    "4 /-104 ");
}
'''),
    ('standard-exception-classes', '#include <stdexcept>\n#include <new>\n', '''
void f(int k){
  if(k==0) throw std::runtime_error("rt");
  if(k==1) throw std::invalid_argument("ia");
  if(k==2) throw std::bad_alloc();
  if(k==3) throw std::out_of_range("oor");
  if(k==4) throw 7L;
}
static void run() {
  for(int i=0;i<6;++i){
    try{ f(i); print("none/"); }
    catch(const std::bad_alloc &e){ print("bad_alloc %s/", e.what()); }
    catch(const std::logic_error &e){ print("logic %s/", e.what()); }
    catch(const std::exception &e){ print("exc %s/", e.what()); }
    catch(...){ print("dots/"); }
  }
}
static int check() {
    run();
    return differs("exc rt/logic ia/bad_alloc std::bad_alloc/logic oor/dots/none/");
}
'''),
    ('temporaries', '', '''
struct T{ int n; T(int k):n(k){print("+%d ",n);} T(int k,int):n(k){} T(const T&o):n(o.n+100){print("c%d ",n);} ~T(){print("-%d ",n);} int get()const{ if(n%10==3) throw n; return n; } int use(const T&b)const{ if(b.n==7) throw n; return n*b.n; } };
static T make(int k){ T t(k); if(k==5) throw 'x'; return t; }
static void run() {
  try{ print("[%d] ", T(1).use(T(2,0))); }catch(int e){print("i%d ",e);}
  try{ print("[%d] ", T(1).use(T(7,0))); }catch(int e){print("i%d ",e);}
  try{ print("[%d] ", T(13).get()); }catch(int e){print("i%d ",e);}
  try{ print("[%d] ", make(4).get()); }catch(int e){print("i%d ",e);}
  try{ print("[%d] ", make(5).get()); }catch(char e){print("ch%d ",e);}
  try{ bool q=true; int r = q ? T(1).get() + 5 : T(2).get(); print("r%d", r); r = !q ? 1 : T(3).get(); }catch(int e){print("i%d ",e);}
  try{ int z=1; int r = z && T(4).get() && T(23).get(); print("r%d", r);}catch(int e){print("i%d ",e);}
}
static int check() {
    run();
    return differs("+1 [2] -2 -1 +1 -7 -1 i1 +13 -13 i13 +4 [4] -4 +5 -5 ch120 +1 -1 r6+3 -3 i3 +4 +23 -23 -4 i23 ");
}
'''),
    ('constructed-subobjects', '', '''
struct M{ int n; M(int k):n(k){ if(k<0) throw k; print("+M%d ",n);} ~M(){print("-M%d ",n);} };
struct B{ B(){print("+B ");} ~B(){print("-B ");} };
struct S:B{ M a; M b; int k; S(int x,int y):a(x),b(y),k(x+y){ if(k==10) throw 'k'; print("+S ");} ~S(){print("-S ");} };
static void run() {
  int t[4][2]={{1,2},{1,-2},{-1,2},{4,6}};
  for(int i=0;i<4;++i){
    try{ S s(t[i][0],t[i][1]); print("body "); }catch(int e){print("i%d ",e);}catch(char c){print("c%c ",c);} print("/");
    try{ S *p=new S(t[i][0],t[i][1]); print("body "); delete p; }catch(int e){print("i%d ",e);}catch(char c){print("c%c ",c);} print("/");
  }
}
static int check() {
    run();
    return differs("+B +M1 +M2 +S body -S -M2 -M1 -B /+B +M1 +M2 +S body -S -M2 -M1 -B /+B +M1 -M1 -B i-2 /+B +M1 -M"
    "1 -B i-2 /+B -B i-1 /+B -B i-1 /+B +M4 +M6 -M6 -M4 -B ck /+B +M4 +M6 -M6 -M4 -B ck /");
}
'''),
    ('rethrow-and-exception-objects', '', '''
struct E{ int n; E(int k):n(k){print("+E%d ",n);} E(const E&o):n(o.n){print("cE%d ",n);} ~E(){print("-E%d ",n);} };
struct F:E{ F(int k):E(k){} F(const F&o):E(o){} ~F(){print("-F ");} };
void inner(int k){
  try{ if(k&1) throw F(k); E e(k); throw e; }
  catch(F &f){ print("inF%d ",f.n); f.n+=10; throw; }
  catch(E e){ print("inE%d ",e.n); e.n=99; if(k==2) throw; if(k==4) throw 5; }
  print("after ");
}
static void run() {
  for(int k=1;k<7;++k){
    try{ inner(k); }
    catch(const E&e){ print("outE%d ",e.n); }
    catch(int i){ print("outi%d ",i); }
    print("/");
  }
}
static int check() {
    run();
    return differs("+E1 inF1 outE11 -F -E11 /+E2 cE2 -E2 cE2 inE2 -E99 outE2 -E2 /+E3 inF3 outE13 -F -E13 /+E4 cE4 -"
    "E4 cE4 inE4 -E99 -E4 outi5 /+E5 inF5 outE15 -F -E15 /+E6 cE6 -E6 cE6 inE6 -E99 -E6 after /");
}
'''),
    ('handler-types', '', '''
struct A{};
struct B:A{};
struct C:private A{};
enum Color{red,green};
enum class K{a,b};
template<class T> void th(T t){ throw t; }
template<class T> const char* who(T t){
  try{ throw t; }
  catch(const A*){ return "const A*"; }
  catch(const char*){ return "const char*"; }
  catch(void*){ return "void*"; }
  catch(const void*){ return "const void*"; }
  catch(Color){ return "Color"; }
  catch(K){ return "K"; }
  catch(double){ return "double"; }
  catch(unsigned){ return "unsigned"; }
  catch(int(*)(int)){ return "fp"; }
  catch(...){ return "..."; }
}
int fn(int x){return x;}
static void run() {
  A a; B b; C c; const B cb{}; int i=0; const int ci=0; char ch='c'; const char*cc="x";
  print("%s/",who(&a)); print("%s/",who(&b)); print("%s/",who(&c)); print("%s/",who(&cb));
  print("%s/",who(&i)); print("%s/",who(&ci)); print("%s/",who(&ch)); print("%s/",who(cc));
  print("%s/",who(red)); print("%s/",who(K::a)); print("%s/",who(1.0)); print("%s/",who(1.0f));
  print("%s/",who(1u)); print("%s/",who(1)); print("%s/",who(&fn)); print("%s/",who(nullptr)); print("%s/",who(true));
}
static int check() {
    run();
    return differs("const A*/const A*/void*/const A*/void*/const void*/const char*/const char*/Color/K/double/.../un"
    "signed/.../fp/const A*/.../");
}
'''),
    ('jumps-out-of-try-blocks', '', '''
int cnt=0;
struct G{ int id; G(int i):id(i){} ~G(){ print("~%d ",id);} };
int loop(int n){
  int sum=0;
  for(int i=0;i<n;++i){
    G g(i);
    try{
      G h(10+i);
      if(i==1) continue;
      if(i==3) break;
      if(i==2) throw i;
      sum+=i;
    }catch(int e){ G k(20+e); sum+=100*e; if(n==5) continue; if(n==6) return sum; }
    print("| ");
  }
  return sum;
}
static void run() { print("%d/",loop(3)); print("%d/",loop(5)); print("%d/",loop(6)); }
static int check() {
    run();
    return differs("~10 | ~0 ~11 ~1 ~12 ~22 | ~2 200/~10 | ~0 ~11 ~1 ~12 ~22 ~2 ~13 ~3 200/~10 | ~0 ~11 ~1 ~12 ~22 ~"
    "2 200/");
}
'''),
    ('nested-handlers', '', '''
int depth(int n){ if(n==0) throw 42; return depth(n-1)+1; }
int nested(){
  int r=0;
  try{ try{ depth(50); } catch(char){ r=1; } r=2; } catch(int e){ r+=e; try{ throw 'c'; }catch(char c){ r+=c; } r+=1000; }
  return r;
}
void lip(){ try{ throw; }catch(int e){ print("lip%d ",e);}catch(char c){ print("lic%c ",c);} }
static void run() { print("%d/",nested()); try{throw 5;}catch(...){lip();} try{throw 'q';}catch(...){lip();} auto l=[](int k){ if(k) throw k*2.5; return k; }; try{ l(0); l(2);}catch(double d){print("%d/",(long)(d*10));} int x=3; try{ int y = x>2 ? throw 8 : 9; print("%d",y);}catch(int e){print("t%d/",e);} }
static int check() {
    run();
    return differs("1141/lip5 licq 50/t8/");
}
'''),
    ('destructors-that-throw', '', '''
struct Q{ int n; Q(int k):n(k){print("+%d ",n);} ~Q()noexcept(false){ print("-%d ",n); if(n==7) throw n; } };
void f(int k){ Q a(1); { Q b(k); Q c(2); } print("end "); }
int g(int k){ Q a(1); Q b(k); return 5; }
static void run() {
  for(int k=6;k<8;++k){
    try{ f(k);}catch(int e){print("c%d ",e);} print("/");
    try{ print("r%d ",g(k));}catch(int e){print("c%d ",e);} print("/");
    try{ Q(k).n+1; print("t ");}catch(int e){print("c%d ",e);} print("/");
  }
}
static int check() {
    run();
    return differs("+1 +6 +2 -2 -6 end -1 /+1 +6 -6 -1 r5 /+6 -6 t /+1 +7 +2 -2 -7 -1 c7 /+1 +7 -7 -1 c7 /+7 -7 c7 /");
}
'''),
    ('virtual-calls-templates-and-lambdas', '', '''
struct V{ virtual int f(int k){ if(k) throw k; return 1;} virtual ~V(){print("~V ");} };
struct W:V{ int f(int k)override{ int r=V::f(k-1); if(k==1) throw 'w'; return r+1;} ~W(){print("~W ");} };
template<class T> struct Hold{ T*p; Hold(T*q):p(q){} ~Hold(){ delete p; } T*operator->(){return p;} T&operator*(){return *p;} };
template<class T,class F> T apply(F f,T v){ Hold<int> h(new int(3)); W w; return f(v)+*h+w.f(0); }
int call(int(*p)(int),int k){ return p(k); }
int thrower(int k){ if(k>1) throw 'p'; return k; }
static void run() {
  W w; V&v=w;
  for(int k=0;k<4;++k){ try{ print("%d ",v.f(k)); }catch(int e){print("i%d ",e);}catch(char c){print("%c ",c);} print("/"); }
  try{ print("%d ",apply([](int x){ return x+1; },4)); }catch(...){print("x ");} print("/");
  try{ print("%d ",apply([](int x){ if(x==5) throw x; return x+1; },5)); }catch(int e){print("i%d ",e);} print("/");
  try{ print("%d ",call(thrower,1)); print("%d ",call(&thrower,2)); }catch(char e){print("%c ",e);} print("/");
}
static int check() {
    run();
    return differs("i-1 /w /i1 /i2 /~W ~V x /~W ~V i5 /1 p /~W ~V ");
}
'''),
    ('switch-goto-and-continue', '', '''
struct D{ int n; D(int k):n(k){} ~D(){print("-%d ",n);} };
int sw(int k){
  D o(9);
  try{
    switch(k){ case 0: return 1; case 1: { D a(1); break; } case 2: { D b(2); throw 2; } default: { goto out; } }
    print("brk ");
  }catch(int e){ D h(4); if(k==2) return 20+e; }
  return 5;
out:
  print("out ");
  return 6;
}
int back(){ int n=0; again: try{ ++n; if(n<3) goto again; throw n; }catch(int e){ if(e<5){ n=7; } } return n; }
int nest(int k){ for(int i=0;;++i){ try{ try{ if(i==k) throw i; if(i==k+1) throw 'z'; }catch(int e){ print("e%d ",e); continue; } }catch(char){ D q(8); break; } } return k; }
static void run() { for(int k=0;k<4;++k){ print("%d/",sw(k)); } print("%d/",back()); print("%d/",nest(3)); }
static int check() {
    run();
    return differs("-9 1/-1 brk -9 5/-2 -4 -9 22/out -9 6/7/e3 -8 3/");
}
'''),
    ('values-kept-across-calls', '', '''
int live=0;
struct I{ int v; I():v(++live){ if(live==5) throw live; } ~I(){ print("~I%d ",v); --live; } };
struct Big{ double d[6]; int k; Big(int n):k(n){ for(int i=0;i<6;++i) d[i]=n+i; } };
struct N{ I a; I b; N(){ print("N "); } ~N(){print("~N ");} };
double sum(const Big&b){ double s=0; for(int i=0;i<6;++i) s+=b.d[i]; return s; }
long many(long a,long b,long c,long d,long e,long f,long g,long h,long i,long j){ if(j==10) throw Big(int(a+j)); return a+b+c+d+e+f+g+h+i+j; }
static void run() {
  double x=1.5,y=2.5; long p=3,q=4; int count=0;
  for(int i=0;i<3;++i){ try{ N n; N m; x+=1; ++count; if(i==0){ N o; } }catch(int e){ y+=e; p+=count; print("c%d ",e);} print("| %d %d %d %d/",(long)(x*10),(long)(y*10),p,q); }
  try{ print("%d ",many(1,2,3,4,5,6,7,8,9,9)); print("%d ",many(1,2,3,4,5,6,7,8,9,10)); }catch(const Big&b){ print("big %d %d %d %d/",b.k,(long)sum(b),(long)(x*y*100),p*q); }
  try{ throw Big(3); }catch(Big b){ b.k=4; print("%d %d/",b.k,(long)sum(b)); }
}
static int check() {
    run();
    return differs("N N ~N ~I4 ~I3 ~N ~I2 ~I1 c5 | 25 75 4 4/N ~I4 ~N ~I3 ~I2 c5 | 25 125 5 4/N ~N ~I4 ~I3 c5 | 25 1"
    "75 6 4/54 big 11 81 4375 24/4 33/");
}
'''),
    ('moved-exception-objects', '', '''
struct P{ int n; P(int k):n(k){print("+%d ",n);} P(int k,int):n(k){} P(P&&o):n(o.n){o.n=0;print("m%d ",n);} P(const P&o):n(o.n){print("c%d ",n);} ~P(){print("-%d ",n);} int with(const P&b,int k)const{ if(k) throw P(n+b.n); return n; } };
int one(int k){ P a(1); return a.with(P(2),k&2); }
int two(int k){ return P(3).with(P(4,0),k&2); }
int three(int k){ return P(5).with(P(6,0),k&8); }
int pick(int k){ int r=k&1? one(k) : two(k); r += k&4 && three(k); return r; }
static void run() { for(int k=0;k<16;++k){ try{ print("=%d ",pick(k)); }catch(P p){ print("P%d ",p.n);} }
  try{ P l(40); throw l; }catch(P&p){ print("L%d ",p.n);}
  try{ P l(41); throw static_cast<P&&>(l); }catch(const P&p){ print("L%d ",p.n);}
  try{ const P*q=new P(42); try{ throw q; }catch(P*){ print("no "); } }catch(const P*p){ print("%d ",p->n); delete p;} }
static int check() {
    run();
    return differs("+3 -4 -3 =3 +1 +2 -2 -1 =1 +3 +7 -4 -3 c7 P7 -7 -7 +1 +2 +3 -2 -1 c3 P3 -3 -3 +3 -4 -3 +5 -6 -5 "
    "=4 +1 +2 -2 -1 +5 -6 -5 =2 +3 +7 -4 -3 c7 P7 -7 -7 +1 +2 +3 -2 -1 c3 P3 -3 -3 +3 -4 -3 =3 +1 +2 "
    "-2 -1 =1 +3 +7 -4 -3 c7 P7 -7 -7 +1 +2 +3 -2 -1 c3 P3 -3 -3 +3 -4 -3 +5 +11 -6 -5 c11 P11 -11 -1"
    "1 +1 +2 -2 -1 +5 +11 -6 -5 c11 P11 -11 -11 +3 +7 -4 -3 c7 P7 -7 -7 +1 +2 +3 -2 -1 c3 P3 -3 -3 +4"
    "0 m40 -0 L40 -40 +41 m41 -0 L41 -41 +42 42 -42 ");
}
'''),
    ('replaced-allocation-functions', '#include <new>\n', '''
int allocs=0;
void*operator new(unsigned long n){ ++allocs; static char pool[1000]; static unsigned long at=0; if(n>400) throw std::bad_alloc(); void*p=pool+at; at+=(n+15)&~15ul; print("n%d ",n); return p; }
void operator delete(void*)noexcept{ --allocs; print("d "); }
void operator delete(void*,unsigned long)noexcept{ --allocs; print("D "); }
struct T{ int v; T(int k):v(k){ if(k<0) throw k; } ~T(){print("~%d ",v);} };
struct U{ T a; T*b; U(int k):a(k),b(new T(k-5)){} ~U(){ delete b; } };
struct X{ char c[500]; };
static void run() {
  for(int k=-1;k<7;k+=3){ try{ U*u=new U(k); print("ok "); delete u; }catch(int e){print("i%d ",e);} print("%d/",allocs); }
  try{ X*x=new X; print("no ");}catch(std::bad_alloc&){print("bad ");} print("%d/",allocs);
}
static int check() {
    run();
    return differs("n16 D i-1 0/n16 n4 D ~2 D i-3 0/n16 n4 ok ~0 D ~5 D 0/bad 1/");
}
'''),
    ('noexcept-functions', '', '''
int f(int k) noexcept { try{ if(k==1) throw 1; if(k==2) throw 'a'; return 0; }catch(int e){ return e; }catch(...){ return 9; } }
struct S{ int n; S(int k)noexcept(false):n(k){ if(k==3) throw k; } S()noexcept:n(0){} int get()const noexcept{return n;} };
int g(int k){ S s; try{ S t(k); s=t; }catch(int){ return -1; } return s.get(); }
struct L{int d; ~L(){ if(d%4==0) print("%d ",d);} };
void rec(int n){ L l{n}; if(n==0) throw n; rec(n-1); }
static void run() { print("%d %d %d/",f(0),f(1),f(2)); print("%d %d/",g(2),g(3)); try{ rec(20);}catch(int e){print("e%d/",e);} 
 int a[3]={1,2,3}; int t=0; for(int x:a){ try{ if(x==2) throw x; t+=x; }catch(int e){ t+=10*e; } } print("%d/",t); }
static int check() {
    run();
    return differs("0 1 9/2 -1/0 4 8 12 16 20 e0/24/");
}
'''),
    ('new-expressions', '#include <new>\n', '''
int f(int k){ if(k) throw k; return k; }
struct T{ int v; T(int k):v(k){ if(k<0) throw k; } ~T(){print("~%d ",v);} };
static void run() { try{ T*t=new(std::nothrow) T(-4); delete t; }catch(int e){print("i%d ",e);} T*t=new(std::nothrow) T(4); delete t; print("/");
 try{ int*p=new int(f(3)); print("%d",*p);}catch(int e){print("i%d ",e);} print("/"); }
static int check() {
    run();
    return differs("i-4 ~4 /i3 /");
}
'''),
    ('switch-with-try-blocks', '', '''
struct D{ int n; D(int k):n(k){} ~D(){print("-%d ",n);} };
int sw(int k){ int r=0; for(int i=0;i<3;++i) switch(k+i){ case 0: { D a(1); if(i==0) continue; r+=1; break; } case 1: try{ D b(2); if(r==0) break; throw 3; }catch(int e){ r+=e; continue; } default: { D c(5); r+=100; } } return r; }
static void run() { for(int k=-3;k<3;++k) print("%d/",sw(k)); }
static int check() {
    run();
    return differs("-5 -5 -5 300/-5 -5 -1 201/-5 -1 -2 104/-1 -2 -5 100/-2 -5 -5 200/-5 -5 -5 300/");
}
'''),
    ('constructor-body-of-a-class-template-member', '', '''
int step=0;
void grow(int n){ ++step; if(n>20) throw n; }
template<class T,int N> struct Buffer{ T pool[N]; T*mem; int allocated,size; Buffer():mem(pool),allocated(N),size(0){} ~Buffer(){ print("~%d ",size); }
  void ensure(int cap){ if(cap>allocated) grow(cap); } void push(T v){ ensure(size+1); mem[size]=v; ++size; } };
int*other;
void effect(int*p){ *p+=1; }
int index_of(){ return 2; }
struct O{ Buffer<int,20> buffer; O(int k):buffer(){ switch(k){ case 0: buffer.size=k; break; case 1: buffer.size=20; break; case 2: effect(&buffer.size); break; case 3: other=&buffer.size; *other=20; break; case 4: buffer.pool[index_of()]=42; break; case 5: buffer.pool[++buffer.size]=42; break; default: buffer.size=19; } buffer.push(42); } ~O(){ print("~O "); } };
static void run() { for(int k=0;k<7;++k){ try{ O o(k); print("%d ",o.buffer.size); }catch(int e){ print("c%d ",e);} } print("%d",step); }
static int check() {
    run();
    return differs("1 ~O ~1 ~20 c21 2 ~O ~2 ~20 c21 1 ~O ~1 2 ~O ~2 20 ~O ~20 2");
}
'''),
    ('constructors-of-bases-and-members', '', '''
int count=0;
int next(){ if(++count%4==0) throw count; return count; }
struct M{ int n; M(int k=next()):n(k){ print("+%d ",n);} ~M(){ print("-%d ",n);} };
struct T{ int v; T(int k=next()):v(k){} };
struct B{ M m; B(int k):m(k){ next(); } ~B(){ print("~B "); } };
struct D:B{ M a; T t; int s; M b; D():B(next()),s(next()),b(){ print("D "); } D(int k):B(k){ next(); } ~D(){ print("~D "); } };
static void run() { for(int i=0;i<9;++i){ try{ if(i%3==2){ D d(i); }else{ D d; } }catch(int e){ print("c%d ",e);} } }
static int check() {
    run();
    return differs("+1 +3 -3 ~B -1 c4 +5 +7 -7 ~B -5 c8 +2 +10 -10 ~B -2 c12 +13 +15 -15 ~B -13 c16 +17 +19 -19 ~B -"
    "17 c20 +5 +22 -22 ~B -5 c24 +25 +27 -27 ~B -25 c28 +29 +31 -31 ~B -29 c32 +8 +34 -34 ~B -8 c36 ");
}
'''),
    ('placement-new-and-explicit-destructor-calls', '#include <new>\n', '''
int count=0;
struct M{ int n; M(int k):n(k){ if(k==3) throw k; } ~M(){ print("-%d ",n);} };
struct S{ M a; M b; S(int x,int y):a(x),b(y){} ~S()noexcept(false){ print("~S "); if(a.n==5) throw 'd'; } };
static void run() { alignas(S) char raw[sizeof(S)];
  for(int k=1;k<6;++k){ try{ S*p=new(raw) S(k,k-1); try{ p->~S(); }catch(char c){ print("%d ",c);} }catch(int e){ print("c%d ",e);} } }
static int check() {
    run();
    return differs("~S -0 -1 ~S -1 -2 c3 -4 c3 ~S -4 -5 100 ");
}
'''),
    ('class-and-function-templates', '', '''
struct Lock{ int*n; Lock(int*k):n(k){ ++*n; } ~Lock(){ --*n; } };
template<class T> struct Box{ T v; Box(T x):v(x){ if(x<0) throw x; } ~Box(){ print("~%d ",(int)v);} T get()const{ return v; } };
template<class T> T twice(T x){ Box<T> b(x); Box<T> c(x-5); return b.get()+c.get(); }
template<class F> int guard(F f){ int held=0,r=0; for(int i=0;i<3;++i){ try{ Lock l(&held); r+=f(i); }catch(int e){ r+=e*100+held; }catch(...){ r+=5000+held; } } return r; }
static void run() { for(int i=4;i<7;++i){ try{ print("%d ",twice(i)); }catch(int e){ print("c%d ",e);} try{ print("%d ",(int)twice(i+0L)); }catch(long e){ print("l%d ",(int)e);} }
  print("%d ",guard([](int i){ if(i==1) throw 7; return i; })); int k=2; print("%d ",guard([&](int i){ if(i==k) throw 'x'; k=1; return i; })); }
static int check() {
    run();
    return differs("~4 c-1 ~4 l-1 ~0 ~5 5 ~0 ~5 5 ~1 ~6 7 ~1 ~6 7 702 5002 ");
}
'''),
    ('handler-parameter-hides-a-local', '', '''
static int check(){ int x=1; try{ throw x; }catch(int x){ return x-1; } catch(char){} return 3; }
'''),
    ('aggregate-exception-object', '', '''
struct S{ int a; int b; };
void f(){ throw S{1,2}; }
static int check(){ try{ f(); }catch(const S&s){ return s.b-2; } return 1; }
'''),
    ('array-decays', '', '''
static int check(){ int a[2]={1,2}; try{ throw a; }catch(int*p){ return p[1]-2; } return 1; }
'''),
    ('function-decays', '', '''
int g(int){ return 3; }
static int check(){ try{ throw g; }catch(int(*p)(int)){ return p(1)-3; } return 1; }
'''),
    ('handler-of-a-base-class', '', '''
struct A{int a;A(int k):a(k){}};
struct B:A{int b;B(int k):A(k),b(k+1){}};
struct C{int c;};
static int check(){ int r=0; try{ throw B(3); }catch(A a){ r=a.a; } try{ B b(4); B*p=&b; throw p; }catch(A*p){ r+=p->a; } return r-7; }
'''),
    ('comma-operand', '', '''
int f(int k){ return k? throw 1, 2 : 0; }
static int check(){ return f(0); }
'''),
    ('conditional-lvalue', '', '''
static int check(){ int r=0; try{ int x=5; int&y= x>3 ? x : throw 1; y=0; r=x; }catch(...){ r=1; } return r; }
'''),
    ('conditional-class-result', '', '''
struct S{int n;};
S f(bool b){ S s; s.n=0; return b? s : throw 2; }
static int check(){ int r=0; try{ f(false); r=1; }catch(int e){ r=e-2; } return r+f(true).n; }
'''),
]
INVALID = [
    ('struct A{virtual void f()=0;}; void g(){try{} catch(A a){}}', 'cpp.abstract-class'),
    ('int f(int k){ if(k) goto in; try{ in: return 1; }catch(...){ return 2; } }\nint main(){return f(0);}', 'cpp.jump-into-try'),
    ('int f(int k){ try{ if(k) throw 1; return 1; }catch(int){ in: return 2; } goto in; }\nint main(){return f(0);}', 'cpp.jump-into-try'),
    ('void f(){ try{ }catch(...){}catch(int){} }\nint main(){f();}', 'cpp.handler-after-ellipsis'),
    ('struct A; void f(){ try{ }catch(A&){} }\nint main(){f();}', 'cpp.incomplete-class'),
    ('struct A{virtual void g()=0;}; void f(){ try{ }catch(A){} }\nint main(){f();}', 'cpp.abstract-class'),
    ('void f(){ try{ }catch(int&&){} }\nint main(){f();}', 'cpp.invalid-exception-type'),
    ('struct A{A(const A&)=delete;A(){}}; void f(){ A a; throw a; }\nint main(){f();}', 'cpp.use-of-deleted-function'),
    ('void operator delete(void*p)noexcept(false){}\nint main(){return 0;}', 'cpp.conflicting-exception-specification'),
    ('struct A{private:~A(){}public:A(){}}; void f(){ throw A(); }\nint main(){f();}', 'cpp.member-access'),
    ('int main(){ try{ int x=1; }catch(int e){ int e=1; } return 0; }', 'cpp.redeclaration'),
    ('void f(){ try{ } }\nint main(){ return 0; }', 'cpp.try-without-handler'),
]
GAPS = [
    ('struct S{ int n; S()try:n(1){}catch(...){} };\nint main(){ return 0; }', 'cpp.unsupported.exceptions'),
    ('void f()throw(); void f()throw(){ } int main(){ f(); return 0; }', 'cpp.unsupported.exceptions'),
    ('struct alignas(32) A{ int n; }; void f(){ A a; a.n=1; throw a; }\nint main(){ return 0; }', 'cpp.unsupported.exceptions'),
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


@pytest.mark.parametrize('source', (
    'void f()noexcept{throw 1;}int cpp_test_entry(){try{f();}catch(...){}return 42;}',
    'struct S{~S(){throw 1;}};int cpp_test_entry(){try{S s;}catch(...){}return 42;}',
    'struct S{~S()noexcept(false){throw 1;}};int cpp_test_entry(){try{S s;throw 2;}catch(...){}return 42;}',
    'int cpp_test_entry(){throw 1;}',
    'int cpp_test_entry(){throw;}',
    'struct S{int n;S(int k):n(k){}S(const S&o):n(o.n){throw 1;}};'
    'int cpp_test_entry(){try{throw S(2);}catch(S){}catch(int){}return 42;}',
), ids=('noexcept-function', 'implicitly-noexcept-destructor', 'destructor-during-unwinding', 'no-handler',
        'rethrow-without-exception', 'copy-into-the-handler'))
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_exceptions_that_cannot_be_handled_terminate(source, tmp_path, monkeypatch):
    # [except.terminate]/1.
    status = []
    original = subprocess.run

    def run(*arguments, **options):
        result = original(*arguments, **options)
        status.append(result.returncode)
        return result

    monkeypatch.setattr(subprocess, 'run', run)
    with pytest.raises(AssertionError):
        run_owned_cpp(units(source), tmp_path, monkeypatch)
    assert status == [-signal.SIGABRT]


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


@pytest.mark.parametrize('source', ('void f(){throw 1;}', 'void f(){try{}catch(...){}}'))
def test_windows_and_wasm64_have_an_unwinder(source):
    for target in ('x86_64-pc-windows-msvc', 'wasm64-unknown-unknown'):
        assert CppParser(target_triple=target).parse(source, 'unit.cpp').ext
