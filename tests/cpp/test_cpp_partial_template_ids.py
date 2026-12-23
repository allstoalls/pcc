"""Partial specializations whose arguments are class template-ids.

N4659 [temp.class.spec], [temp.class.order], [temp.deduct.type]/8.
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
    ('nested-and-qualified-template-ids', 42, '''
template<class T>struct C{T r,i;};
template<class A,class B>struct P{A a;B b;};
template<int N,class T>struct V{T v[N];};
template<class T>struct K{static constexpr int v=1;};
template<class T>struct K<C<T>>{static constexpr int v=2;};
template<class T>struct K<C<C<T>>>{static constexpr int v=3;};
template<class T>struct K<C<T>*>{static constexpr int v=4;};
template<class A>struct K<P<A,A>>{static constexpr int v=5;};
template<class A,class B>struct K<const P<A,B>>{static constexpr int v=6;};
template<int N,class T>struct K<V<N,T>>{static constexpr int v=10+N;};
template<class T>struct K<V<3,T>&>{static constexpr int v=8;};
static int check(){return K<int>::v-1+K<C<int>>::v-2+K<C<C<int>>>::v-3+K<C<long>*>::v-4+K<P<int,int>>::v-5+K<P<int,long>>::v-1+K<const P<int,long>>::v-6+K<V<7,char>>::v-17+K<V<3,char>&>::v-8+K<V<4,char>&>::v-1;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('more-specialized-pattern-wins', 42, '''
template<class T>struct C{T r;};
template<class T,class U>struct K{static constexpr int v=1;};
template<class T>struct K<C<T>,T>{static constexpr int v=2;};
template<class T,class U>struct K<C<T>,U>{static constexpr int v=3;};
static int check(){return K<C<int>,int>::v-2+K<C<int>,long>::v-3+K<int,int>::v-1;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('partial-with-members', 42, '''
template<class T>struct C{T r;};
template<class T>struct K{T a;};
template<class T>struct K<C<T>>{T a[2];C<T> c;int n()const{return sizeof(a)+sizeof(c);}};
static int check(){K<C<int>> k;K<long> j;return k.n()-12+sizeof(j)-8;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('alias-of-a-partial', 42, '''
template<class T>struct VT{using type=T;};
template<>struct VT<float>{using type=double;};
template<class T>using vt=typename VT<T>::type;
template<class T>struct C{T r,i;};
template<class T>struct add{using type=vt<T>;};
template<class T>struct add<C<T>>{using type=C<vt<T>>;};
template<class T>using add_t=typename add<T>::type;
static int check(){add_t<C<float>> c;c.r=1.5;add_t<int> k=3;return (int)(sizeof(c)-16)+k-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
]
INVALID = [
    ('template<class T>struct C{T r;using type=T;};template<class T>struct K{};template<class T>struct K<typename C<T>::type>{};int main(){}', 'cpp.unsupported.class-templates'),
]
GAPS = [
    ('template<class T,class D=T*>struct U{T a;D d;};template<class T>struct K{static constexpr int v=1;};template<class T>struct K<U<T>>{static constexpr int v=2;};int main(){return K<U<int>>::v-2+K<U<int,int>>::v-1;}', 'cpp.unsupported.class-templates'),
    ('template<class...T>struct T_{};template<class T>struct K{static constexpr int v=1;};template<class...T>struct K<T_<T...>>{static constexpr int v=sizeof...(T);};int main(){return K<T_<int,int,int>>::v-3;}', 'cpp.unsupported.class-templates'),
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
