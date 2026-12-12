"""Bounded C++17 type-trait owners and the original NumPy type expressions.

Type identity, class specialization selection and ordinary constexpr objects
are real. The NumPy configuration/build/import gates remain independent.
"""
from pathlib import Path

import pytest

from pcc.frontends.c.c_abi_layout import builtin_integer_is_unsigned
from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp

ROOT = Path(__file__).resolve().parents[2]
TRIPLES = ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
           "x86_64-pc-windows-msvc", "arm64-apple-darwin")
HEADER = "#include <type_traits>\n"


def parse(source, target=TRIPLES[0]):
    parser = CppParser(target_triple=target)
    parser.parse(preprocess_cpp(source, target_triple=target, source_name="original.cpp"))
    return parser


def test_exact_explicit_specialization_wins_before_partial_ambiguity():
    p = parse("""
template<class T,class U> struct S {using type=int;};
template<class T> struct S<T,int> {using type=long;};
template<class U> struct S<int,U> {using type=char;};
template<> struct S<int,int> {using type=short;};
using A=typename S<int,int>::type;
using B=typename S<long,int>::type;
using C=typename S<int,long>::type;
using D=typename S<long,long>::type;
""")
    assert [p.scope.names[n].dtype for n in "ABCD"] == ["short", "long", "char", "int"]
    # Original previously unsupported data-free explicit declaration.
    parse("template<class T>struct Box{};template<>struct Box<int>{};")


@pytest.mark.parametrize("source,code", (
    ("template<class T>struct Box{};template<>struct Box<int>{};template<>struct Box<int>{};",
     "cpp.redeclaration"),
    ("template<>struct Box<int>{};", "cpp.unsupported.class-templates"),
    ("template<>struct Box{};", "cpp.unsupported.class-templates"),
    ("template<class T>struct Box{};template<>struct Box<int>{int value;};",
     "cpp.unsupported.class-templates"),
    ("template<class T>struct Box{};template<>int f<int>(){return 42;}",
     "cpp.unsupported.templates"),
    ("template<class T,class U> struct S{};template<class T>struct S<T,int>{using type=long;};"
     "template<class U>struct S<int,U>{using type=char;};using A=typename S<int,int>::type;",
     "cpp.unsupported.class-templates"),
    ("template<class T>struct S{using type=int;};using A=typename S<int>::type;"
     "template<>struct S<int>{using type=long;};", "cpp.unsupported.class-templates"),
))
def test_explicit_specialization_admission_stays_closed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


TRAIT_QUERIES = """
using CharResult=typename std::conditional<std::is_unsigned<char>::value,unsigned int,int>::type;
using WcharResult=typename std::conditional<std::is_unsigned<wchar_t>::value,unsigned int,int>::type;
using Same=typename std::conditional<std::is_same<const int,int>::value,unsigned int,int>::type;
using Integral=typename std::conditional<std::is_integral<const unsigned long>::value,int,unsigned int>::type;
using NotIntegral=typename std::conditional<std::is_integral<int*>::value,unsigned int,int>::type;
using SamePointer=typename std::conditional<std::is_same<int*,int*>::value,int,unsigned int>::type;
using TrueBase=std::is_same<int,int>::type;
using UnsignedBool=typename std::conditional<std::is_unsigned<bool>::value,int,unsigned int>::type;
using SignedFloat=typename std::conditional<std::is_unsigned<double>::value,unsigned int,int>::type;
using V=std::integral_constant<int,42>::type;
"""


@pytest.mark.parametrize("target", TRIPLES)
def test_real_type_trait_identity_and_target_unsignedness(target):
    p = parse(HEADER + TRAIT_QUERIES, target)
    names = p.scope.names
    for name, dtype in (("CharResult", "char"), ("WcharResult", "wchar_t")):
        expected = "unsigned int" if builtin_integer_is_unsigned([dtype], target) else "int"
        assert names[name].dtype == expected
    assert all(names[n].dtype == "int" for n in ("Same", "Integral", "NotIntegral",
                                                "SamePointer", "UnsignedBool", "SignedFloat"))
    std = names["std"].namespace_scope.names
    assert names["TrueBase"].dtype is std["true_type"].dtype
    assert names["V"].dtype.template_origin is std["integral_constant"]


def test_owned_type_trait_constexpr_storage_and_native_object():
    from pcc.frontends.c.evaluator.c_evaluator import _compile_preprocessed_translation_unit_artifact
    source = HEADER + """
using Result=typename std::conditional<!std::is_same<int,long>::value,int,long>::type;
int main(){return std::is_same_v<Result,int> && std::is_trivially_copyable_v<int> &&
 std::is_integral_v<const unsigned long> && std::is_unsigned_v<bool> ?42:0;}
"""
    text = preprocess_cpp(source, target_triple=TRIPLES[0], source_name="original.cpp")
    ir = _compile_preprocessed_translation_unit_artifact("original.cpp", text, target_triple=TRIPLES[0])["ir_text"]
    assert "weak_odr constant i1" in ir
    assert "_ZNSt17integral_constantIbLb1EE5valueE" in ir
    assert "_ZSt9is_same_vIiiE" in ir
    # Real object emission, not an execution or cross-target external_odr claim.
    from pcc.backend.owned_object_emit import emit_owned_object
    assert emit_owned_object(ir, TRIPLES[0]).startswith(b"\x7fELF")


@pytest.mark.parametrize("source,code", (
    ("template<class T>struct S{using type=T;};template<class T>struct W{using type=S<T>::type;};",
     "cpp.template-member-not-type"),
    ("template<class T>class S{using type=T;};template<class T>struct W{using type=typename S<T>::type;};"
     "using X=typename W<int>::type;", "cpp.member-access"),
    ("template<class T>struct S{};template<class T>struct W{using type=typename S<T>::missing;};"
     "using X=typename W<int>::type;", "cpp.no-member"),
    ("template<int N>struct S{using type=int;};template<int N>struct W{using type=typename S<N+1>::type;};",
     "cpp.unsupported.class-templates"),
))
def test_dependent_alias_keeps_unowned_or_invalid_shapes_closed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


def test_original_numpy_longdouble_alias_both_type_branches():
    p = ROOT / "projects/numpy-2.4.4/numpy/_core/src/common/npstd.hpp"
    raw = p.read_text()
    start = raw.index("using LongDouble =")
    original = raw[start:raw.index(">::type;", start) + len(">::type;")]
    # Isolated exact alias declaration; actual NumPy headers/configuration
    # are still required for the full TU, not mocked as a successful build.
    for definition, expected in (("long double", "long double"), ("double", "void")):
        parser = parse(HEADER + "typedef " + definition + " npy_longdouble; namespace np{\n" + original + "\n}")
        assert parser.scope.names["np"].namespace_scope.names["LongDouble"].dtype == expected


@pytest.mark.parametrize("source", (
    "using X=long double; X object;",
    "typedef long double X; X f(X x){return x;}",
    "using X=long double; extern X f(); int main(){f();return 0;}",
))
def test_alias_does_not_admit_unsupported_extended_float_values(source):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == "cpp.unsupported.extended-float"


@pytest.mark.parametrize("target", TRIPLES)
def test_original_numpy_fixed_width_type_expressions(target):
    p = ROOT / "projects/numpy-2.4.4/numpy/_core/src/common/meta.hpp"
    raw = p.read_text()
    original = raw[raw.index("namespace details {"):raw.index("/// @} cpp_core_meta")]
    source = HEADER + """
#include <cstdint>
namespace np{namespace meta{
using std::uint8_t;using std::int8_t;using std::uint16_t;using std::int16_t;
using std::uint32_t;using std::int32_t;using std::uint64_t;using std::int64_t;
""" + original + """
}}
using S=typename np::meta::FixedWidth<int>::Type;
using U=typename np::meta::FixedWidth<unsigned>::Type;
using D=typename np::meta::FixedWidth<double>::Type;
using L=typename np::meta::FixedWidth<long long>::Type;
"""
    parser = parse(source, target)
    assert [parser.scope.names[n].dtype for n in "SUD"] == ["int", "unsigned int", "double"]
    fixed64 = parser.scope.names["std"].namespace_scope.names["int64_t"].dtype
    assert parser.scope.names["L"].dtype == fixed64
