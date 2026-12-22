"""Physical ABI owner tests, not class-expression admission or native evidence."""
import pytest
from pcc.frontends.cpp import CppParser, CppDiagnostic
from pcc.frontends.cpp.class_result_abi import classify_result, IndirectResult
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.c.ast import c_ast


def parsed(source, target='x86_64-unknown-linux-gnu'):
    parser=CppParser(target_triple=target)
    parser.parse(source)
    return parser, parser.scope.lookup('H').dtype


def test_user_copy_is_indirect_but_small_trivial_is_not():
    parser,dtype=parsed('struct H{int*p;H(const H&);};')
    assert classify_result(parser,dtype,None)=='indirect'
    parser,dtype=parsed('struct H{int*p;};')
    assert classify_result(parser,dtype,None)=='c-aggregate'


def test_projection_preserves_source_and_places_result_before_this():
    parser,dtype=parsed('struct H{int*p;H(const H&);};')
    symbol=Symbol('copy','function',None,dtype=dtype,parameters=('int',),c_name='_ZNK1H4copyEi')
    plan=IndirectResult(parser,symbol,None)
    this=parser._decl('object',plan.pointer_type,None)
    param=parser._decl('n','int',None)
    decl=plan.declaration(parser,[this,param],'result',None)
    assert [p.name for p in decl.type.args.params]==['result','object','n']
    assert symbol.dtype is dtype and symbol.parameters==('int',)
    assert decl.name==symbol.c_name
    destination=c_ast.FuncCall(c_ast.ID('destination',None),None,None)
    call=plan.call(destination,[c_ast.ID('object'),c_ast.ID('n')],None)
    assert call.args.exprs[0] is destination
    assert len(call.args.exprs)==3
    assert plan.return_after_construction('result',None).expr.name=='result'


@pytest.mark.parametrize('source',[
    'struct B{int n;};struct H:B{int*p;H(int*);};',
])
def test_unknown_shapes_rejected(source):
    parser,dtype=parsed(source)
    with pytest.raises(CppDiagnostic,match='class-value-abi'):
        classify_result(parser,dtype,None)


@pytest.mark.parametrize('source',[
    'struct H{int*p;H(const H&);~H();};',
    'struct H{int*p;~H();};',
    'struct H{int*p;H(const H&)=delete;};',
    'struct H{int*p;virtual int f();};',
    'struct Inner{int n;Inner();};struct H{Inner value;H(const H&);};',
    'struct Inner{int n;Inner(const Inner&);};struct H{Inner value;int k;};',
    'struct Inner{int n;~Inner();};struct H{Inner value;int k;};',
])
@pytest.mark.parametrize('target',['x86_64-unknown-linux-gnu','aarch64-unknown-linux-gnu','arm64-apple-darwin'])
def test_classes_that_are_not_trivial_for_calls_use_the_callers_storage(source,target):
    parser,dtype=parsed(source,target)
    assert classify_result(parser,dtype,None)=='indirect'


@pytest.mark.parametrize('source,code',[
    ('H f(){return H(1);}','cpp.unsupported.class-value-abi'),
    ('H f();int g(){H h=f();return h.n;}','cpp.unsupported.class-value-abi'),
    ('H f();',None),
    ('inline H f(){return H(1);}',None),
    ('static H f(){return H(1);}int g(){H h=f();return h.n;}',None),
    ('namespace{H f(){return H(1);}}int g(){H h=f();return h.n;}',None),
])
def test_external_functions_need_the_aarch64_result_register(source,code):
    source='struct H{int n;H(int x):n(x){}H(const H&h):n(h.n){}};'+source
    CppParser(target_triple='x86_64-unknown-linux-gnu').parse(source)
    for target in ('aarch64-unknown-linux-gnu','arm64-apple-darwin'):
        if code is None:
            CppParser(target_triple=target).parse(source)
            continue
        with pytest.raises(CppDiagnostic) as error:
            CppParser(target_triple=target).parse(source)
        assert error.value.code==code


def test_a_class_with_constructors_and_trivial_copies_is_a_c_aggregate():
    # Itanium ABI 3.1.1; Microsoft's ABI returns the same class through memory.
    source='struct H{int*p;H(int*);};'
    parser,dtype=parsed(source)
    assert classify_result(parser,dtype,None)=='c-aggregate'
    parser,dtype=parsed(source,'x86_64-pc-windows-msvc')
    with pytest.raises(CppDiagnostic,match='class-value-abi'):
        classify_result(parser,dtype,None)


def test_a_result_call_is_an_ordinary_call_beside_live_objects():
    from pcc.frontends.cpp.class_result_calls import CallResultPlan
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.types import PointerType
    parser,dtype=parsed('struct H{int*p;H(const H&);};')
    symbol=Symbol('make','function',None,dtype=dtype,parameters=('int',),c_name='_Z4makei')
    argument=c_ast.FuncCall(c_ast.ID('unknown'),None)
    plan=CallResultPlan(parser,symbol,[argument],None)
    destination=Expression(c_ast.ID('result'),PointerType(dtype))
    parser.lifetimes.frames=[[(object(),object(),None)]]
    call=plan.emit_into(parser,destination,None)
    assert call.name.name=='_Z4makei' and call.args.exprs==[destination.node,argument]
    with pytest.raises(CppDiagnostic,match='semantic parser context'):
        plan.emit_into(CppParser(target_triple='x86_64-unknown-linux-gnu'),destination,None)


def test_implicit_member_constructor_still_has_its_own_gate():
    with pytest.raises(CppDiagnostic, match='constructor-subobjects'):
        parsed('struct Inner{int n=1;};struct H{Inner value;H(const H&);};')


def test_call_preserves_qualified_source_type_separately_from_physical_storage():
    from pcc.frontends.cpp.class_result_calls import selected_call
    from pcc.frontends.cpp.types import ConstType
    parser,dtype=parsed('struct H{int*p;H(const H&);};')
    symbol=Symbol('make','function',None,dtype=ConstType(dtype),parameters=(),c_name='_Z4makev')
    expression=selected_call(parser,symbol,[],None)
    assert expression.dtype==ConstType(dtype)
    assert expression.node.abi.result_type is dtype
