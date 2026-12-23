"""N4659 [temp.dep]/3, [class.member.lookup]: concrete template-id bases.

Generic inherited member enum/alias tests, not a substitute implementation
of std::integral_constant or std::is_same. Static object/ODR and dependent
base lookup remain separate capability boundaries.
"""
import subprocess
import pytest
from pcc.frontends.cpp import CppDiagnostic
from tests.cpp.test_cpp_class_template_enums import lower, oracle

POSITIVE={
 'nondependent-base-enumerator':'template<int N> struct B{enum{K=N};};template<class T> struct X:B<42>{};int main(){return X<int>::K;}',
 'concrete-base-type-alias':'template<class T> struct B{using type=T;};template<class T> struct X:B<int>{};using I=typename X<double>::type;int main(){I n=42;return n;}',
 'partial-selects-concrete-base':'template<int N> struct B{enum{K=N};};template<class T,class U>struct X:B<1>{};template<class T>struct X<T,T>:B<41>{};int main(){return X<int,int>::K+X<int,unsigned int>::K;}',
 'partial-inherited-type':'template<class T>struct B{using type=T;};template<bool F,class T>struct X:B<unsigned char>{};template<class T>struct X<false,T>:B<int>{};using I=typename X<false,char>::type;int main(){I n=42;return n;}',
 'derived-hides-member':'template<int N>struct B{enum{K=N};using type=unsigned char;};template<class T>struct X:B<1>{enum{K=42};using type=int;};using I=typename X<int>::type;int main(){I n=X<int>::K;return n;}',
 'empty-base-address-conversion':'template<int N>struct B{};template<class T>struct X:B<1>{};int main(){X<int> x;B<1>* p=&x;B<1>* q=&x;return p==q ? 42:1;}',
}
NEGATIVE={
 'private-inherited-enumerator':('template<int N>struct B{enum{K=N};};template<class T>class X:B<42>{};int main(){return X<int>::K;}','cpp.member-access'),
 'private-inherited-alias':('template<class T>struct B{using type=T;};template<class T>class X:B<int>{};using I=typename X<double>::type;','cpp.member-access'),
 'private-base-member':('template<int N>class B{enum{K=N};};template<class T>struct X:B<42>{};int main(){return X<int>::K;}','cpp.member-access'),
 'dependent-base':('template<int N> struct B{int v;};template<int N>struct X:B<N>{};int f(){X<1> x;return 1;}','cpp.unsupported.base-classes'),
 'partial-nonempty-base':('template<int N>struct B{int v;};template<class T,class U>struct X{};template<class T>struct X<T,T>:B<1>{};','cpp.unsupported.base-classes'),
 'inherited-function-owner':('template<int N>struct B{static int f(){return N;}};template<class T>struct X:B<42>{};int main(){return X<int>::f();}','cpp.unsupported.class-templates'),
}
@pytest.mark.parametrize('name',POSITIVE)
def test_concrete_template_id_bases_lower(name):
    assert 'define' in lower(POSITIVE[name])
@pytest.mark.parametrize('name',NEGATIVE)
def test_concrete_template_id_base_boundaries(name):
    source,code=NEGATIVE[name]
    with pytest.raises(CppDiagnostic) as caught:lower(source)
    assert caught.value.code==code
@pytest.mark.integration
@pytest.mark.parametrize('name',POSITIVE)
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_concrete_template_id_base_same_original_execution(name,tmp_path,monkeypatch):
    from tests.cpp.owned_execution import Execution
    from tests.cpp.test_cpp_class_execution import record_execution
    from tests.cpp.test_cpp_cerrno_ctime_headers import owned_executable
    src=POSITIVE[name];expected=Execution(42,b'',b'');owned=tmp_path/'owned';owned.write_bytes(owned_executable(src,monkeypatch));owned.chmod(0o700);record_execution(owned,expected)
    unit=tmp_path/'original.cpp';unit.write_text(src);ref=tmp_path/'reference'
    result=subprocess.run([oracle(),'-std=c++17','-pedantic-errors','-O0',str(unit),'-o',str(ref)],capture_output=True,timeout=30);assert result.returncode==0,result.stderr;record_execution(ref,expected)
