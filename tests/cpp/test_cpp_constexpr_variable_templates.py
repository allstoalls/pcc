"""Original witnesses for actual C++17 dependent traits and variable storage.

No substituted standard header. The type query is compiler-owned and rejects
unmodeled class cases rather than making up an answer.
"""
import os
import shutil
import pytest
from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.owned_execution import (
    TARGET, Execution, assert_exact, compile_host_cpp, compile_reference_cpp, run_executable,
)

PREFIX = """
namespace traits {
    template<class T,T V> struct constant {
        static constexpr T value=V;
    };
    template<class T,class U> struct equal : constant<bool,false> {};
    template<class T> struct equal<T,T> : constant<bool,true> {};
    template<class T> inline constexpr bool int_v=equal<T,int>::value;
    template<class T> inline constexpr bool copyable_v=__is_trivially_copyable(T);
}
"""
LEFT = PREFIX + """
const bool *other_address();
const bool *stored=&traits::int_v<int>;
enum Proof { Yes=traits::int_v<int>, No=traits::int_v<long> };
int cpp_test_entry(){
    const bool& ref=traits::int_v<int>;
    if(!ref || &ref!=stored || other_address()!=stored) return 1;
    if(&traits::int_v<long> == stored || traits::int_v<long>) return 2;
    return 41+Yes-No;
}
"""
RIGHT = PREFIX + "const bool *other_address(){return &traits::int_v<int>;}"
FUNCTION = PREFIX + """
template<class T> bool tested(T value) {
    return traits::int_v<T> && traits::equal<T,int>::value;
}
int cpp_test_entry(){
    if(!tested(3) || tested(3L))return 1;
    return 42;
}
"""
QUERY = PREFIX + """
struct Plain {int a;double b;};
struct Nontrivial {~Nontrivial(){}};
enum Proof { Scalar=traits::copyable_v<unsigned short>, Void=traits::copyable_v<void>,
             Record=traits::copyable_v<Plain>, Destroy=traits::copyable_v<Nontrivial> };
int cpp_test_entry(){
    if(!traits::copyable_v<int> || !traits::copyable_v<Plain> ||
       traits::copyable_v<void> || traits::copyable_v<Nontrivial>) return 1;
    return 40+Scalar+Record-Void-Destroy;
}
"""

MEMBER_TYPE = PREFIX + """
template<class T> struct held { using type=T*; };
template<class T> inline constexpr bool points_to_int=__is_trivially_copyable(typename held<T>::type)
    && traits::equal<typename held<T>::type,int*>::value;
static_assert(points_to_int<int> && !points_to_int<long>);
int cpp_test_entry(){ return points_to_int<int> && !points_to_int<int*> ? 42 : 1; }
"""

DEFINITION_CONTEXT = PREFIX + """
template<class T> inline constexpr bool definite=__is_trivially_copyable(int);
template<class T> inline constexpr bool concrete=traits::int_v<int>;
template<class T> inline constexpr bool nested=traits::copyable_v<T>;
template<class T> inline constexpr int bytes=sizeof(T);
template<class T> struct S{static int get(){return bytes<T>;}};
int cpp_test_entry(){
    if(!definite<void> || !concrete<long> || !nested<int> || nested<void>)return 1;
    if(S<int>::get()!=4 || S<long>::get()!=8) return 2;
    return 42;
}
"""


def parse(source):
    return CppParser(target_triple=TARGET).parse(source, "original.cpp")


def test_real_ice_and_variable_object_storage():
    ast=parse(LEFT)
    names={node.name for node in ast.ext if getattr(node,"definition_linkage","")=="external_odr_data"}
    assert "_ZN6traits5int_vIiEE" in names
    assert "_ZN6traits5int_vIlEE" in names
    # The trait class owns its individual bool member storage too.
    assert "_ZN6traits8constantIbLb1EE5valueE" in names
    assert "_ZN6traits8constantIbLb0EE5valueE" in names


def test_unevaluated_specialization_does_not_emit_storage():
    ast=parse(PREFIX+"int size(){return sizeof(traits::int_v<int>);}")
    assert not any(getattr(node,"definition_linkage","")=="external_odr_data" for node in ast.ext)


def test_dependent_access_is_checked_at_instantiation():
    tree = parse("template<class T> class P{static constexpr int n=0;};"
                 "template<class T> inline constexpr int v=P<T>::n;")
    assert not any(getattr(node, "definition_linkage", "") == "external_odr_data" for node in tree.ext)


@pytest.mark.parametrize("source,code", [
    (PREFIX+"int f(){traits::int_v<int> = false;return 0;}", "cpp.const-assignment"),
    ("template<class T> inline constexpr bool v=v<T>;int f(){return v<int>;}", "cpp.invalid-constexpr-initializer"),
    ("template<class T> class P{static constexpr int n=0;};template<class T> inline constexpr int v=P<T>::n;"
     "int f(){return v<int>;}", "cpp.member-access"),
    ("template<int N> class P{static constexpr int n=N;};template<class T> struct D:P<42>{};"
     "template<class T> inline constexpr int v=D<T>::n;int f(){return v<int>;}", "cpp.member-access"),
    ("struct C;template<class T> inline constexpr bool v=__is_trivially_copyable(C);", "cpp.incomplete-class"),
])
def test_clear_bounds_and_invalid_cases(source,code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code==code


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64","amd64"))
@pytest.mark.parametrize("units",[
    (("left.cpp",LEFT),("right.cpp",RIGHT)),
    (("right.cpp",RIGHT),("left.cpp",LEFT)),
    (("function.cpp",FUNCTION),),
    (("query.cpp",QUERY),),
    (("member-type.cpp",MEMBER_TYPE),),
    (("definition-context.cpp",DEFINITION_CONTEXT),),
],ids=["left-first","right-first","dependent-function","truthful-query","member-type","definition-context"])
def test_owned_matches_original_cpp17(units,tmp_path):
    artifact=compile_host_cpp(units)
    owned=tmp_path/"owned"
    owned.write_bytes(artifact.executable);owned.chmod(0o700)
    expected=Execution(42,b"\x2a\x00\x00\x00",b"")
    assert_exact(run_executable(owned),expected)
    compiler=shutil.which(os.environ.get("PCC_CPP_ORACLE","g++"))
    assert compiler,"explicit C++17 oracle unavailable"
    assert_exact(run_executable(compile_reference_cpp(units,tmp_path/"oracle",compiler=compiler)),expected)
