"""Preserve compound constraints; admit only the exact byte-sequence union."""
import hashlib
from pathlib import Path

import pytest

from pcc.frontends.go import GoDiagnostic, UnsupportedGo, compile_go
from pcc.frontends.go.syntax import GoParser


def test_bytealg_constraint_survives_parsing_and_checks_unused_declaration():
    source = (
        "package main\nfunc hashStr[T string | []byte](sep T) (uint32, uint32) {\n"
        " var h uint32; for i := 0; i < len(sep); i++ { h += uint32(sep[i]) }; return h, 1\n"
        "}\nfunc main() {}\n"
    )
    unit = GoParser().parse(source, "bytealg_shape.go")
    [(name, constraint)] = unit.functions[0].type_parameters
    assert name.text == "T"
    assert [(token.kind, token.text) for token in constraint.tokens] == [
        ("name", "string"), ("|", "|"), ("[", "["), ("]", "]"), ("name", "byte"),
    ]
    assert unit.functions[0].body
    # The abstract declaration is checked without claiming concrete slice
    # storage. Since it is unused, none of its abstract body reaches IR.
    text = str(compile_go(source, "bytealg_shape.go"))
    assert "hashStr" not in text and "generic_sequence_" not in text


def test_compound_constraint_is_shared_by_a_group_without_changing_named_constraints():
    source = "package main\nfunc F[A, B ~int | ~int64, C comparable]() {}\nfunc main() {}\n"
    unit = GoParser().parse(source, "sets.go")
    a, b, c = unit.functions[0].type_parameters
    assert a[1] is b[1]
    assert [token.text for token in a[1].tokens] == ["~", "int", "|", "~", "int64"]
    assert c[1].text == "comparable"


def test_missing_term_is_still_a_syntax_error():
    with pytest.raises(GoDiagnostic) as caught:
        GoParser().parse("package main;func F[T string | ](){};func main(){}", "invalid.go")
    assert not isinstance(caught.value, UnsupportedGo)


def _generic(original, body=""):
    return "package main;" + original + ";func main(){" + body + "}"


def test_exact_original_bytealg_selected_generic_bodies_and_string_instances():
    # Original whole-file identity and one contiguous selected-source region,
    # no rewrite of the four generic declarations. This is not package
    # acceptance: unsafe/CPU offsets and bodyless MakeNoZero are independent.
    fixture = Path(__file__).parent / "upstream/go1.27.3/src/internal/bytealg/bytealg.go"
    original = fixture.read_bytes()
    assert hashlib.sha256(original).hexdigest() == "909eb739257ce166c6bbb67358978d8c63461068ef2f717677189287406def6c"
    first = original.index(b"// primeRK is ")
    last = original.index(b"// MakeNoZero ")
    selected = original[first:last]
    assert selected.count(b"string | []byte") == 4
    # First no concrete instance: all abstract bodies and nested generic
    # calls must survive independent semantic and pointer-flow checking.
    prefix = b"package main\n" + selected
    abstract = str(compile_go((prefix + b"func main(){}\n").decode(), "bytealg_selected.go"))
    assert "generic_sequence_" not in abstract
    # Then ordinary string-specialized instances use the existing checked
    # string lowering rather than any new abstract or slice ABI.
    main = b'''
func main() {
    _ = IndexRabinKarp("abaab","ab")
    _ = LastIndexRabinKarp("abaab","ab")
}
'''
    text = str(compile_go((prefix + main).decode(), "bytealg_selected.go"))
    from pcc.frontends.go import function_symbol
    for name in ("hashStr", "hashStrRev", "IndexRabinKarp", "LastIndexRabinKarp"):
        assert function_symbol(name) + "_instance_" in text
    assert "generic_sequence_" not in text


@pytest.mark.parametrize("term", ("string|[]byte", "[]byte|string", "string|[]uint8", "[]uint8|string"))
def test_bounded_exact_union_string_calls_and_forwarding(term):
    declarations = ("type Alias = string;func F[T "+term+"](x T)byte{return x[0]};"
                    "func G[U "+term+"](x U)int{return len(x[:])+int(F(x))}")
    text = str(compile_go(_generic(declarations, 'var a Alias="x";_=G(a);_=F[string]("y")')))
    assert "generic_sequence_" not in text


@pytest.mark.parametrize("body, message", (
    ("return cap(x)", "cap"),
    ("x[0]=1;return 0", "addressable"),
    ("_=x[:1:2];return 0", "three-index"),
    ("_=x[true];return 0", "integer"),
    ("_=x[-1];return 0", "nonnegative"),
    ("_=x[1:0];return 0", "ascending order"),
    ("_=x==x;return 0", "constraint"),
    ("_=x+x;return 0", "constraint"),
))
def test_unused_abstract_body_cannot_relax_common_operations(body, message):
    with pytest.raises(GoDiagnostic, match=message) as caught:
        compile_go(_generic("func F[T string|[]byte](x T)int{"+body+"}"))
    assert not isinstance(caught.value, UnsupportedGo)


@pytest.mark.parametrize("declarations, body", (
    ("func F[T string|[]byte](x T)int{return len(x)}", "_=F(1)"),
    ("type Named string;func F[T string|[]byte](x T)int{return len(x)}", 'var n Named="x";_=F(n)'),
    ("func F[T string|[]byte](x T)int{return len(x)};func G[U any](x U)int{return F(x)}", ""),
    ("func F[T string|[]byte](x T)int{return len(x)};func G[U comparable](x U)int{return F(x)}", ""),
    ("type Fn[T string|[]byte] func()int;var f Fn[int]", ""),
))
def test_exact_union_membership_is_not_underlying_or_abstract_any(declarations, body):
    with pytest.raises(GoDiagnostic, match="does not satisfy") as caught:
        compile_go(_generic(declarations, body))
    assert not isinstance(caught.value, UnsupportedGo)


@pytest.mark.parametrize("term", ("string|[]int", "~string|[]byte", "string|[]byte|int", "interface{string|[]byte}"))
def test_other_type_sets_remain_explicitly_unowned(term):
    with pytest.raises(UnsupportedGo, match="general type-set resolution") as caught:
        compile_go(_generic("func F[T "+term+"](x T)T{return x}"))
    assert caught.value.code == "go.unsupported.generic-boundaries"


def test_concrete_slice_argument_does_not_manufacture_backing_storage():
    with pytest.raises(UnsupportedGo) as caught:
        compile_go(_generic("func F[T string|[]byte](x T)int{return len(x)}", "_=F[[]byte](nil)"))
    assert caught.value.code == "go.unsupported.slice-storage"
