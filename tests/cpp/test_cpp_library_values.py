"""Owned library classes that move, count and compute: smart pointers, vector and complex.

N4659 [unique.ptr], [util.smartptr.shared], [vector], [complex.numbers]. The
reference compiles the same programs against its own headers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are linked, not run, so the C functions can be traps.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    'atan2', 'copysign', 'cos', 'exp', 'floor', 'fmax', 'fmod', 'frexp', 'hypot', 'hypotf', 'hypotl', 'ldexp', 'log',
    'pow', 'sin', 'sqrt'))
PROGRAMS = [
    ('unique-pointers-move-ownership', 42, '''
static int trace;
static void note(int kind, int value) { trace = (trace * 31 + kind * 7 + value) % 1000003; }
#include <memory>
struct X{int v;X(int a=7,int b=0):v(a+b){note(1, v);}~X(){note(2, v);}int g()const{return v*2;}};
struct H{std::unique_ptr<X> p,q;H(int a){if(a>2)p=std::unique_ptr<X>(new X(a));else q=std::unique_ptr<X>(new X(-a));}int g()const{return p?p->g():q->g();}};
std::unique_ptr<X> mk(int a){auto r=std::make_unique<X>(a,1);return r;}
static int check(){H a(3),b(1);note(3, a.g());note(3, b.g());auto u=mk(5);std::unique_ptr<X> w(std::move(u));note(3, !u);note(3, w->v);w=mk(8);w=nullptr;note(3, w==nullptr);w.reset(new X(1));std::unique_ptr<X> z=nullptr;z.swap(w);note(3, (bool)w);note(3, (*z).v);return trace - 572631;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('shared-pointers-count-owners', 42, '''
static int trace;
static void note(int kind, int value) { trace = (trace * 31 + kind * 7 + value) % 1000003; }
#include <memory>
struct X{int v;X(int a=7,int b=0):v(a+b){note(1, v);}~X(){note(2, v);}int g()const{return v*2;}};
template<class T>std::shared_ptr<T> plan(int n){return std::make_shared<T>(n);}
static int check(){std::shared_ptr<X> p;if(!p||p->v!=3)p=plan<X>(3);note(3, p.use_count());{std::shared_ptr<X> q=p;auto r=q;note(3, p.use_count());q.reset();note(3, r.use_count());note(3, q==nullptr);r=std::make_shared<X>();note(3, p.use_count());std::swap(p,r);note(4, p->v);note(4, (*r).g());}
p=std::shared_ptr<X>(new X(4,5));std::shared_ptr<X> s(std::move(p));note(4, p.get()==nullptr);note(4, s->v);note(4, s!=p);const std::shared_ptr<X>&c=s;p=c;p=p;note(3, c.use_count());return trace - 656418;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('vectors-move-swap-and-compare', 42, '''
#include <vector>
#include <utility>
static std::vector<int> mk(int n){std::vector<int> r;for(int i=0;i<n;++i)r.push_back(i);return r;}
static int check(){std::vector<int> a=mk(5),b=mk(5),c=mk(4);if(a!=b||a==c||!(c<a)||a<b||!(a>c)||!(a<=b)||!(a>=b))return 1;const int*p=a.data();std::vector<int> d(std::move(a));if(!a.empty()||d.data()!=p)return 2;b=std::move(d);if(!d.empty()||b.data()!=p||b.size()!=5)return 3;b=mk(3);b.swap(c);if(b.size()!=4||c.size()!=3)return 4;std::swap(b,c);if(b.size()!=3)return 5;c=b;return c==b?0:6;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('vector-of-a-moved-from-vector', 42, '''
#include <vector>
#include <string>
static int check(){std::vector<int> v;v.push_back(3);std::vector<int> w(static_cast<std::vector<int>&&>(v));return w[0]-3+v.size();}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('complex-objects-and-their-parts', 42, '''
#include <complex>
#include <cstddef>
template<class T>void fill(const char*in,T buff[],int n){for(int i=0;i<n;++i)buff[i]=*(const T*)(in+i*sizeof(T));buff[n]=0;}
template<class T>int go(){
  T raw[4]={T(1),T(2),T(3),T(4)},out[6];
  std::complex<T> *b=(std::complex<T>*)out;fill((const char*)raw,b,2);
  if(out[0]!=1||out[1]!=2||out[2]!=3||out[3]!=4||out[4]!=0||out[5]!=0)return 1;
  b[0]=b[0].imag();b[2]=b[1];b[2]+=b[0];b[2]-=T(1);b[2]*=2;
  if(b[0].real()!=2||b[0].imag()!=0||b[2].real()!=8||b[2].imag()!=8)return 2;
  std::complex<T> z,w(3),v(1,-2),*p=&v;p->imag(p->real()+5);
  if(z.real()!=0||z.imag()!=0||w.imag()!=0||v.imag()!=6||z==b[0])return 3;
  std::complex<T> q=-(v+b[1])-w;
  if(q.real()!=-7||std::imag(q)!=-10||std::norm(q)!=149||q==std::conj(q))return 4;
  return sizeof(z)==2*sizeof(T)?0:5;
}
static int check(){return std::norm(3)!=9?1:go<float>()+10*go<double>()+100*go<long double>();}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('complex-values-with-real-scalars', 42, '''
#include <complex>
static int check(){
  std::complex<double> a(1,2),b=a*3.0,c=2.0*a,d=a/4.0,e=+a;b+=c;b*=2;b/=4;b-=1;
  if(b.real()!=1.5||b.imag()!=5||d.real()!=0.25||d.imag()!=0.5||a!=e||std::real(c)!=2)return 1;
  const std::complex<float> f(1.5f);return f.real()==1.5f&&sizeof(f)==8?0:2;
}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('complex-functions', 3124222, r'''
#include <cmath>
#include <complex>
#include <cstdio>
static int out; static void show(std::complex<double> z) { char b[64]; int n = snprintf(b, 64, "%.9g,%.9g", z.real(), z.imag()); for (int i = 0; i < n; ++i) if (b[i] != '-' || !(z.real() != z.real() || z.imag() != z.imag())) out = (out * 31 + b[i]) % 1000003; }
int cpp_test_entry() { double inf = __builtin_inf(), nan = __builtin_nan(""), zero = 0.0; double parts[] = {0.0, -zero, 1.0, -2.5, 700.0, inf, -inf, nan}; for (double a : parts) for (double b : parts) { std::complex<double> z(a, b); show(std::log(z)); show(std::log10(z)); if (!(std::isinf(a) && !std::isfinite(b))) show(std::exp(z)); double m = std::abs(z), g = std::arg(z); show(std::complex<double>(m, g)); } show(std::polar(2.0, 0.5)); show(std::polar(3.0)); std::complex<float> f(3.0f, 4.0f); std::complex<long double> l(3.0L, 4.0L); std::complex<double> e = std::exp(std::complex<double>(inf, inf)), k = std::exp(std::complex<double>(-inf, nan)); return out * 10 + int(std::abs(f)) + int(std::abs(l)) + (std::isinf(e.real()) && std::isnan(e.imag())) + (k.real() == 0 && k.imag() == 0); }
'''),
    ('cmath-integers', 42215, r'''
#include <cmath>
#include <cstdint>
#include <type_traits>
enum Plain { one = 1 };
static_assert(std::is_same_v<decltype(std::sqrt(4)), double> && std::is_same_v<decltype(std::sqrt(4.0f)), float> && std::is_same_v<decltype(std::sqrt(4.0L)), long double>, "");
static_assert(std::is_same_v<decltype(std::pow(2, 3)), double> && std::is_same_v<decltype(std::pow(2.0f, 3)), double> && std::is_same_v<decltype(std::pow(2.0f, 3.0)), double> && std::is_same_v<decltype(std::pow(2, 3.0L)), long double> && std::is_same_v<decltype(std::pow(2.0f, 3.0f)), float>, "");
static_assert(std::is_same_v<decltype(std::fmax('a', 1.0f)), double> && std::is_same_v<decltype(std::ldexp(3, 2)), double> && std::is_same_v<decltype(std::hypot(3u, 4L)), double>, "");
int cpp_test_entry() { std::int64_t big = 1000000; bool t = true; const long three = 3; int e = 0; double m = std::frexp(12, &e); int r = int(std::sqrt(big)); r += int(std::pow(2, 10)) + int(std::pow(three, 2.0f)) + int(std::fmax(three, 7)) + int(std::floor(9)) + int(std::fabs(-4)); r += int(std::ldexp(three, 4)) + e * 10000 + int(m * 100) + int(std::sqrt(t)) + int(sqrt(16)) + int(pow(2, 5.0)); return r + int(std::log(1)) + int(std::atan2(0, 1L)) + int(std::fmod(17, 5.0f)); }
'''),
]
INVALID = [
    ('#include <memory>\nint main(){std::shared_ptr<int> p;std::unique_ptr<int> q;q=p;return 0;}', 'cpp.no-viable-overload'),
]
GAPS = [
    ('#include <complex>\nint main(){std::complex<double> a(1,2),b(3,4);a=a*b;return 0;}', 'cpp.static-assertion-failed'),
    ('#include <complex>\nint main(){std::complex<double> a(1,2),b(3,4);a=a/b;return 0;}', 'cpp.static-assertion-failed'),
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
