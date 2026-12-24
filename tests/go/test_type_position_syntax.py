"""Types where a declaration, result, field, index or call operand may start one.

https://go.dev/ref/spec#Variable_declarations
https://go.dev/ref/spec#Function_types
https://go.dev/ref/spec#Composite_literals (parsing ambiguity in statement headers)
https://go.dev/ref/spec#Type_parameter_declarations (`[P *C]` ambiguity)
https://go.dev/ref/spec#Constant_declarations (implicit repetition)
"""
import pytest

from pcc.frontends.go import GoDiagnostic, UnsupportedGo, compile_go
from pcc.frontends.go.syntax import (
    ArraySyntax, ChannelSyntax, GoParser, MapSyntax, TypeInstantiationSyntax,
)


def parse(body):
    return GoParser().parse("package main\n" + body, "case.go")


def main_statement(statement):
    return parse("func main(){ " + statement + " }").functions[-1].body[0]


@pytest.mark.parametrize("spelling,node", [
    ("map[string]int", MapSyntax), ("chan int", ChannelSyntax), ("<-chan int", ChannelSyntax),
])
def test_variable_and_result_types_take_every_type_start(spelling, node):
    statement = main_statement("var x " + spelling)
    assert (statement.kind, type(statement.type), statement.exprs) == ("var", node, [])
    assert isinstance(parse("func f() " + spelling + " { return nil }").functions[0].result, node)


@pytest.mark.parametrize("source,code", [
    ("func main(){ var d map[string]int; _ = d }", "go.unsupported.map-storage"),
    ("func set() map[string]bool { return nil }\nfunc main(){}", "go.unsupported.map-storage"),
    ("func main(){ var c chan int; _ = c }", "go.unsupported.channel-storage"),
    ("func main(){ var f interface{}; _ = f.(func() int)() }", "go.unsupported.interface-types"),
    ("func main(){ var c chan func(); (<-c)() }", "go.unsupported.channel-storage"),
    ("type S[T *int | string, V int] struct{}\nfunc main(){}", "go.unsupported.generic-boundaries"),
    ("type S[T *struct{}] struct{}\nfunc main(){}", "go.unsupported.generic-boundaries"),
    ("type S[T *[]int] struct{}\nfunc main(){}", "go.unsupported.generic-boundaries"),
    ("type S[T *int,] struct{}\nfunc main(){}", "go.unsupported.generic-boundaries"),
])
def test_accepted_syntax_stops_at_its_declared_boundary(source, code):
    with pytest.raises(UnsupportedGo) as error:
        compile_go("package main\n" + source, "case.go")
    assert error.value.code == code


@pytest.mark.parametrize("header", ["if m[K{1}.a] == 0", "for i := m[K{1}.a]; i < 1; i++", "switch m[K{1}.a]"])
def test_brackets_admit_composite_literals_in_statement_headers(header):
    assert main_statement(header + " { }").kind == header.split()[0]


@pytest.mark.parametrize("header", ["if m[1]", "switch m[1]", "for m[1]"])
def test_index_in_a_statement_header_leaves_the_block_alone(header):
    assert main_statement(header + " { }").body == []


@pytest.mark.parametrize("literal,qualifier,name,arguments", [
    ("P[int]{}", None, "P", 1),
    ("P[map[string]int]{}", None, "P", 1),
    ("isync.HashTrieMap[any1, any2]{}", "isync", "HashTrieMap", 2),
])
def test_instantiated_type_heads_a_composite_literal(literal, qualifier, name, arguments):
    if "map" in literal:
        # Type arguments use signature types, whose map form is a declared gap.
        with pytest.raises(UnsupportedGo):
            main_statement("_ = " + literal)
        return
    value = main_statement("_ = &" + literal).exprs[0].args[0]
    assert (value.kind, type(value.value)) == ("composite", TypeInstantiationSyntax)
    assert (value.value.base.qualifier, value.value.base.token.text) == (qualifier, name)
    assert len(value.value.arguments) == arguments


@pytest.mark.parametrize("statement", ["_ = (P)[int]{}", "_ = f()[int]{}"])
def test_composite_literal_type_must_be_a_name(statement):
    with pytest.raises(GoDiagnostic, match="requires an unparenthesized type name"):
        main_statement(statement)


def test_instantiated_embedded_field_and_array_field_stay_distinct():
    shape = parse("type T struct { G[int]; q.H[int] `tag`; x [2]int; y []int }").types[0].type
    assert shape.embedded == [True, True, False, False]
    assert [name.text for name, _ in shape.fields] == ["G", "H", "x", "y"]
    assert isinstance(shape.fields[0][1], TypeInstantiationSyntax)
    assert isinstance(shape.fields[2][1], ArraySyntax)


@pytest.mark.parametrize("length", ["N * 2", "N * (1+1)", "N * M[0]"])
def test_product_array_length_is_not_a_type_parameter(length):
    declared = parse("type A [" + length + "]int").types[0]
    assert (declared.type_parameters, type(declared.type)) == ([], ArraySyntax)


def test_repeated_constant_specs_have_independent_expressions():
    first, second, third = parse("const ( A uint8 = 1 << iota; B; C )").constants
    assert [item.iota for item in (first, second, third)] == [0, 1, 2]
    assert first.type == second.type == third.type == "uint8"
    assert len({id(item.exprs[0]) for item in (first, second, third)}) == 3
    compile_go("package main\nconst ( A uint8 = 1 << iota; B; C )\n"
               'func main(){ if C != 4 { panic("iota") } }')


def test_long_constant_chain_does_not_use_the_python_stack():
    chain = " + ".join(['"a"'] * 5000)
    declaration = parse("const S = " + chain).constants[0]
    depth, node = 0, declaration.exprs[0]
    while node.kind == "binary":
        depth, node = depth + 1, node.args[0]
    assert depth == 4999
