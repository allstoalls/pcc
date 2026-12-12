"""The question-mark operator: finite same-residual owned Option/Result.

Rust Reference:
https://doc.rust-lang.org/reference/expressions/operator-expr.html#the-question-mark-operator
https://doc.rust-lang.org/reference/expressions.html#expression-precedence
The operator binds like field, call and index continuations and before any
unary operator. Its meaning needs core Try implementors (Result, Option) and
From conversion on the early return. PCC owns finite Option and same-error
Result propagation only; trait-based conversion and borrowed residuals remain
explicit semantic gaps. The unchanged fallible-streaming-iterator default
method `next` is the first project input that needed the syntax.
"""
from pathlib import Path
import re

import pytest

from pcc.frontends.rust import RustError, compile_rust
from pcc.frontends.rust.syntax import Parser
from tests.rust.certification_support import actual_check_prerequisite, certify_source

GAP = "the ? operator requires canonical owned Option or Result"
SHAPES = (
    ('fn f(){g()?;}', 'block(discard(try(call(name))))'),
    ('fn f(){-g()?;}', 'block(discard(unary(try(call(name)))))'),
    ('fn f(){&g()?;}', 'block(discard(borrow(try(call(name)))))'),
    ('fn f(){x.m()?.n()?;}', 'block(discard(try(call(field(try(call(field(name))))))))'),
    ('fn f(){g()? + 1;}', 'block(discard(binary(try(call(name)),integer)))'),
    ('fn f(){g()??;}', 'block(discard(try(try(call(name)))))'),
    ('fn f(){a[g()?];}', 'block(discard(index(name,try(call(name)))))'),
)
# Valid Rust: preserve each unchanged reference input; finite cases now lower.
VALID = (
    ('result-early-return', 'fn g()->Result<u64,u8>{Ok(1)}pub fn f()->Result<u64,u8>{let x=g()?;Ok(x+1)}'),
    ('option-early-return', 'fn g()->Option<u64>{Some(1)}pub fn f()->Option<u64>{Some(g()?+1)}'),
    ('option-none-wider-output', 'fn g()->Option<u8>{None}pub fn f()->Option<u64>{let _=g()?;Some(42)}'),
    ('result-error-propagation', 'fn g()->Result<u64,u8>{Err(7)}pub fn f()->Result<u32,u8>{let _=g()?;Ok(42)}'),
    ('result-error-conversion', 'fn g()->Result<u64,u8>{Err(7)}pub fn f()->Result<u64,u64>{Ok(g()?)}'),
    ('borrowed-success-through-try', 'fn g(x:&u64)->Result<Option<&u64>,u8>{Ok(Some(x))}pub fn f(x:&u64)->Result<u64,u8>{match g(x)?{Some(r)=>Ok(*r),None=>Ok(0)}}'),
    ('default-method-shape',
     'pub trait It{type Item;type Error;fn advance(&mut self)->Result<(),Self::Error>;'
     'fn get(&self)->Option<&Self::Item>;'
     'fn next(&mut self)->Result<Option<&Self::Item>,Self::Error>{self.advance()?;Ok((*self).get())}}'),
)
# Invalid Rust: a non-Try operand. rustc rejects it (E0277); so does PCC.
INVALID = (
    ('integer-operand', 'fn g()->u64{1}pub fn f()->u64{g()?}', GAP, 'E0277'),
    ('local-enum-operand', 'enum R{A(u64)}fn g()->R{R::A(1)}pub fn f()->u64{g()?;1}', GAP, 'E0277'),
    ('wrong-return-kind', 'pub fn f()->u64{Some(1u64)?}', 'same canonical Option/Result', 'E0277'),
    ('option-into-result', 'pub fn f()->Result<u64,u8>{Ok(Some(1u64)?)}', 'same canonical Option/Result', 'E0277'),
    ('borrowed-escape', "pub fn bad()->Option<&'static u64>{let x=1;let r=Some(&x)?;Some(r)}",
     'cannot return a reference', 'E0515'),
)


def shape(expr):
    children = [child for child in (expr.children or []) if hasattr(child, 'kind')]
    return expr.kind + ('(' + ','.join(shape(child) for child in children) + ')' if children else '')


@pytest.mark.parametrize('source,expected', SHAPES, ids=[row[1] for row in SHAPES])
def test_question_mark_is_a_postfix_operator(source, expected):
    assert shape(Parser(source).parse()[0].body) == expected


def test_original_default_method_line_is_unchanged():
    root = Path(__file__).resolve().parents[2]
    lines = (root / 'projects/fallible-streaming-iterator-0.1.9/src/lib.rs').read_text().splitlines()
    assert lines[51] == '        self.advance()?;'


@pytest.mark.parametrize('name,text,message,code', INVALID, ids=[row[0] for row in INVALID])
def test_question_mark_stays_an_explicit_semantic_gap(name, text, message, code, monkeypatch):
    from pcc.frontends.rust.lowering import Lowerer
    monkeypatch.setattr(Lowerer, 'lower', lambda *a: pytest.fail('try operator reached IR'))
    with pytest.raises(RustError, match=re.escape(message)):
        compile_rust(text, experimental_rustc_checked=True)


@pytest.mark.integration
@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=actual_check_prerequisite())
def test_actual_rustc_accepts_question_mark_originals_with_explicit_owned_gap(tmp_path):
    for name, text in VALID:
        checked = certify_source(text, tmp_path / name)
        if name == "result-error-conversion":
            with pytest.raises(RustError, match="From conversion is unsupported"):
                checked.compile_owned()
        else:
            assert checked.compile_owned().emit_object().startswith(b'\x7fELF')


@pytest.mark.integration
@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=actual_check_prerequisite())
def test_actual_rustc_rejects_non_try_question_mark_operands(tmp_path, monkeypatch):
    from tests.rust import test_rust_supertraits as oracle
    monkeypatch.setattr(oracle, 'INVALID', INVALID)
    oracle.test_genuine_rustc_rejects_the_same_invalid_obligations(tmp_path, monkeypatch)



@pytest.mark.parametrize("source", [
    "fn source()->Option<i64>{Some(42)} fn f()->Option<i64>{Some(source()?)}",
    "fn source()->Option<u64>{None} fn f()->Option<i32>{let _=source()?;Some(42)}",
    "fn source()->Result<u64,u8>{Err(7u8)} fn f()->Result<i32,u8>{let _=source()?;Ok(42)}",
    "fn source()->Result<(),u8>{Ok(())} fn f()->Result<i32,u8>{source()?;Ok(42)}",
    "fn source()->Result<i32,()>{Err(())} fn f()->Result<u64,()>{let _=source()?;Ok(42)}",
    "fn source()->Option<Option<u64>>{Some(Some(42))} fn f()->Option<u64>{Some(source()??)}",
    "fn f(x:Option<i64>)->Option<i64>{Some(x?+x?)}",
    "fn f(x:Option<i64>)->Option<i64>{Some(x?)} fn g()->Option<i64>{f(None)}",
    "fn same<T,E>(r:Result<T,E>)->Result<T,E>{Ok(r?)} fn f()->Result<i32,u8>{same(Err::<i32,u8>(7u8))}",
    "struct Error{x:i64,y:i32} fn same<T,E>(r:Result<T,E>)->Result<T,E>{Ok(r?)} fn f()->Result<i32,Error>{same(Err::<i32,Error>(Error{x:42,y:7}))}",
])
def test_owned_question_mark_result_layout_and_active_payload(source):
    result=compile_rust(source)
    assert "try.return" in result.ir_text and "try.output" in result.ir_text
    assert result.emit_object().startswith(b'\x7fELF')


def blocks_of(ir,name):
    # One function body only; labels are emitted on their own line.
    function=next(part for part in ir.split("define ") if ("@"+name+"(") in part)
    result={}
    current=None
    for line in function.splitlines():
        if line.endswith(":"):
            current=line[:-1]
            result[current]=[]
        elif current is not None:
            result[current].append(line)
    return result


def test_owned_question_mark_evaluates_each_operand_once_in_order():
    result=compile_rust("""
      fn first()->Result<i64,u8>{Ok(7)}
      fn second()->Result<i64,u8>{Err(9u8)}
      fn f()->Result<i64,u8>{Ok(first()?+second()?)}
    """)
    blocks=blocks_of(result.ir_text,result.symbols["f"])
    locations={}
    for name in ("first","second"):
        key="@"+result.symbols[name]
        calls=[block for block,lines in blocks.items() for line in lines if " call " in line and key in line]
        assert len(calls)==1
        locations[name]=calls[0]
    assert locations["first"]=="entry"
    assert locations["second"].startswith("try.output")
    for block,lines in blocks.items():
        if block.startswith("try.return"):
            text="\n".join(lines)
            assert " call " not in text and "ret " in text
            assert "store i64 1" in text
            assert "extractvalue" in text  # active Err payload only


def test_owned_question_mark_retires_array_iterator_on_residual_only():
    result=compile_rust("""
      fn step(v:i32)->Result<i32,u8>{if v==2{Err(9u8)}else{Ok(v)}}
      fn f()->Result<i32,u8>{
         let mut total=0;
         for v in [1,2,3]{total=total+step(v)?;}
         Ok(total)
      }
    """)
    blocks=blocks_of(result.ir_text,result.symbols["f"])
    residual=next("\n".join(lines) for block,lines in blocks.items() if block.startswith("try.return"))
    success=next("\n".join(lines) for block,lines in blocks.items() if block.startswith("try.output"))
    assert "store i64 3, ptr %for.cursor" in residual
    assert residual.index("store i64 3, ptr %for.cursor")<residual.index("ret ")
    assert "store i64 3, ptr %for.cursor" not in success
    assert result.emit_object().startswith(b'\x7fELF')


def test_owned_question_mark_consumes_noncopy_enum():
    with pytest.raises(RustError,match="moved"):
        compile_rust("struct D{x:i64} fn f(v:Result<i64,D>)->Result<i64,D>{let x=v?;let again=v;Ok(x)}")
    result=compile_rust("struct D{x:i64} fn f(v:Result<i64,D>)->Result<i64,D>{let x=v?;Ok(x)}")
    assert result.emit_object().startswith(b'\x7fELF')


@pytest.mark.parametrize("source,message", [
    ("fn a()->Result<i64,u8>{Err(1u8)} fn f()->Result<i64,u64>{Ok(a()?)}","From conversion is unsupported"),
    ("fn a()->Option<i64>{None} fn f()->Result<i64,u8>{Ok(a()?)}","same canonical Option/Result"),
    ("fn a()->Result<i64,u8>{Ok(1)} fn f()->Option<i64>{Some(a()?)}","same canonical Option/Result"),
    ("fn f()->i64{Some(42i64)?}","same canonical Option/Result"),
    ("fn f()->Result<(),u64>{Ok(())?;Ok(())}","error types must be determined"),
    ("fn f()->Result<i64,u64>{Err(7)?}","error types must be determined"),
    ("struct A{x:u64} struct B{x:u64} fn a()->Result<i64,A>{Err(A{x:1})} fn f()->Result<i64,B>{Ok(a()?)}","From conversion is unsupported"),
    ("fn f<T,E,F>(x:Result<T,E>)->Result<T,F>{Ok(x?)}","From conversion is unsupported"),
    ("fn f(x:Option<&mut i64>)->Option<i64>{Some(*x?)}","single shared success region"),
    ("enum Result<T,E>{Ok(T),Err(E)} fn f(x:Result<i64,u8>)->Result<i64,u8>{Result::Ok(x?)}",GAP),
])
def test_owned_question_mark_unsupported_conversions_and_borrows_fail_closed(source,message):
    with pytest.raises(RustError,match=re.escape(message)):
        compile_rust(source)


def test_owned_question_mark_arm64_cross_emits_same_error_layout():
    source="fn g()->Result<u64,u8>{Err(9u8)} fn f()->Result<i32,u8>{let _=g()?;Ok(42)}"
    result=compile_rust(source,target_triple="aarch64-apple-darwin")
    assert result.emit_object().startswith(b'\xcf\xfa\xed\xfe')



def test_owned_question_mark_exact_target_layout_and_none_has_no_payload():
    result=compile_rust("""
      fn wide()->Result<(u64,u64),u8>{Err(7u8)}
      fn narrow()->Result<u8,u8>{let _=wide()?;Ok(42u8)}
      fn option()->Option<(u64,u64)>{None}
      fn flag()->Option<bool>{let _=option()?;Some(true)}
    """)
    for name,tag,extract in (("narrow",1,True),("flag",0,False)):
        target=result.module.globals[result.symbols[name]].function_type.return_type
        block=next(lines for label,lines in blocks_of(result.ir_text,result.symbols[name]).items()
                   if label.startswith("try.return"))
        text="\n".join(block)
        assert ("ret "+str(target)+" ") in text
        assert ("store i64 "+str(tag)) in text
        assert ("extractvalue" in text) == extract


def test_owned_question_mark_argument_evaluation_and_nested_iterator_cleanup():
    result=compile_rust("""
      fn first()->i32{1}
      fn middle()->Result<i32,u8>{Err(9u8)}
      fn last()->i32{3}
      fn combine(a:i32,b:i32,c:i32)->i32{a+b+c}
      fn f()->Result<i32,u8>{Ok(combine(first(),middle()?,last()))}
      fn nested()->Result<i32,u8>{
        for a in [1,2]{for b in [3,4,5]{let _=middle()?;}}
        Ok(42)
      }
    """)
    blocks=blocks_of(result.ir_text,result.symbols["f"])
    entry="\n".join(blocks["entry"])
    success=next("\n".join(lines) for block,lines in blocks.items() if block.startswith("try.output"))
    failure=next("\n".join(lines) for block,lines in blocks.items() if block.startswith("try.return"))
    assert entry.index("@"+result.symbols["first"])<entry.index("@"+result.symbols["middle"])
    assert "@"+result.symbols["last"] not in entry and " call " not in failure
    assert success.index("@"+result.symbols["last"])<success.index("@"+result.symbols["combine"])
    residual=next("\n".join(lines) for label,lines in blocks_of(result.ir_text,result.symbols["nested"]).items()
                  if label.startswith("try.return"))
    assert residual.index("store i64 3, ptr %for.cursor")<residual.index("store i64 2, ptr %for.cursor")<residual.index("ret ")
    assert result.emit_object().startswith(b'\x7fELF')


def test_owned_question_mark_in_lazy_rhs_and_reference_bearing_function():
    result=compile_rust("""
      fn source()->Result<bool,u8>{Err(9u8)}
      fn f(out:&mut i64, value:Result<i64,u8>)->Result<i64,u8>{
        let x=value?; *out=x; Ok(x)
      }
      fn lazy()->Result<bool,u8>{Ok(false && source()?)}
    """)
    blocks=blocks_of(result.ir_text,result.symbols["lazy"])
    calls=[label for label,lines in blocks.items() for line in lines
           if " call " in line and "@"+result.symbols["source"] in line]
    assert len(calls)==1 and calls[0].startswith("bool.rhs")
    assert result.emit_object().startswith(b'\x7fELF')
