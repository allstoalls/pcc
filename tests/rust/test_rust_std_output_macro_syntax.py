"""Original Rust std print macro source plans, not a proof of std I/O at run time."""
import pytest

from pcc.frontends.rust import CfgOptions, RustError, compile_rust
from pcc.frontends.rust.configuration import OwnedRustConfiguration
from pcc.frontends.rust.print_macros import StdOutputExpansion
from pcc.frontends.rust.syntax import Parser

TARGET = 'x86_64-unknown-linux-gnu'


@pytest.mark.parametrize('call,callee,pieces,captures', [
    ('println!()', '_print', ('\n',), ()),
    ('eprintln![]', '_eprint', ('\n',), ()),
    ('println!{"",}', '_print', ('\n',), ()),
    (r'println!("\u{e9}\0{{}}{{\n}} 😀")', '_print', ('é\0{}{\n} 😀\n',), ()),
    ('eprintln![r#"{{a}} {who}: {what}{who}"#,]', '_eprint', ('{a} ', ': ', '', '\n'), ('who','what','who')),
    ('println!("already LF\\n")', '_print', ('already LF\n\n',), ()),
    ('println!("{} {b}", 1, b = 2)', '_print', ('', ' ', '\n'), ()),
    ('println!("{0}{a}{1}{}{a}", 1, 2,)', '_print', ('', '', '', '', '', '\n'), ('a', 'a')),
])
def test_output_plan_is_source_bound_ordered_and_not_a_python_or_c_write(call, callee, pieces, captures):
    s = '// 😀\r\nfn f(){' + call + ';}'
    p = Parser(s, source_path='original.rs')
    fn, = p.parse()
    e, = p.macro_expansions
    assert isinstance(e,StdOutputExpansion)
    assert fn.body.children[0].children[0].value is e
    assert e.callee == ('std','io',callee)
    assert e.literal_pieces == pieces and e.captures == captures
    assert s[slice(*e.source_span)] == call
    assert e.token.source_path == 'original.rs' and e.token.line == 2
    assert e.value is None
    # Owned std output (pcc/frontends/rust/std_output.py): the plan lowers to
    # its writer; an uncaptured name is an ordinary unknown local.
    if captures:
        with pytest.raises(RustError,match='unknown local'):
            compile_rust(s)
    else:
        assert '__pcc_rust_std_write_all' in compile_rust(s).ir_text


@pytest.mark.parametrize('call,message', [
    ('println!x', 'expected delimited input'),
    ('println!(42)', 'format string literal'),
    ('eprintln!(env!("FOO"))', 'format strings produced by other macros'),
    ('println!("}")', 'unmatched'),
    ('println!("{")', 'string was terminated'),
    ('println!("{}")', '1 positional argument in format string, but there are no arguments'),
    ('println!("{} {}", 1)', '2 positional arguments in format string, but there is 1 argument'),
    ('println!("{:04}", 7)', 'format specifications'),
    ('println!("{:?}", 7)', 'format specifications'),
    ('println!("{4}")', 'invalid reference to positional argument 4'),
    ('println!("{a.x}")', 'expected `}`, found `.`'),
    ('println!(r"{_}")', 'no argument named `_`'),
    ('println!("", 123)', 'argument never used'),
    ('println!("{a}", a=42, b=1)', 'named argument never used'),
    ('println!("{a}{}", a=42, 1)', 'positional arguments cannot follow named'),
    ('println!("{}" 1)', 'expected'),
    ('println!("x"]', "expected"),
])
def test_invalid_or_unimplemented_input_never_returns_a_false_literal(call,message):
    with pytest.raises(RustError,match=message):
        Parser('fn f(){'+call+';}').parse()


@pytest.mark.parametrize('s,message', [
    ('#![no_std] fn f(){println!("x");}', 'cannot find macro `println` in this scope'),
    ('use m::other as println; fn f(){println!("x");}', 'same-name import'),
    ('fn f(){eprintln!("x");} use m::eprintln;', 'same-name import'),
    ('fn f(){println!();} use m::*;', 'glob import'),
    ('fn f(){use m::println; println!();}', 'block-scoped use'),
])
def test_no_pretense_of_a_prelude_if_the_source_could_shadow_it(s,message):
    with pytest.raises(RustError,match=message):
        Parser(s).parse()


def test_a_macro_rules_println_in_textual_scope_shadows_the_std_macro():
    # rustc: a textual macro_rules! shadows the std prelude's println!.
    parser = Parser('macro_rules! println { () => (()) } fn f(){println!();}')
    parser.parse()
    assert [item.name for item in parser.macro_expansions] == ['println']
    assert type(parser.macro_expansions[0]).__name__ == 'MacroRulesExpansion'


@pytest.mark.parametrize('s', [
    'fn unused<T>(){ println!("x"); } fn f(){}',
    'fn f(){ if false { println!("would not execute"); } }',
    'mod nested { fn unused(){eprintln!("x");} } fn f(){}',
])
def test_std_output_in_an_unused_generic_a_dead_branch_or_an_inline_module_is_checked_and_compiles(s):
    compile_rust(s)


@pytest.mark.parametrize('s', [
    "fn unused<T>(){ let c='c'; println!(\"{c}\"); } fn f(){}",
    "fn f(){ if false { let c=1.5f64; println!(\"{c}\"); } }",
    "mod nested { fn unused(){ let c=(1u32,2u32); eprintln!(\"{c}\"); } } fn f(){}",
])
def test_unimplemented_display_types_are_rejected_even_where_unreachable(s):
    with pytest.raises(RustError):
        compile_rust(s)


def test_inactive_cfg_does_not_expand_or_call_unavailable_io():
    cfg = CfgOptions()
    s=('pub fn f()->u64{ #[cfg(any())] println!(not_a_format_literal); 42 } '
       '#[cfg(any())] pub fn gone(){eprintln!("x");}')
    p=Parser(s,configuration=OwnedRustConfiguration(TARGET,2021,cfg))
    p.parse()
    assert not p.macro_expansions
    assert compile_rust(s,cfg=cfg).emit_object().startswith(b'\x7fELF')


def test_a_separate_modules_alias_does_not_shadow_the_macro():
    p=Parser('mod a { use m::x as println; } mod b { fn f(){println!("yes");} }')
    p.parse()
    e,=p.macro_expansions
    assert e.literal_pieces == ('yes\n',)


