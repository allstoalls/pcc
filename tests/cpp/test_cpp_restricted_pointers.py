"""GNU restricted pointers, C++17 [conv.qual] and Itanium ABI 5.1.5."""

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.types import (
    PointerType, composite_qualified_pointer, pointer_qualification_conversion,
    qualify_const, unqualified,
)
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TARGET


PROGRAM = """
int transfer(const int *from, int *to);
int transfer(const int *__restrict__ from, int *__restrict const to) {
    *to = *from + 2;
    return *to;
}
template<class T> struct Destination { T* __restrict__ value; };
template<class T> int read_value(const T* __restrict__ from) { return *from; }
int cpp_test_entry() {
    int restrict = 40;
    int result = 0;
    Destination<int> dest;
    dest.value = &result;
    if (transfer(&restrict, dest.value) != 42) return 1;
    return read_value(dest.value);
}
"""


def parse(source):
    parser = CppParser(target_triple=TARGET)
    parser.parse(source, "restrict.cpp")
    return parser.scope.names


def test_outer_qualification_belongs_to_the_parameter_object():
    symbols = parse(PROGRAM)
    functions = symbols["transfer"].overloads
    assert len(functions) == 1
    assert functions[0].c_name == "_Z8transferPKiPi"


def test_pointer_qualifications_are_preserved_in_the_c_ast():
    from pcc.frontends.c.ast import c_ast

    tree = CppParser(target_triple=TARGET).parse(
        "void f(const int *__restrict__ src, int * const __restrict dst) { *dst = *src; }"
    )
    function = next(item for item in tree.ext if isinstance(item, c_ast.FuncDef))
    src, dst = function.decl.type.args.params
    assert src.type.quals == ["restrict"]
    assert src.type.type.quals == ["const"]
    assert dst.type.quals == ["const", "restrict"]
    assert not dst.type.type.quals


def test_inner_restrict_keeps_the_overload_set_distinct():
    symbols = parse("void f(int *__restrict__ *p); void f(int **p);")
    assert {f.c_name for f in symbols["f"].overloads} == {"_Z1fPrPi", "_Z1fPPi"}


@pytest.mark.parametrize("qualifier", ["__restrict", "__restrict__", "__restrict__ __restrict"])
def test_inner_restrict_affects_identity_and_abi_substitutions(qualifier):
    names = parse(f"""
        using R = int * {qualifier};
        using CR = int * const {qualifier};
        void g(R, R*, R*, R*, int*, int*);
        void h(CR*, CR*, R*, R*);
        int f(R& x) {{ return *x; }}
    """)
    assert names["g"].overloads[0].c_name == "_Z1gPiPrS_S1_S1_S_S_"
    assert names["h"].overloads[0].c_name == "_Z1hPrKPiS1_PrS_S3_"
    assert names["f"].overloads[0].c_name == "_Z1fRrPi"
    plain = PointerType("int")
    restricted = names["R"].dtype
    both = names["CR"].dtype
    assert len({plain, qualify_const(plain), restricted, both}) == 4
    assert unqualified(restricted) == unqualified(both) == plain
    assert pointer_qualification_conversion(PointerType(plain), PointerType(restricted))
    assert not pointer_qualification_conversion(PointerType(restricted), PointerType(plain))
    assert not pointer_qualification_conversion(PointerType(both), PointerType(restricted))
    assert composite_qualified_pointer(
        PointerType(restricted), PointerType(qualify_const(plain))
    ) == PointerType(both)


def test_adding_deeper_restrict_needs_const_intermediate_pointers():
    names = parse("using R = int* __restrict;")
    before = PointerType(PointerType(PointerType("int")))
    unsafe = PointerType(PointerType(names["R"].dtype))
    safe = PointerType(qualify_const(PointerType(names["R"].dtype)))
    assert not pointer_qualification_conversion(before, unsafe)
    assert pointer_qualification_conversion(before, safe)
    assert composite_qualified_pointer(before, unsafe) == safe


@pytest.mark.parametrize("source", [
    "int f(int (*__restrict__ cb)(int)) { return cb(42); }",
    "int f(int __restrict__ x) { return x; }",
    "int f(int * __restrict__ x) { int **p = &x; return **p; }",
    "int f(int * const __restrict x) { x = nullptr; return 0; }",
    "int f(int *__restrict__ p) {return *p;} int f(int *p){return *p;}",
    "int f(int * volatile __restrict__ p) { return *p; }",
])
def test_invalid_or_unsupported_restrictions_still_fail(source):
    with pytest.raises(CppDiagnostic):
        parse(source)


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_source_group(legacy="cpp-darwin-native", name="cpp-darwin-owned")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_restricted_arguments_execute_on_darwin(tmp_path, monkeypatch):
    assert run_owned_cpp((("copy.cpp", PROGRAM),), tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_restricted_arguments_execute_on_the_reference(tmp_path):
    assert run_reference_cpp((("copy.cpp", PROGRAM),), tmp_path) == 42
