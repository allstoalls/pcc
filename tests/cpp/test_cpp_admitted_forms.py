"""Valid forms that other test files recorded as unimplemented until pcc learned them.

N4659 [dcl.dcl], [class], [over], [temp]. The reference compiler accepts each of them.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'template<class T>T f(T x){return x;}int*f(int*x){return x;}int main(){int a=0;return *f(&a);}',
    'struct S { union { int a = 5; long b; } u; };',
    'int f(){alignas(16) static int a=0;return a;}',
    'int main(){int f(int),g;return 0;}',
    'int f(){void*p=::operator new(4);::operator delete(p);return 0;}',
    'struct S{static constexpr double k=3;};const double*p(){return &S::k;}',
    'template<class... T> struct L {}; template<class T, class U> struct S; template<class... A, class... '
    'B> struct S<L<A...>, L<B...>>; int main() { return 0; }',
    'template<class... T> struct S { int m(); }; template<class... T> int S<T...>::m() { return '
    'sizeof...(T); } int main() { return S<int, char>().m(); }',
    'struct S{int n;};int f(int,...);int g(){S s{42};return ::f(0,s);}',
    'struct S{int n;};struct H{static int f(int,...);};int g(){S s{42};return H::f(0,s);}',
    'struct S{int n;};int v(int,...);int f(){S s{1};return v(1,s);}',
    'void f(){int(*p)()noexcept=[]()noexcept{return 1;};}',
    'struct S{int a;int b;};void f(bool c){c?&S::a:&S::b;}',
    'struct S{int x;};void f(){&S::x;}',
    'namespace n{struct S{int x;};}using Alias=n::S;void f(){&Alias::x;}',
    'struct S{int x;void f(){&S::x;}};',
    'struct S{int x[2];};void f(){&S::x;}',
    'struct S{static constexpr float x=1.5f;};const float*p=&S::x;',
    'struct S{static constexpr float x=1.5f;};float f(const float&r){return r;}float g(){return f(S::x);}',
    'struct A{int v;template<class T>A(T x);};template<class T>A::A(T x):v(x){}int main(){A a(3);return a.v-3;}',
    'struct S{static void*operator new(unsigned long)=delete;};int main(){return 0;}',
    'struct A { virtual ~A(); void operator delete(void *); }; void f(A *p) { delete p; }',
    'template<class T> struct id { using type = T; }; template<class T, typename id<T>::type V> using A = '
    'T; A<int, 3> a;',
    'struct S{int a;};S f();S s=f();',
    'struct S{int a;};S f();S s{f()};',
    'struct S{int a;};S s={1};S t=s;',
    'alignas(8) int x;',
    'struct S{int x;};extern S origin;extern S target=origin;',
    'struct S{};namespace{extern S value;}',
    'int x;template<int*p>struct S{};S<&x>s;',
    'int (*f(int))(int);',
    'template<int *p> int h(){return *p;} int x; int main(){return h<&x>();}',
    'template<int &p> int h(){return p;} int x; int main(){return h<x>();}',
    'template<int (&p)(int)> int h(){return p(1);} int x(int a){return a-1;} int main(){return h<x>();}',
    'template<int (*)(int)> int h(){return 0;} int x(int a){return a-1;} int main(){return h<x>();}',
    '#include <functional>\nstruct S { int f(); }; int g(S &s) { return std::invoke(&S::f, std::ref(s)); }',
    '#include <functional>\nstruct S { int n; }; int g(S &s) { return std::invoke(&S::n, s); }',
    'struct S; using F = S (*)(S);',
    'template<int *P> int f(){return 1;} int x; int g(){return f<&x>();}',
    'template<int &P> int f(){return 1;}',
    'auto f=[n=5]()mutable{return ++n;};int main(){return f()-6;}',
    'int f(int a=[]{return 3;}()){return a;}int main(){return f()-3;}',
    'struct P { int f() { return 0; } }; struct Q : P {}; int main() { Q q; int (Q::*m)() = &P::f; return '
    '(q.*m)(); }',
    'struct P { int f() { return 0; } }; int main() { int (P::*m)() = &P::f; return (P().*m)(); }',
    'struct A{int v;};struct B:A{using A::operator=;};',
    'struct A{};struct B:A{};struct C:A{};struct D:B,C{int x;};',
    'struct S{S();}s;',
    'int g; constexpr int &r = g;',
    'template<typename T> static T f(T a[sizeof(T)]){ return a[3]; } int g(){ int a[4]={1,2,3,4}; return '
    'f(a); }',
    'struct S{int a;};int S::*p=0L;',
    'template<class...T>struct S{struct B;};template<class...T>struct S<T...>::B{int t;};',
    'template<class T>struct S{struct B;};template<class T>struct S<T>::B{T f();};template<class T>T '
    'S<T>::B::f(){return 1;}',
    'int f(); template<class T> struct C { static int p; }; template<class T> int C<T>::p = f(); int g() { '
    'return C<int>::p; }',
    'template<class T> struct C { template<class U> int f(U); }; template<class A> template<class U> int '
    'C<A>::f(U) { return 1; } C<int> c;',
    'template<class T> struct C { template<class... U> int f(U...); }; template<class T> template<class... '
    'U> int C<T>::f(U...) { return 1; } C<int> c;',
    'template<class... T> struct C { int f(); }; template<class... T> int C<T...>::f() { return 1; } C<int> c;',
    'template<class T> struct C { constexpr int f() const; }; template<class T> constexpr int C<T>::f() '
    'const { return 1; } C<int> c;',
    'struct I; struct B { virtual I to() const; };',
    'template <class T> int f(T *x) { return 1; } template <class T> int f(T x) { return 2; } int g(int '
    '*p) { return f(p); }',
    'using F=int()&;',
    'double f(int a) { return (const double &)a; }',
    'struct S{int&&r;S(int&&x):r(static_cast<int&&>(x)){}};int main(){int a=1;S '
    's(static_cast<int&&>(a));s.r=3;return a-3;}',
    'struct C{int a;};template<class T>int f(T a[]){return a[0].a;}int g(C*c){return f(c);}',
    'int main(){int x=3,y=4;return (x,static_cast<int&&>(y))-4;}',
    'struct S{int a[2];};int f(S&&s){return static_cast<S&&>(s).a[1];}int main(){return f(S{0,0});}',
    'int main(){const long&r=static_cast<const long&>(1);return r-1;}',
    'int main(){int x=3,y=4;return (x,static_cast<int&&>(y));}',
    'struct S{struct{int f(){return 1;}} a;};',
    'struct S{struct{int a=1;} a;};',
    'template<class T=int> int f(T *p); int run(){return 3;}',
    'struct T{T();};struct S{static thread_local T t;};thread_local T S::t;',
    '#include <tuple>\nvoid f() { std::tuple t(1, 2L); }',
    '#include <tuple>\nint f(int i) { return std::get<1>(std::forward_as_tuple(i, 5)); }',
    'struct S { int &&r; };',
    'struct T{int x;T():x(2){}};union U{T t;int a;};int f(){U u{};return u.t.x;}',
    'struct S{union{int a=5;long b;}u;};',
    'int operator""_x(char c); int (*p)(char) = operator""_x;',
    'struct A{int n;};struct S{int f(int,...);};int g(S*p){A a{42};return p->f(0,a);}',
    'struct S{int f(...);};',
    'struct S { int n; }; int f(volatile S *s) { return s->n; }',
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


def test_valid_forms_are_accepted():
    refused = []
    for source in VALID:
        try:
            parse(source)
        except CppDiagnostic as error:
            refused.append((str(error), source))
    assert not refused


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_accepts_the_same_forms(tmp_path):
    forms = [(str(index) + '.cpp', source) for index, source in enumerate(VALID)]
    rejected, message = reference_rejects(forms, tmp_path)
    assert not rejected, message
