"""Symbol names of function templates whose signature contains expressions.

Itanium C++ ABI, 5.1.6: an instantiation-dependent expression is a part of the
mangled name, in the form of the declaration. Another compiler's unit calls the
same specialization by this name. The expected names are those of the reference
compiler for the unit with this one declaration, which checks them again.
"""
import subprocess

import pytest

from pcc.frontends.cpp import CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE, REFERENCE_UNAVAILABLE

HEAD = '''
typedef unsigned long U;namespace h {
template<class T>constexpr bool IsF(){return sizeof(T)==4;}
template<bool B,class T=void>struct EnT{};template<class T>struct EnT<true,T>{using type=T;};template<bool B>using En=typename EnT<B>::type;
template<class D>struct Tr{static constexpr U k=4;static constexpr U mb(){return 4;} using T=int;};
template<class D>using TFromD=typename D::T;template<class D>constexpr U Mx(D){return 4;}
template<class T,U N,int P=0>struct Sm{using T_=T;static constexpr U k=N;};template<class T>struct Vv{T x;};template<class A,class B>struct Two{static constexpr bool k=false;};
constexpr U kM=4;enum E{e1=1,e4=4};enum class F{a,b};
template<class D>using Vf=decltype(Mx(D()));template<class T,U K>using IfS=En<sizeof(T)==K>;template<class D>using IfD=En<sizeof(TFromD<D>)==4>;
struct Z{using T=int;static constexpr U k=4;static constexpr U mb(){return 4;}int z()const{return 1;}constexpr U P()const{return 4;}Z()=default;};
'''
# A declaration, a call, and the name of the specialization that it selects.
FORMS = [
    ('template<class T,En<!Two<T,bool>::k>* =nullptr>int f0(T){return 1;}', 'f0(1L)',
     '_ZN1h2f0IlTnPNS_3EnTIXntsr3TwoIT_bEE1kEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<!IsF<T>()>* =nullptr>int f1(T){return 1;}', 'f1(1L)',
     '_ZN1h2f1IlTnPNS_3EnTIXntcl3IsFIT_EEEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<sizeof(T)==4>* =nullptr>int f2(T){return 1;}', 'f2(1)',
     '_ZN1h2f2IiTnPNS_3EnTIXeqstT_Li4EEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<h::IsF<T>()&&(sizeof(T)!=2||true)>* =nullptr>int f3(T){return 1;}', 'f3(1)',
     '_ZN1h2f3IiTnPNS_3EnTIXaaclsr1hE3IsFIT_EEoonestS2_Li2ELb1EEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<!h::IsF<T>()>* =nullptr>int f4(T){return 1;}', 'f4(2L)',
     '_ZN1h2f4IlTnPNS_3EnTIXntclsr1hE3IsFIT_EEEvE4typeELPv0EEEiS2_'),
    ('template<class D,En<(D::k<=16)>* =nullptr>int f5(D){return 1;}', 'f5(z)',
     '_ZN1h2f5INS_1ZETnPNS_3EnTIXlesrT_1kLi16EEvE4typeELPv0EEEiS3_'),
    ('template<class D,En<Tr<D>::k==4>* =nullptr>int f6(D){return 1;}', 'f6(z)',
     '_ZN1h2f6INS_1ZETnPNS_3EnTIXeqsr2TrIT_EE1kLi4EEvE4typeELPv0EEEiS3_'),
    ('template<class D,En<D::mb()==4>* =nullptr>int f7(D){return 1;}', 'f7(z)',
     '_ZN1h2f7INS_1ZETnPNS_3EnTIXeqclsrT_2mbELi4EEvE4typeELPv0EEEiS3_'),
    ('template<class T>auto g1(T a)->decltype(a+1){return a+1;}', 'g1(1)',
     '_ZN1h2g1IiEEDTplfp_Li1EET_'),
    ('template<class D,En<sizeof(TFromD<D>)==4>* =nullptr>int f10(D){return 1;}', 'f10(z)',
     '_ZN1h3f10INS_1ZETnPNS_3EnTIXeqstNT_1TELi4EEvE4typeELPv0EEEiS3_'),
    ('template<class T,class D,En<(Tr<D>::mb()/sizeof(T)>0)>* =nullptr>int f11(T,D){return 1;}', 'f11(1,z)',
     '_ZN1h3f11IiNS_1ZETnPNS_3EnTIXgtdvclsr2TrIT0_EE2mbEstT_Li0EEvE4typeELPv0EEEiS4_S3_'),
    ('template<class T,En<((U)1<<sizeof(T))==16>* =nullptr>int f12(T){return 1;}', 'f12(1)',
     '_ZN1h3f12IiTnPNS_3EnTIXeqlscvmLi1EstT_Li16EEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<static_cast<int>(sizeof(T))==4>* =nullptr>int f13(T){return 1;}', 'f13(1)',
     '_ZN1h3f13IiTnPNS_3EnTIXeqscistT_Li4EEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<(sizeof(T)==4)?true:false>* =nullptr>int f14(T){return 1;}', 'f14(1)',
     '_ZN1h3f14IiTnPNS_3EnTIXqueqstT_Li4ELb1ELb0EEvE4typeELPv0EEEiS2_'),
    ('template<class D>Vf<D> f16(D d,const Vf<D>*p,Vf<D>*q){return *q;}', 'h::f16<Z>(z,&u,&u)',
     '_ZN1h3f16INS_1ZEEEDTcl2MxcvT__EEES2_PKS3_PS3_'),
    ('template<class T,IfS<T,4>* =nullptr>int f17(T,IfS<T,4>*){return 1;}', 'f17(1,nullptr)',
     '_ZN1h3f17IiTnPNS_3EnTIXeqstT_Lm4EEvE4typeELPv0EEEiS2_S5_'),
    ('template<class D,IfD<D>* =nullptr>int f18(D){return 1;}', 'f18(z)',
     '_ZN1h3f18INS_1ZETnPNS_3EnTIXeqstNT_1TELi4EEvE4typeELPv0EEEiS3_'),
    ('template<class D,En<Mx(D())==kM>* =nullptr>int f19(D){return 1;}', 'f19(z)',
     '_ZN1h3f19INS_1ZETnPNS_3EnTIXeqcl2MxcvT__EEL_ZNS_L2kMEEEvE4typeELPv0EEEiS3_'),
    ('template<class D,En<h::Mx(D())==h::kM>* =nullptr>int f20(D){return 1;}', 'f20(z)',
     '_ZN1h3f20INS_1ZETnPNS_3EnTIXeqclsr1hE2MxcvT__EEL_ZNS_L2kMEEEvE4typeELPv0EEEiS3_'),
    ('template<class T,U N,En<(N*sizeof(T)<=16)>* =nullptr>int f21(Sm<T,N>){return 1;}', 'f21(s)',
     '_ZN1h3f21IiLm2ETnPNS_3EnTIXlemlT0_stT_Li16EEvE4typeELPv0EEEiNS_2SmIS2_XT0_ELi0EEE'),
    ('template<class T,U N>int f22(Sm<T,N>,Sm<T,(N+1)/2>*,const Sm<T,(N+1)/2>&){return 1;}', 'f22<int,2>(s,nullptr,s1)',
     '_ZN1h3f22IiLm2EEEiNS_2SmIT_XT0_ELi0EEEPNS1_IS2_XdvplT0_Li1ELi2EELi0EEERKS4_'),
    ('template<class T,En<sizeof(T)==sizeof(int)>* =nullptr>int f24(T){return 1;}', 'f24(1)',
     '_ZN1h3f24IiTnPNS_3EnTIXeqstT_Lm4EEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<sizeof(T)==e4>* =nullptr>int f25(T){return 1;}', 'f25(1)',
     '_ZN1h3f25IiTnPNS_3EnTIXeqstT_LNS_1EE4EEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<(sizeof(T)>=4U&&sizeof(T)<8UL)>* =nullptr>int f26(T){return 1;}', 'f26(1)',
     '_ZN1h3f26IiTnPNS_3EnTIXaagestT_Lj4EltstS2_Lm8EEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<alignof(T)==4>* =nullptr>int f29(T*){return 1;}', 'f29(a)',
     '_ZN1h3f29IiTnPNS_3EnTIXeqatT_Li4EEvE4typeELPv0EEEiPS2_'),
    ('template<class D,En<Sm<D,2>::k==2>* =nullptr>int f30(D){return 1;}', 'f30(z)',
     '_ZN1h3f30INS_1ZETnPNS_3EnTIXeqsr2SmIT_Li2EEE1kLi2EEvE4typeELPv0EEEiS3_'),
    ('template<class D,En<Tr<D>::k==4>* =nullptr,En<Tr<D>::k!=5>* =nullptr>int f32(D,Tr<D>*){return 1;}', 'f32<Z>(z,nullptr)',
     '_ZN1h3f32INS_1ZETnPNS_3EnTIXeqsr2TrIT_EE1kLi4EEvE4typeELPv0ETnPNS2_IXnesr2TrIS3_EE1kLi5EEvE4typeELS7_0EEEiS3_PNS_2TrIS3_EE'),
    ('template<class T,En<U(sizeof(T))==4>* =nullptr>int f33(T){return 1;}', 'f33(1)',
     '_ZN1h3f33IiTnPNS_3EnTIXeqcvmstT_Li4EEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<T(1)==T(1)&&T()==0>* =nullptr>int f34(T){return 1;}', 'f34(1)',
     '_ZN1h3f34IiTnPNS_3EnTIXaaeqcvT_Li1EcvS2_Li1EeqcvS2__ELi0EEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<sizeof(Vv<T>)==4>* =nullptr>int f35(T){return 1;}', 'f35(1)',
     '_ZN1h3f35IiTnPNS_3EnTIXeqstNS_2VvIT_EELi4EEvE4typeELPv0EEEiS3_'),
    ('template<class T,En<(sizeof(T)>>2)==1>* =nullptr>int f39(T){return 1;}', 'f39(1)',
     '_ZN1h3f39IiTnPNS_3EnTIXeqrsstT_Li2ELi1EEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<!IsF<T>()&&!IsF<T*>()>* =nullptr>int f40(T){return 1;}', 'f40(1L)',
     '_ZN1h3f40IlTnPNS_3EnTIXaantcl3IsFIT_EEntcl3IsFIPS2_EEEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<h::Tr<T>::k==4>* =nullptr>int f41(T){return 1;}', 'f41(1)',
     '_ZN1h3f41IiTnPNS_3EnTIXeqsr1h2TrIT_EE1kLi4EEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<::h::IsF<T>()>* =nullptr>int f42(T){return 1;}', 'f42(1)',
     '_ZN1h3f42IiTnPNS_3EnTIXclgssr1hE3IsFIT_EEEvE4typeELPv0EEEiS2_'),
    ('template<class T,En<::h::Tr<T>::k==4>* =nullptr>int f43(T){return 1;}', 'f43(1)',
     '_ZN1h3f43IiTnPNS_3EnTIXeqgssr1h2TrIT_EE1kLi4EEvE4typeELPv0EEEiS2_'),
    ('template<U K,class T,IfS<T,K>* =nullptr>int f44(T){return 1;}', 'h::f44<4>(1)',
     '_ZN1h3f44ILm4EiTnPNS_3EnTIXeqstT0_T_EvE4typeELPv0EEEiS2_'),
    ('template<class D,class T=typename D::T,En<sizeof(T)==4>* =nullptr>T f45(D){return 1;}', 'f45(z)',
     '_ZN1h3f45INS_1ZEiTnPNS_3EnTIXeqstT0_Li4EEvE4typeELPv0EEES3_T_'),
    ('template<class T,En<F(sizeof(T)/4)==F::b>* =nullptr>int f46(T){return 1;}', 'f46(1)',
     '_ZN1h3f46IiTnPNS_3EnTIXeqcvNS_1FEdvstT_Li4ELS2_1EEvE4typeELPv0EEEiS3_'),
    ('template<class T,class X=Tr<T>,class Y=Tr<X>*>struct Df{T k;};template<class T>int f47(const Df<T>&,Df<T,Vv<T>>*){return 1;}', 'f47<int>(*(Df<int>*)a,nullptr)',
     '_ZN1h3f47IiEEiRKNS_2DfIT_NS_2TrIS2_EEPNS3_IS4_EEEEPNS1_IS2_NS_2VvIS2_EEPNS3_ISB_EEEE'),
    ('template<class T>struct Cx{T r,i;Cx(T x,T y):r(x),i(y){}int v()const{return (int)r;}template<class V>auto add(const Cx<V>&o)const->Cx<decltype(r+o.r)>{return {r+o.r,i+o.i};}};', 'Cx<float>(1,2).add(Cx<double>(3,4)).v()',
     '_ZNK1h2CxIfE3addIdEENS0_IDTpldtdefpT1rdtfp_1rEEERKNS0_IT_EE'),
    ('template<class T>struct Cx{T r,i;Cx(T x,T y):r(x),i(y){}int v()const{return (int)r;}template<class V>auto mul(const V&o)const->Cx<decltype(r*o)>{return {r*o,i*o};}};', 'Cx<float>(1,2).mul(3.0).v()',
     '_ZNK1h2CxIfE3mulIdEENS0_IDTmldtdefpT1rfp_EEERKT_'),
    ('template<class T>struct Cx{T r,i;Cx(T x,T y):r(x),i(y){}int v()const{return (int)r;}template<bool B,class V>auto sel(const Cx<V>&o)->Cx<decltype(i-o.i)>{return {r-o.r,i-o.i};}};', 'Cx<float>(1,2).sel<true>(Cx<double>(3,4)).v()',
     '_ZN1h2CxIfE3selILb1EdEENS0_IDTmidtdefpT1idtfp_1iEEERKNS0_IT0_EE'),
    ('struct Ob{template<class T>int operator()(T t)const{return int(t);}};inline constexpr Ob ob{};template<class T>auto o1(T a)->decltype(h::ob(a)){return h::ob(a);}', 'o1(1L)',
     '_ZN1h2o1IlEEDTclL_ZNS_2obEEfp_EET_'),
    ('struct Ob{template<class T>int operator()(T t)const{return int(t);}};static constexpr Ob ob{};template<class T>auto o2(T a)->decltype(ob(a)+1){return ob(a);}', 'o2(1L)',
     '_ZN1h2o2IlEEDTplclL_ZNS_L2obEEfp_ELi1EET_'),
    ('template<class T>int take(T,Z){return 1;}template<class T>auto o3(T a)->decltype(take(a,Z())){return take(a,Z());}', 'o3(1L)',
     '_ZN1h2o3IlEEDTcl4takefp_cvNS_1ZE_EEET_'),
    ('template<class T>auto o4(T a)->decltype((bool(a+1))){return bool(a+1);}', 'o4(1L)',
     '_ZN1h2o4IlEEDTcvbplfp_Li1EET_'),
    ('template<class T>int take(T,int){return 1;}template<class T>auto o5(T a)->decltype(take(a,int())){return take(a,int());}', 'o5(1L)',
     '_ZN1h2o5IlEEDTcl4takefp_cvi_EEET_'),
    ('template<class M,class O>auto m1(M f,O&&o)->decltype((o.*f)()){return (o.*f)();}', 'm1(&Z::z,z)',
     '_ZN1h2m1IMNS_1ZEKFivERS1_EEDTcldsfp0_fp_EET_OT0_'),
    ('template<class M,class O>auto m2(M f,O*o)->decltype((o->*f)()+1){return (o->*f)();}', 'm2(&Z::z,&z)',
     '_ZN1h2m2IMNS_1ZEKFivES1_EEDTplclpmfp0_fp_ELi1EET_PT0_'),
    ('template<class M,class O,class...A>auto m3(M f,O o,A...a)->decltype(((*o).*f)(a...)){return ((*o).*f)(a...);}', 'm3(&Z::z,&z)',
     '_ZN1h2m3IMNS_1ZEKFivEPS1_JEEEDTcldsdefp0_fp_spfp1_EET_T0_DpT1_'),
    ('template<class T>auto g0(T t)->decltype(void(t+1),T()){return t;}', 'g0(4)', '_ZN1h2g0IiEEDTcmcvvplfp_Li1EcvT__EES1_'),
    ('template<class T>int g1(T,decltype((T(),1))* =nullptr){return 1;}', 'g1(2L)', '_ZN1h2g1IlEEiT_PDTcmcvS1__ELi1EE'),
]


def unit(declaration, call):
    return HEAD + declaration + '''
}
int main() {
    using namespace h;
    int a[3];
    Z z;
    U u = 1;
    Sm<int, 2> s;
    Sm<int, 1> s1;
    return (int)''' + call + ';\n}\n'


@pytest.mark.parametrize('declaration,call,name', FORMS, ids=[row[2].split('IDT')[0] for row in FORMS])
def test_names_are_those_of_the_abi(declaration, call, name):
    source = preprocess_cpp(unit(declaration, call), target_triple='arm64-apple-darwin', source_name='unit.cpp')
    parser = CppParser(target_triple='arm64-apple-darwin')
    parser.parse(source, 'unit.cpp')
    assert name in {getattr(entry.value, 'c_name', None) for entry in parser.instance_registry.entries.values()}


@pytest.mark.parametrize('declaration,call,name', FORMS, ids=[row[2].split('IDT')[0] for row in FORMS])
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_uses_the_same_name(declaration, call, name, tmp_path):
    (tmp_path / 'unit.cpp').write_text(unit(declaration, call))
    subprocess.run([REFERENCE, '-std=c++17', '-w', '-c', str(tmp_path / 'unit.cpp'), '-o', str(tmp_path / 'unit.o')],
                   check=True, capture_output=True, timeout=120)
    symbols = subprocess.run(['nm', str(tmp_path / 'unit.o')], check=True, capture_output=True, text=True, timeout=30).stdout
    assert {name, '_' + name} & {line.split()[-1] for line in symbols.splitlines()}
