"""Exact ordinary lexical source and benign conditional proof controls."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_func_lexical_return as extract

PROOF = Path(extract.__file__).parent


def test_exact_lexical_source_projection():
    assert (PROOF/"func_lexical_return_source.py").read_text()==extract.translate()


def test_actual_supplied_lexical_premises_are_original():
    def declaration(module,name):
        return next(n for n in ast.parse((PROOF/(module+".py")).read_text()).body
                    if isinstance(n,ast.FunctionDef) and n.name==name)
    old=declaration("func_capture_reached_ownership","actual_prefix_ownership")
    new=declaration("func_lexical_return","actual_supplied_lexical_owned")
    assert len(old.args.args)==33
    assert ast.dump(old.args,include_attributes=False)==ast.dump(new.args,include_attributes=False)
    # The actual lexical witness must be constructed from the prior
    # source proof. No additional poststate or local-value assumption.
    calls=[n for n in ast.walk(new) if isinstance(n,ast.Call) and
           isinstance(n.func,ast.Name) and n.func.id=="actual_prefix_ownership"]
    assert len(calls)==1
    assert [a.id for a in calls[0].args]==[a.arg for a in old.args.args]


def test_actual_suffix_has_exactly_one_explicit_action():
    tree=ast.parse((PROOF/"func_lexical_return_source.py").read_text())
    suffix=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="func_return_suffix")
    applications=[n for n in ast.walk(suffix) if isinstance(n,ast.Call) and
                  isinstance(n.func,ast.Call) and isinstance(n.func.func,ast.Name) and
                  n.func.func.id=="tracking"]
    assert len(applications)==1
    assert ast.dump(applications[0],include_attributes=False)==ast.dump(
        ast.parse("tracking(m)(fn)",mode="eval").body,include_attributes=False)


def test_changed_ordinary_suffix_order_refused():
    # Syntax-only change. The selected no-self/no-temp guards are both
    # no-ops, but their actual source order is still locked.
    ctor=extract.capture.functions(ast.parse(extract.capture.FUNC.read_text()))["_func_new"]
    a,b=len(ctor.body)-4,len(ctor.body)-3
    assert isinstance(ctor.body[a],ast.If) and isinstance(ctor.body[b],ast.If)
    ctor.body[a],ctor.body[b]=ctor.body[b],ctor.body[a]
    with pytest.raises(ValueError,match="actual self/temporary guard, tracking call and return order"):
        extract.project_suffix(ctor)


@pytest.mark.parametrize("name,old,new",[
    ("capture_tail_locals_result",
     "Locals(At(tuple_,0),nonneg(0)))]", "Locals(At(tuple_,0),nonneg(1)))]"),
    ("ordinary_suffix_once",
     "Done(after,At(owner,0))]:", "Done(after,At(tuple_,0))]:"),
    ("conditional_same_owner",
     "action.after_model.owners(n.next),1]:", "action.after_model.owners(n.next),2]:"),
])
def test_false_lexical_theorem_rejected(tmp_path,name,old,new):
    # Only the logical theorem changes. No production/native source is
    # changed or executed. The exact altered declaration must be refused.
    source=(PROOF/"func_lexical_return.py").read_text()
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name==name)
    lines=source.splitlines(keepends=True)
    text="".join(lines[node.lineno-1:node.end_lineno])
    assert text.count(old)==1
    changed=tmp_path/"false_lexical_return.py"
    changed.write_text("".join(lines[:node.lineno-1])+text.replace(old,new)+"".join(lines[node.end_lineno:]))
    checker="""import sys
from pathlib import Path
from pcc.proof.session import CheckError, Session
try:
    Session()._check_source('<false ordinary lexical theorem>', 'pcc.proof.func_lexical_return',
                            Path(sys.argv[1]).read_text())
except CheckError as error:
    assert error.path=='<false ordinary lexical theorem>'
    assert int(sys.argv[2])<=error.line<=int(sys.argv[3])
    print('rejected the changed theorem')
else:
    raise AssertionError('false lexical theorem accepted')
"""
    result=subprocess.run([sys.executable,"-c",checker,str(changed),str(node.lineno),str(node.end_lineno)],
                            cwd=PROOF.parents[1],capture_output=True,text=True,timeout=600)
    assert (result.returncode,result.stdout,result.stderr)==(0,"rejected the changed theorem\n",""),(
        result.returncode,result.stdout,result.stderr)


def check_lexical_return_signature(directory):
    """Verify every explicit declaration in the newly imported lexical leaf.

    The original all-mode whole-group checker verifies the exact entire
    signature. Its caller also checks the prior reached-capture modules;
    these name checks make omissions of new source modules fail closed.
    """
    from tests.proof.closure_support import read_json

    accepted=read_json(directory/"verified-union.json")
    assert accepted["mode"]=="all"
    for module in ("func_lexical_return_source","func_lexical_return"):
        prefix="pcc.proof."+module+"."
        expected={k:set() for k in ("families","functions","constructors")}
        for node in ast.parse((PROOF/(module+".py")).read_text()).body:
            if isinstance(node,ast.FunctionDef):
                expected["functions"].add(prefix+node.name)
            elif isinstance(node,ast.ClassDef):
                kind=("families" if any(isinstance(base,ast.Name) and base.id=="Data"
                                       for base in node.bases) else "constructors")
                expected[kind].add(prefix+node.name)
        assert expected["functions"]
        for kind,names in expected.items():
            assert names<=set(accepted[kind]),(module,kind,names-set(accepted[kind]))
