"""Deleted functions and the rvalue reference parameters that they can have.

N4659 [dcl.fct.def.delete], [over.ics.ref]/3, [over.ics.rank]/3.2.3,
[class.copy.ctor], [class.dtor]. NumPy's raii_utils.hpp deletes the copy and
move operations of its guard classes. A deleted function takes part in overload
resolution, and only a use of it is ill-formed. GAPS are valid C++17 that stays
diagnosed; INVALID must be rejected by both compilers.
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
    ('deleted-members-of-a-guard', 496394, r'''
int log_ = 0;
class Guard {
  int step;
public:
  explicit Guard(int s) : step(s) { log_ = log_ * 10 + s; }
  ~Guard() { log_ = log_ * 10 + step + 4; }
  Guard(const Guard &) = delete;
  Guard(Guard &&) = delete;
  Guard &operator=(const Guard &) = delete;
  Guard &operator=(Guard &&) = delete;
  int get() const { return step; }
};
int early(int k) { Guard a(1); if (k == 0) return a.get(); Guard b(2); for (int i = 0; i < 2; ++i) { Guard c(3); if (i == k) break; } return b.get(); }
int pick(int) { return 1; }
int pick(double) = delete;
int pick(long) { return 2; }
struct Only { int v; Only(int x) : v(x) {} Only(const Only &) = delete; bool operator==(const Only &o) const { return v == o.v; } };
int use(const Only &a, Only &b) { b.v += a.v; return a == b; }
struct Fixed { static int f(char) = delete; static int f(int x) { return x; } int g() const { return 5; } int g() = delete; };
int cpp_test_entry() {
  int r = early(0); int first = log_; log_ = 0;
  r = r * 10 + early(1); int second = log_; log_ = 0;
  r = r * 10 + early(5); int third = log_;
  Only a(3), b(0); int s = use(a, b);
  Only *p = &b; p->v += 2; int q = p->v;
  const Fixed f = {};
  int h = pick(1) + pick(1L) * 3 + Fixed::f(4) + f.g();
  return (first * 7 + second * 3 + third + r * 11 + s * 13 + q + h) % 1000003;
}
'''),
)
ADMITTED = (
    'int g_;struct R{R(){g_++;}~R(){g_--;}R(const R&)=delete;R(R&&)=delete;R&operator=(const R&)=delete;R&operator=(R&&)=delete;};int main(){{R r;if(g_!=1)return 1;}return g_;}',
    'int g_;class R{int v;public:R(int x):v(x){g_+=v;}~R(){g_-=v;}R(const R&)=delete;R(R&&o)=delete;R&operator=(const R&)=delete;R&operator=(R&&)=delete;int get(){return v;}};int f(int k){R r(3);if(k)return r.get()-3;return g_-3;}int main(){return f(0)+f(1)+g_;}',
    'struct R{int x;R()=delete;};int main(){R*p=nullptr;return p!=nullptr;}',
    'struct R{int x;R()=delete;R(int k):x(k){}};int main(){R a(0);return a.x;}',
    'struct R{int x;R(int k):x(k){}R(double)=delete;};int main(){R a(0);return a.x;}',
    'struct R{int x;R(int k):x(k){}~R()=delete;};int main(){R*p=nullptr;return p!=nullptr;}',
    'int f(int){return 0;}int f(double)=delete;int main(){return f(1);}',
    'struct S{int f(int){return 0;}int f(double)=delete;};int main(){S s;return s.f(1);}',
    'struct R{R(){}R(const R&)=delete;};void f(R&r){}int main(){R a;f(a);return 0;}',
    'struct R{int x;R(){x=0;}R(const R&)=delete;};struct Q{R r;};int main(){Q q;return q.r.x;}',
    'int g_;struct R{R(){g_++;}~R(){g_--;}R(const R&)=delete;};int main(){R*p=new R();int k=g_;delete p;return k-1+g_;}',
    'int g_;struct R{R(){g_++;}~R(){g_--;}R(const R&)=delete;};int main(){for(int i=0;i<3;i++){R r;if(i==1)continue;if(g_!=1)return 1;}return g_;}',
    'int g_;template<class T>struct R{T*p;R(T*q):p(q){g_++;}~R(){g_--;}R(const R&)=delete;};int main(){{int x=0;R<int>r(&x);if(g_!=1||*r.p)return 1;}return g_;}',
    'struct R{int x;R()=delete;};int main(){R a{};return a.x;}',
    'struct R{int x;R()=delete;};int main(){R a{3};return a.x-3;}',
    'struct R{R&operator=(const R&)=delete;int x;};int main(){R a;a.x=1;R b=a;return b.x-1;}',
    'void f(int)=delete;void f(int);int main(){return 0;}',
    'void f(int)=delete;void f(long){}int main(){void(*p)(long)=f;p(1);return 0;}',
    'int f(int)=delete;int f(long){return 0;}int main(){return f(1L);}',
    'namespace n{int f(int)=delete;int f(double){return 0;}}int main(){return n::f(1.0);}',
    'extern "C" int f(int)=delete;int main(){return 0;}',
    'static int f(int)=delete;int main(){return 0;}',
    'inline int f(int)=delete;int main(){return 0;}',
    'constexpr int f(int)=delete;int main(){return 0;}',
    'struct S{static int f(int)=delete;static int f(double){return 0;}};int main(){return S::f(1.0);}',
    'struct S{int f()const=delete;int f(){return 0;}};int main(){S s;return s.f();}',
    'struct S{bool operator==(const S&)const=delete;};int main(){S a;return 0;}',
    'struct S{int x;};bool operator==(const S&,const S&)=delete;int main(){S a;return 0;}',
    'struct S{int x;S&operator=(const S&)noexcept=delete;S&operator=(S&&)noexcept=delete;};int main(){S a;a.x=0;return a.x;}',
    'struct S{S(const S&)noexcept=delete;S(){}};int main(){S a;return 0;}',
    'struct R{~R()=delete;int x;};struct Q{R r;};int main(){Q*p=nullptr;return p!=nullptr;}',
    'struct R{int x;R(int k):x(k){}R(const R&)=delete;};struct Q:R{Q():R(0){}};int main(){Q q;return q.x;}',
    'struct R{int x;R()=default;R&operator=(const R&)=delete;};struct Q{R r;};int main(){Q q;q.r.x=0;Q p=q;return p.r.x;}',
    'template<class T>struct R{int x;R()=delete;};int main(){R<int>*p=0;return p!=0;}',
    'template<class T>struct R{int x;R(int k):x(k){}R(const R&)=delete;R&operator=(const R&)=delete;};int main(){R<int>p(0);return p.x;}',
    'struct R{int x;R(){}R(R&&)=delete;R(const R&o):x(o.x){}};int main(){R a;a.x=2;R b(a);return b.x-2;}',
    'int f(int&&)=delete;int f(const int&){return 0;}int main(){int x=1;return f(x);}',
    'int f(int&&)=delete;int f(int&){return 0;}int main(){int x=1;return f(x);}',
    'int f(int&&)=delete;int f(long){return 0;}int main(){int x=0;return f(x);}',
    'int f(int&&)=delete;int f(long){return 0;}int main(){return f(1L);}',
    'int f(long&&)=delete;int f(const int&){return 0;}int main(){int s=1;return f(s);}',
    'struct S{int x;int f(S&&)=delete;int f(const S&){return 0;}};int main(){S a;return a.f(a);}',
    'struct S{int x;};int f(S&&)=delete;int f(const S&){return 0;}int main(){S a;return f(a);}',
    'int f(int*&&)=delete;int main(){return 0;}',
    'int f(int&)=delete;int f(int&&)=delete;int main(){return 0;}',
    'struct B{B()=delete;virtual int value(){return 1;}};struct D:B{};int main(){return 0;}',
)
INVALID = (
    ('struct R{R(){}R(const R&)=delete;};int main(){R a;R b(a);return 0;}', 'cpp.use-of-deleted-function'),
    ('struct R{R(){}R(const R&)=delete;};int main(){R a;R b=a;return 0;}', 'cpp.unsupported.class-initialization'),
    ('struct R{R(){}R&operator=(const R&)=delete;};int main(){R a,b;a=b;return 0;}', 'cpp.unsupported.class-assignment'),
    ('struct R{int x;R(const R&)=delete;};int main(){R a;return 0;}', 'cpp.no-viable-overload'),
    ('struct R{int x;R()=delete;};int main(){R a;return 0;}', 'cpp.use-of-deleted-function'),
    ('struct R{int x;R(int k):x(k){}R(double)=delete;};int main(){R a(0.5);return a.x;}', 'cpp.use-of-deleted-function'),
    ('struct R{int x;R(int k):x(k){}~R()=delete;};int main(){R a(0);return 0;}', 'cpp.invalid-destructor'),
    ('int f(int){return 0;}int f(double)=delete;int main(){return f(1.5);}', 'cpp.use-of-deleted-function'),
    ('struct S{int f(int){return 0;}int f(double)=delete;};int main(){S s;return s.f(1.5);}', 'cpp.use-of-deleted-function'),
    ('struct R{R(){}R(const R&)=delete;};void f(R r){}int main(){R a;f(a);return 0;}', 'cpp.unsupported.class-value-abi'),
    ('struct R{int x;R(){x=0;}R(const R&)=delete;};struct Q{R r;};int main(){Q q;Q p=q;return p.r.x;}', 'cpp.unsupported.class-initialization'),
    ('struct R{int x;R()=delete;};int main(){R a=R();return a.x;}', 'cpp.use-of-deleted-function'),
    ('struct R{int x;R()=delete;};struct Q{R r;};int main(){Q q;return 0;}', 'cpp.deleted-default-constructor'),
    ('struct R{int x;R()=delete;};struct Q{R r;Q(){}};int main(){Q q;return 0;}', 'cpp.use-of-deleted-function'),
    ('struct R{int x;R()=delete;};int main(){R*p=new R();return 0;}', 'cpp.use-of-deleted-function'),
    ('struct R{int x;R()=delete;};int main(){static R r;return 0;}', 'cpp.unsupported.static-initialization-analysis'),
    ('struct R{int x;R()=delete;};R r;int main(){return 0;}', 'cpp.unsupported.static-class-lifetime'),
    ('struct R{int x;R(int a=0)=delete;};struct Q{R r;};int main(){Q q;return 0;}', 'cpp.deleted-default-constructor'),
    ('struct R{R&operator=(R&&)=delete;int x;};int main(){R a;a.x=1;R b=a;return b.x-1;}', 'cpp.unsupported.class-initialization'),
    ('struct R{R(){}R(R&&)=delete;int x;};int main(){R a;a.x=1;R b=a;return b.x-1;}', 'cpp.unsupported.class-initialization'),
    ('struct R{R(){}R(R&&)=delete;int x;};int main(){R a,b;a.x=1;b=a;return b.x-1;}', 'cpp.unsupported.class-assignment'),
    ('struct R{R(){}R(const R&);int x;};R::R(const R&)=delete;int main(){return 0;}', 'cpp.deleted-definition-not-first'),
    ('void f(int);void f(int)=delete;int main(){return 0;}', 'cpp.deleted-definition-not-first'),
    ('void f(int)=delete;void f(int);int main(){f(1);return 0;}', 'cpp.use-of-deleted-function'),
    ('void f(int)=delete;void f(int){}int main(){return 0;}', 'cpp.redefinition'),
    ('void f(int)=delete;int main(){void(*p)(int)=f;return 0;}', 'cpp.use-of-deleted-function'),
    ('void f(int)=delete;int main(){void(*p)(int)=&f;return 0;}', 'cpp.use-of-deleted-function'),
    ('void f(int)=delete;int main(){return sizeof(f(1),1);}', 'cpp.use-of-deleted-function'),
    ('int f(int)=delete;int main(){return sizeof(f(1))-4;}', 'cpp.use-of-deleted-function'),
    ('int f(int,int=0)=delete;int f(long){return 0;}int main(){return f(1);}', 'cpp.use-of-deleted-function'),
    ('int main()=delete;', 'cpp.invalid-main-linkage'),
    ('namespace n{int f(int)=delete;int f(double){return 0;}}int main(){return n::f(1);}', 'cpp.use-of-deleted-function'),
    ('struct S{static int f(int)=delete;static int f(double){return 0;}};int main(){return S::f(1);}', 'cpp.use-of-deleted-function'),
    ('struct S{int f()const=delete;int f(){return 0;}};int main(){const S s{};return s.f();}', 'cpp.use-of-deleted-function'),
    ('struct S{int f()&=delete;};int main(){return 0;}', 'cpp.unsupported.syntax'),
    ('struct S{bool operator==(const S&)const=delete;};int main(){S a;return a==a;}', 'cpp.use-of-deleted-function'),
    ('struct S{int x;};bool operator==(const S&,const S&)=delete;int main(){S a;return a==a;}', 'cpp.use-of-deleted-function'),
    ('struct S{S&operator=(int)=delete;int x;};int main(){S a;a=1;return 0;}', 'cpp.unsupported.class-assignment'),
    ('struct R{~R()=delete;int x;};int main(){R*p=0;delete p;return 0;}', 'cpp.invalid-destructor'),
    ('struct R{~R()=delete;int x;};struct Q{R r;};int main(){Q q;return 0;}', 'cpp.invalid-destructor'),
    ('struct R{~R()=delete;int x;};struct Q{R r;~Q(){}};int main(){return 0;}', 'cpp.invalid-destructor'),
    ('struct R{~R()=delete;int x;};int main(){static R r;return 0;}', 'cpp.unsupported.static-initialization-analysis'),
    ('struct R{~R()=delete;int x;};R r;int main(){return 0;}', 'cpp.unsupported.static-class-lifetime'),
    ('struct R{~R();int x;};R::~R()=delete;int main(){return 0;}', 'cpp.deleted-definition-not-first'),
    ('struct R{~R()=delete;~R();};int main(){return 0;}', 'cpp.redeclaration'),
    ('struct R{R(){}R(const R&)=delete;R(const R&);};int main(){return 0;}', 'cpp.redeclaration'),
    ('struct R{int x;R(int k):x(k){}R(const R&)=delete;};struct Q:R{Q():R(0){}};int main(){Q q;Q p=q;return p.x;}', 'cpp.unsupported.class-initialization'),
    ('struct R{int x;R()=default;R&operator=(const R&)=delete;};struct Q{R r;};int main(){Q q,p;q.r.x=0;p=q;return p.r.x;}', 'cpp.unsupported.class-assignment'),
    ('template<class T>struct R{int x;R(int k):x(k){}R(const R&)=delete;R&operator=(const R&)=delete;};int main(){R<int>p(0);R<int>q(p);return p.x;}', 'cpp.use-of-deleted-function'),
    ('template<class T>struct R{int x;R(int k):x(k){}R(const R&)=delete;R&operator=(const R&)=delete;};int main(){R<int>p(0),q(1);p=q;return p.x;}', 'cpp.unsupported.class-assignment'),
    ('int f(int&&)=delete;int f(const int&){return 0;}int main(){return f(1);}', 'cpp.use-of-deleted-function'),
    ('int f(int&&)=delete;int f(int&){return 0;}int main(){return f(1);}', 'cpp.use-of-deleted-function'),
    ('int f(int&&)=delete;int f(const long&){return 0;}int main(){short s=1;return f(s);}', 'cpp.use-of-deleted-function'),
    ('int f(long&&)=delete;int f(const char*){return 0;}int main(){int s=1;return f(s);}', 'cpp.use-of-deleted-function'),
    ('struct S{int x;int f(S&&)=delete;int f(const S&){return 0;}};int main(){S a;return a.f(S());}', 'cpp.use-of-deleted-function'),
    ('struct S{int x;};int f(S&&)=delete;int f(const S&){return 0;}int main(){return f(S());}', 'cpp.use-of-deleted-function'),
    ('struct R{int x;R&operator=(R&&)=delete;};int main(){R a;R b;b=a;return 0;}', 'cpp.unsupported.class-assignment'),
    ('struct R{int x;R&operator=(R&&)=delete;R&operator=(const R&o){x=o.x;return *this;}};int main(){R b;b=R();return b.x;}', 'cpp.unsupported.class-initialization'),
    ('int f(int&&)=delete;int f(int&&)=delete;int main(){return 0;}', 'cpp.deleted-definition-not-first'),
    ('template<class T>struct Box{Box(const Box&)=delete;Box(int){}};int main(){Box<int>a(1);Box<int>b(a);return 0;}', 'cpp.use-of-deleted-function'),
    ('template<class T>struct Box{Box(T&)=delete;Box(int){}};int main(){int x=1;Box<int>a(x);return 0;}', 'cpp.ambiguous-overload'),
    ('template<class T>struct S{T&f(T&n){return n;}};int main(){S<int>s;return s.f(1);}', 'cpp.no-viable-overload'),
    ('struct B{B()=delete;virtual int value(){return 1;}};struct D:B{};int main(){D obj;return 0;}', 'cpp.deleted-default-constructor'),
    ('struct B{B()=delete;int x;};struct D:B{};int main(){D obj;return 0;}', 'cpp.unsupported.constructor-subobjects'),
    ('struct B{B()=delete;int x;};struct D{B b;};int main(){D obj;return 0;}', 'cpp.deleted-default-constructor'),
    ('struct B{B()=delete;int x;};struct D{B b;D(){}};int main(){return 0;}', 'cpp.use-of-deleted-function'),
)
GAPS = (
    ('struct S{static void*operator new(unsigned long)=delete;};int main(){return 0;}', 'cpp.unsupported.class-allocation-functions'),
    ('struct R{R(){}R(const R&)=delete;};R f(){return R();}int main(){f();return 0;}', 'cpp.unsupported.class-value-abi'),
    ('int g_;struct R{R(){g_++;}~R(){g_--;}};struct Q{R r;int k;Q():k(2){}};int main(){{Q q;if(g_!=1||q.k!=2)return 1;}return g_;}', 'cpp.unsupported.destructor-subobjects'),
    ('int g_;struct R{R(){g_++;}~R(){g_--;}R(const R&)=delete;};int main(){R a[3];return g_-3;}', 'cpp.unsupported.class-array-lifetime'),
    ('int g_;struct R{R(){g_++;}~R(){g_--;}R(const R&)=delete;};int f(int k){R a;while(k--){R b;if(k==2)goto out;}return 5;out:return g_;}int main(){return f(4)-1+g_;}', 'cpp.unsupported.goto-lifetime'),
    ('int g_;template<class T>struct R{T&p;R(T&q):p(q){g_++;}~R(){g_--;}R(const R&)=delete;};int main(){{int x=0;R<int>r(x);if(g_!=1||r.p)return 1;}return g_;}', 'cpp.unsupported.references'),
    ('int g_;struct M{void lock(){g_++;}void unlock(){g_--;}};template<class T>class G{T&m;public:explicit G(T&x):m(x){m.lock();}~G(){m.unlock();}G(const G&)=delete;G&operator=(const G&)=delete;};int main(){M m;{G<M> g(m);if(g_!=1)return 1;}return g_;}', 'cpp.unsupported.references'),
    ('struct R{R(){}R(const R&)=delete;int x;};int main(){R a,b;a.x=1;b=a;return b.x-1;}', 'cpp.unsupported.class-assignment'),
    ('struct S{S&operator=(int)=delete;int x;};int main(){S a;a.x=0;S b;b=a;return b.x;}', 'cpp.unsupported.class-assignment'),
    ('struct S{operator int()=delete;};int main(){S a;return 0;}', 'cpp.unsupported.classes'),
    ('struct S{virtual void f()=delete;};int main(){return 0;}', 'cpp.unsupported.virtual-functions'),
    ('struct R{~R()=delete;int x;};int main(){R*p=new R;return p==nullptr;}', 'cpp.unsupported.destructor-subobjects'),
    ('struct R{~R()=delete;int x;};void f(R){}int main(){return 0;}', 'cpp.unsupported.class-value-abi'),
    ('namespace{struct R{int x;R(const R&)=delete;R()=default;};}int main(){R r;r.x=0;return r.x;}', 'cpp.unsupported.class-linkage'),
    ('struct R{int x;R()=default;R(const R&)=delete;};int main(){return __is_trivially_copyable(R);}', 'cpp.unsupported.trivially-copyable-query'),
    ('struct R{int x;R(){}R(R&&)=delete;R(const R&o):x(o.x){}};int main(){R b=R();return 0;}', 'cpp.unsupported.class-initialization'),
    ('struct R{int x;R(){}R(R&&)=delete;R(const R&o):x(o.x){}};int main(){R b(static_cast<R&>(*new R));return 0;}', 'cpp.unsupported.class-conversions'),
    ('int f(int&&x){return x;}int main(){return f(0);}', 'cpp.unsupported.references'),
    ('int f(int&&);int main(){return 0;}', 'cpp.unsupported.references'),
    ('struct R{int x;R&operator=(R&&)=delete;R&operator=(const R&o){x=o.x;return *this;}};int main(){R a;a.x=0;R b;b=a;return b.x;}', 'cpp.unsupported.class-assignment'),
    ('int f(int&&,...)=delete;int main(){return 0;}', 'cpp.unsupported.references'),
    ('int f(int&)=delete;int f(int&&);int main(){return 0;}', 'cpp.unsupported.references'),
    ('template<class T>struct Box{T v;Box(T x):v(x){}Box(Box&&o):v(o.v){}};int main(){Box<int>b(1);return b.v-1;}', 'cpp.unsupported.references'),
    ('template<class T>struct Box{T v;Box(T x):v(x){}void f(T&&o){v=o;}};int main(){Box<int>b(1);return b.v-1;}', 'cpp.unsupported.references'),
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
