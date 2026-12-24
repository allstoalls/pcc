"""Valid Rust that PCC does not implement is a located gap, not a syntax error.

Rust Reference: https://doc.rust-lang.org/reference/tokens.html
https://doc.rust-lang.org/reference/expressions/range-expr.html
https://doc.rust-lang.org/reference/items/type-aliases.html
https://doc.rust-lang.org/reference/statements.html#let-statements
https://doc.rust-lang.org/reference/attributes.html
"""
import pytest

from pcc.frontends.rust import RustError, compile_rust
from pcc.frontends.rust.syntax import Parser, lex
from scripts.ci_source_frontier_support import diagnostic_status

RANGE = "range expressions outside a for loop are not implemented"
FLOAT = "floating-point literals are not implemented"
LET = "struct, tuple struct and enum variant patterns in let statements are not implemented"
FIELD_ATTRIBUTE = "attributes on fields and enum variants are not implemented"
PATTERN = "range, named-field and rest patterns are not implemented"


def spelled(source):
    return [(token.text, token.kind) for token in lex(source)[:-1]]


@pytest.mark.parametrize("literal", [
    "0.5", "1.", "0.02", "1e3", "1E3", "1e-3", "2.5e+10", "12E+99_f64", "1f32", "1_000.25", "0.1f64", "1_f64", "3e_1",
])
def test_float_literal_is_one_token(literal):
    assert spelled(literal) == [(literal, "float")]
    assert spelled("(" + literal + ")")[1] == (literal, "float")


@pytest.mark.parametrize("source,expected", [
    ("1usize-1", ["1usize", "-", "1"]),
    ("0x1e-3", ["0x1e", "-", "3"]),
    ("0b1.max(2)", ["0b1", ".", "max", "(", "2", ")"]),
    ("1.max(2)", ["1", ".", "max", "(", "2", ")"]),
    ("0..5", ["0", "..", "5"]),
    ("0..=5", ["0", "..=", "5"]),
    ("pair.1.0", ["pair", ".", "1", ".", "0"]),
    ("pair.0.1.2", ["pair", ".", "0", ".", "1", ".", "2"]),
])
def test_integers_beside_float_spellings_stay_integers(source, expected):
    tokens = spelled(source)
    assert [text for text, _ in tokens] == expected
    assert "float" not in {kind for _, kind in tokens}


def test_nested_tuple_fields_still_compile():
    assert compile_rust("pub fn f(x:(u8,(u8,u8)))->u8{x.1.0}").ir_text


def test_tilde_is_a_token_for_macros_only():
    assert spelled("~x") == [("~", "punct"), ("x", "name")]
    assert compile_rust("macro_rules! m{(~ $e:expr)=>{$e};} pub fn f()->u32{m!(~ 3)}").ir_text


@pytest.mark.parametrize("source,location,message", [
    ("fn f<T:~const Clone>(x:T){}", "1:8", "const trait bounds are not implemented"),
    ("fn f<T>(x:T)where T:~const Clone{}", "1:21", "const trait bounds are not implemented"),
    ("trait A:~const B{}", "1:9", "lifetime, relaxed, higher-ranked and const supertraits are not implemented"),
    ("trait A:Add<Output=Self>{}", "1:19",
     "associated item constraints in this generic argument list are not implemented"),
    ("fn f()->f64{0.5}", "1:13", FLOAT),
    ("fn f()->f64{-1e-3}", "1:14", FLOAT),
    ("fn f(x:u8){match x{1.5=>{},_=>{}}}", "1:20", FLOAT),
    ("fn f(x:u8){match x{-1.5=>{},_=>{}}}", "1:21", FLOAT),
    ("fn f(){let r=0..3;}", "1:15", RANGE),
    ("fn f(k:u8)->bool{(4..=21).contains(&k)}", "1:20", RANGE),
    ("fn f(a:[u8;4]){let r=&a[1..];}", "1:26", RANGE),
    ("fn f(a:[u8;4]){let r=&a[..=2];}", "1:25", RANGE),
    ("fn g(x:u8){} fn f(){g(1..2)}", "1:24", RANGE),
    ("fn f(x:u8){match x{0..=3=>{},_=>{}}}", "1:21", PATTERN),
    ("type A=u32; fn f(){}", "1:1", "type alias items are not implemented"),
    ("pub type A<T>=B<T>;", "1:5", "type alias items are not implemented"),
    ("enum E{A(u8),B} fn f(e:E){let E::A(x)=e else{return;};}", "1:31", LET),
    ("struct P{a:u8} fn f(p:P){let P{a}=p;}", "1:30", LET),
    ("fn f(o:Option<u8>){let Some(x)=o else{return;};}", "1:24", LET),
    ("fn f(o:u8){let x=o else{return;};}", "1:20", "let-else statements are not implemented"),
    ("enum E{#[default] A,B}", "1:8", FIELD_ATTRIBUTE),
    ("enum E{A(#[allow(dead_code)] u8)}", "1:10", FIELD_ATTRIBUTE),
    ("struct S{#[allow(dead_code)] x:u8}", "1:10", FIELD_ATTRIBUTE),
    ("trait T{const N:usize;} struct S; impl T for S{const N:usize=S::M;}", "1:62",
     "associated constant initializers other than an integer literal are not implemented"),
])
def test_unimplemented_form_is_a_located_gap(source, location, message):
    with pytest.raises(RustError) as caught:
        Parser(source).parse()
    assert str(caught.value) == location + ": " + message
    assert diagnostic_status(caught.value) == "UNSUPPORTED"


def test_unary_tilde_is_a_source_error():
    with pytest.raises(RustError, match="^1:18: `~` cannot be used as a unary operator") as caught:
        Parser("fn f(x:u32)->u32{~x}").parse()
    assert diagnostic_status(caught.value) == "FAIL"


@pytest.mark.parametrize("source", [
    "pub fn f()->u32{let mut t=0;for i in 0..3{t=t+i;}t}",
    "pub fn f(n:u32)->u32{let mut t=0;for i in 1..=n-1{t=t+i;}t}",
])
def test_for_ranges_are_unaffected(source):
    assert compile_rust(source).ir_text
