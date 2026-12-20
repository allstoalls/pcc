"""Original C++17 tests for real integral static constexpr member storage.

No trait-specific syntax rewriting or fake enum representation. The two-TU
programs exercise the same source bytes in PCC-owned ELF and an explicit
C++17 oracle. The transport's platform scope is Linux x86-64.
"""
import os
import shutil

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.owned_execution import (
    TARGET, Execution, assert_exact, compile_host_cpp, compile_reference_cpp, run_executable,
)

PREFIX = """
template<class T,T V> struct constant {
    static constexpr T value = V;
    using value_type = T;
    using type = constant;
};
"""
MEMBER = "_ZN8constantIiLi7EE5valueE"
LEFT = PREFIX + """
using seven = constant<int,7>;
const int *other_address();
const int *stored_address = &seven::value;
enum SevenProof { seven_proof = seven::value };
enum DirectProof { direct_proof = constant<int,7>::value };
using same_type = seven::type;
int cpp_test_entry() {
    const int& reference = seven::value;
    if (&reference != stored_address || other_address()!=stored_address) return 1;
    if (&constant<int,8>::value == stored_address) return 2;
    if (&same_type::value != stored_address) return 3;
    return reference + seven_proof + direct_proof + constant<int,8>::value + 13;
}
"""
RIGHT = PREFIX + """
const int *other_address() { return &constant<int,7>::value; }
"""
INHERITED = PREFIX + """
template<class A,class B> struct same : constant<bool,false> {};
template<class A> struct same<A,A> : constant<bool,true> {};
enum Proof { proof_same = same<int,int>::value, proof_different = same<int,long>::value };
int cpp_test_entry() {
    if (!same<int,int>::value || same<int,long>::value) return 1;
    if (&same<int,int>::value != &constant<bool,true>::value) return 2;
    if (&same<int,long>::value == &constant<bool,true>::value) return 3;
    return 41 + proof_same - proof_different;
}
"""
METHOD = """
template<int N> struct S {
    constexpr static int value=N;
    static int get(){return value;}
};
int cpp_test_entry(){return S<42>::get();}
"""


OBJECT = """
template<int N> struct S { static constexpr int value=N; };
int count=0;
S<7>* touch(S<7>* p){count+=1;return p;}
int cpp_test_entry(){S<7> obj;int result=touch(&obj)->value;return result+35*count;}
"""


WIDTHS = PREFIX + """
int cpp_test_entry(){
    const signed char& neg=constant<signed char,-7>::value;
    const unsigned char& high=constant<unsigned char,255>::value;
    if (neg!=-7 || high!=255) return 1;
    return 42;
}
"""

MEMBER_ICE = """
template<int N> struct S { static constexpr int value=N; enum{K=value}; };
int cpp_test_entry(){return S<42>::K;}
"""


def parse(source):
    parser = CppParser(target_triple=TARGET)
    return parser.parse(source, "original.cpp")


def test_literal_member_identity_and_lazy_storage():
    ast = parse("""
        template<class T> struct S { static constexpr int value=7; };
        const int *x = &S<int>::value;
        const int *y = &S<long>::value;
        const int *z = &S<int>::value;
        int f(){ return sizeof(S<char>::value); }
    """)
    names = [node.name for node in ast.ext if getattr(node, "definition_linkage", "") == "external_odr_data"]
    assert sorted(names) == ["_ZN1SIiE5valueE", "_ZN1SIlE5valueE"]


def test_definition_bound_constant_and_real_object_identity():
    ast = parse(LEFT)
    definitions = [node for node in ast.ext
                   if getattr(node, "definition_linkage", "") == "external_odr_data"]
    assert len(definitions) == 2
    names = {node.name for node in definitions}
    assert MEMBER in names
    assert "_ZN8constantIiLi8EE5valueE" in names
    for node in definitions:
        assert node.type.quals == ["const"]
        assert node.init is not None


def test_layout_and_unevaluated_use_do_not_emit_static_storage():
    ast = parse(PREFIX + "using c=constant<int,7>; int c_size(){return sizeof(c)+sizeof(c::value);}")
    assert not any(getattr(node, "definition_linkage", "") == "external_odr_data" for node in ast.ext)


@pytest.mark.parametrize("source,code", [
    ("template<int N> class S{static constexpr int v=N;}; int f(){return S<1>::v;}", "cpp.member-access"),
    ("template<int N> struct B{static constexpr int v=N;};template<class T> class D:B<42>{};"
     "using X=D<int>;int f(){return X::v;}", "cpp.member-access"),
    ("template<int N> struct B{static constexpr int v=N;};template<class T> class D:B<42>{};"
     "int f(){return D<int>::v;}", "cpp.member-access"),
    ("template<int N> struct S{static constexpr int v=N;};int f(){S<1>::v=2;return 0;}", "cpp.const-assignment"),
    ("template<int N> struct S{static constexpr int v=N+1;};", "cpp.unsupported.class-template-static-constant"),
    ("template<int N> struct S{static constexpr int N=N;};", "cpp.redeclaration"),
    ("template<int N> struct S{static constexpr float v=N;};", "cpp.unsupported.class-template-static-constant"),
])
def test_reject_invalid_or_unimplemented_shape(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
@pytest.mark.parametrize("units", [
    (("left.cpp", LEFT), ("right.cpp", RIGHT)),
    (("right.cpp", RIGHT), ("left.cpp", LEFT)),
    (("inherited.cpp", INHERITED),),
    (("method.cpp", METHOD),),
    (("object.cpp", OBJECT),),
    (("widths.cpp", WIDTHS),),
    (("member_ice.cpp", MEMBER_ICE),),
], ids=["left-first", "right-first", "inherited", "method", "object", "widths", "member-ice"])
def test_owned_native_matches_real_cpp17(units, tmp_path):
    artifact = compile_host_cpp(units)
    owned = tmp_path / "owned"
    owned.write_bytes(artifact.executable)
    owned.chmod(0o700)
    expected = Execution(42, b"\x2a\x00\x00\x00", b"")
    assert_exact(run_executable(owned), expected)
    oracle = shutil.which(os.environ.get("PCC_CPP_ORACLE", "g++"))
    assert oracle, "explicit C++17 oracle unavailable"
    assert_exact(run_executable(compile_reference_cpp(units, tmp_path / "reference", compiler=oracle)), expected)
