"""First reusable compile-time partial class/alias unit; not full type_traits."""
import pytest
from pcc.frontends.cpp import CppDiagnostic
from tests.cpp.test_cpp_class_template_enums import lower

POSITIVE={
 'reference-kind':"""
    template<class T> struct Kind { enum {value=0}; };
    template<class T> struct Kind<T&> { enum {value=1}; };
    template<class T> struct Kind<T&&> { enum {value=2}; };
    template<class T> struct Kind<const T&> { enum {value=3}; };
    int main() {
        return 36 + Kind<int>::value + Kind<int&>::value
                  + Kind<int&&>::value + Kind<const int&>::value;
    }""",
 'remove-reference':"""
    template<class T> struct Strip { using type=T; };
    template<class T> struct Strip<T&> { using type=T; };
    template<class T> struct Strip<T&&> { using type=T; };
    template<class T> using Bare = typename Strip<T>::type;
    template<class T, class U> struct Same { enum { value = 0 }; };
    template<class T> struct Same<T,T> { enum { value = 1 }; };
    int main() {
        return 40 + Same<Bare<const int&&>,const int>::value
                  + Same<Bare<int*&>,int*>::value + Same<int&&,int&>::value;
    }""",
 'pointer-pattern':'template<class T> struct A{};template<class T> struct A<T*>{};'
                   'int main(){return 41+sizeof(A<int*>);}',
 'nested-const-pointer':"""
    template<class T> struct Pick {enum {value=0};};
    template<class T> struct Pick<T*> {enum {value=1};};
    template<class T> struct Pick<const T*> {enum {value=2};};
    template<class T> struct Pick<T**> {enum {value=3};};
    template<class T> struct Pick<T* const> {enum {value=4};};
    int main() {
        return 32 + Pick<int*>::value + Pick<const int*>::value
                  + Pick<int**>::value + Pick<int* const>::value + Pick<int>::value;
    }""",
 'const-removal':"""
    template<class T> struct Strip { using type=T; };
    template<class T> struct Strip<const T> { using type=T; };
    using Value=typename Strip<const int>::type;
    using Pointer=typename Strip<int *const>::type;
    int main(){Value n=41;Pointer p=&n;*p+=1;return n;}""",
 'repeated-nested-parameter':"""
    template<class T,class U> struct Same {enum{value=0};};
    template<class T> struct Same<const T*,T> {enum{value=2};};
    int main(){return 40+Same<const int*,int>::value+Same<const int*,long>::value
        +Same<int*,int>::value;}""",
 'repeated-type-identity':'template<class T,class U> struct Same{enum{value=0};};template<class T> struct Same<T,T>{enum{value=1};};int main(){return 40+Same<int,int>::value+Same<const int,const int>::value+Same<int,unsigned int>::value;}',
 'pointer-typedef-identity':'using P=int*;template<class T,class U> struct Same{enum{value=0};};template<class T> struct Same<T,T>{enum{value=1};};int main(){return 40+Same<P,int*>::value+Same<const int*,const int*>::value+Same<int*,const int*>::value;}',
 'bool-partial-type-alias':'template<bool B,class T,class F> struct Cond{using type=T;};template<class T,class F> struct Cond<false,T,F>{using type=F;};using A=typename Cond<true,int,unsigned char>::type;using B=typename Cond<false,unsigned char,int>::type;int main(){A a=20;B b=22;return a+b;}',
 'disjoint-fixed-nttp-partials':'template<int N,class T> struct Pick;template<class T> struct Pick<1,T>{using type=T;};template<class T> struct Pick<2,T>{using type=const T;};using A=typename Pick<1,int>::type;using B=typename Pick<2,int>::type;int main(){A a=20;B b=22;return a+b;}',
 'qualified-value-as-nttp':'template<int N> struct A{enum{value=N};};template<int N> int f(){return N;}int main(){return f<A<42>::value>();}',
 'member-alias-primary':'template<class T> struct A{using type=T;};using B=typename A<int>::type;int main(){B x=42;return x;}',
}
NEGATIVE={
 'reference-void':'template<class T> struct A{}; A<void&&> a;',
 'reference-pointer':'template<class T> struct A{}; A<int&*> a;',
 'reference-collision':'template<class T> struct A{};template<class T> struct A<T&&>{};template<class U> struct A<U&&>{};',
 'aliased-rvalue-binding':"""
    template<class T> struct Id { using type = T; };
    using R = typename Id<int&&>::type;
    int main() { int value = 42; R alias = value; return alias; }
    """,
 'aliased-rvalue-lifetime':"""
    template<class T> struct Id { using type = T; };
    using R = typename Id<int&&>::type;
    int main() { R alias = 42; return alias; }
    """,
 'not-more-specialized':'template<class T,class U> struct A{};template<class T,class U> struct A<T,U>{};',
 'missing-primary':'template<class T> struct A<T,T>{};',
 'undeducible-nested':'template<class T> struct A{};template<class T,class U> struct A<T*>{};',
 'duplicate-nested':'template<class T>struct A{};template<class T>struct A<const T*>{};template<class U>struct A<const U*>{};',
 'late-nested':'template<class T>struct A{}; A<const int*>* p; template<class U>struct A<const U*>{};',
 'duplicate-partial':'template<class T,class U> struct A{};template<class T> struct A<T,T>{};template<class U> struct A<U,U>{};',
 'overlap-not-ordered':'template<class T,class U> struct A{};template<class T> struct A<T,T>{using type=int;};template<class U> struct A<int,U>{using type=int;};using B=typename A<int,int>::type;',
 'private-member-alias':'template<class T> class A{using type=T;};using B=typename A<int>::type;',
 'not-type-member':'template<int N> struct A{enum{value=N};};using B=typename A<42>::value;',
 'missing-member':'template<class T> struct A{};using B=typename A<int>::type;',
 'partial-after-use':'template<class T,class U> struct A{};A<int,int>* x;template<class T> struct A<T,T>{};',
}

@pytest.mark.parametrize('name',POSITIVE)
def test_compile_time_class_partial_and_alias_lower(name):
    assert 'define' in lower(POSITIVE[name])

@pytest.mark.parametrize('name',NEGATIVE)
def test_unqualified_or_invalid_partial_is_fail_closed(name):
    with pytest.raises(CppDiagnostic):lower(NEGATIVE[name])


def test_reference_kind_survives_class_argument_mangling():
    # Itanium C++ ABI 5.1.5.3, reference type encodings R and O.
    ir = lower("""
        template<class T> struct Kind {};
        void foo(Kind<int&> x) {}
        void foo(Kind<int&&> x) {}
    """)
    assert "@_Z3foo4KindIRiE(" in ir
    assert "@_Z3foo4KindIOiE(" in ir


@pytest.mark.integration
@pytest.mark.parametrize('name',POSITIVE)
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_compile_time_class_partial_same_original_execution(name,tmp_path,monkeypatch):
    import subprocess
    from tests.cpp.owned_execution import Execution
    from tests.cpp.test_cpp_class_execution import record_execution
    from tests.cpp.test_cpp_cerrno_ctime_headers import owned_executable
    from tests.cpp.test_cpp_class_template_enums import oracle
    source=POSITIVE[name]; expected=Execution(42,b'',b'');owned=tmp_path/'owned';owned.write_bytes(owned_executable(source,monkeypatch));owned.chmod(0o700);record_execution(owned,expected)
    unit=tmp_path/'original.cpp';unit.write_text(source);ref=tmp_path/'reference'
    run=subprocess.run([oracle(),'-std=c++17','-pedantic-errors','-O0',str(unit),'-o',str(ref)],capture_output=True,timeout=30);assert run.returncode==0,run.stderr;record_execution(ref,expected)
