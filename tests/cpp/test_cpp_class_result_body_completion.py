"""Exact AST completion obligations, supplementary to original-source ABI tests."""
import pytest
from pcc.frontends.c.ast import c_ast as C
from pcc.frontends.cpp.class_result_body import finish_body
from pcc.frontends.cpp import CppDiagnostic


def test_registered_return_can_precede_unreachable_lexical_cleanup():
    result=C.Return(C.ID('destination'))
    body=C.Compound([C.Compound([C.FuncCall(C.ID('construct'),None),result]),
                     C.FuncCall(C.ID('lexical_cleanup'),None)])
    finish_body(body,[result],None)


def test_two_branch_constructions_close_body():
    a=C.Return(C.ID('destination')); b=C.Return(C.ID('destination'))
    finish_body(C.Compound([C.If(C.ID('flag'),C.Compound([a]),C.Compound([b]))]),[a,b],None)


def test_registered_return_nested_in_statement_expression_still_rejects():
    result=C.Return(C.ID('destination'))
    body=C.Compound([C.StmtExpr(C.Compound([result]))])
    with pytest.raises(CppDiagnostic) as error:
        finish_body(body,[result],None)
    assert error.value.code=='cpp.unsupported.class-result-control-flow'


def test_physical_return_without_construction_is_not_completion():
    with pytest.raises(CppDiagnostic) as error:
        finish_body(C.Compound([C.Return(C.ID('destination'))]),[],None)
    assert error.value.code=='cpp.unsupported.class-result-construction'


def test_a_body_that_can_reach_its_end_traps_there():
    result=C.Return(C.ID('destination'))
    choice=C.If(C.ID('flag'),result,None)
    body=C.Compound([choice])
    finish_body(body,[result],None)
    assert body.block_items[0] is choice and body.block_items[1].name.name=='__builtin_trap'


def test_a_body_whose_paths_all_return_keeps_its_statements():
    result=C.Return(C.ID('destination'))
    body=C.Compound([result])
    finish_body(body,[result],None)
    assert body.block_items==[result]


def test_only_what_follows_the_last_label_proves_that_a_jump_reaches_no_end():
    result=C.Return(C.ID('destination'))
    for jump in (C.Goto('label'), C.Label('label',result)):
        body=C.Compound([jump,result])
        finish_body(body,[result],None)
        assert body.block_items==[jump,result]
    label=C.Label('label',C.EmptyStatement())
    body=C.Compound([result,label])
    finish_body(body,[result],None)
    assert body.block_items[:2]==[result,label] and len(body.block_items)==3  # The last statement is a trap.
