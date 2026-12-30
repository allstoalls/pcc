"""Source identity and benign formal controls for the selected full header."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_full_func_header_alloc as extract

PROOF=Path(extract.__file__).parent


def test_actual_numeric_allocation_projection():
    assert (PROOF/"full_func_header_alloc_source.py").read_text()==extract.translate()


def test_prior_projected_allocator_correspondence_and_symbols():
    prior=(PROOF/"fixed_func_alloc_source.py").read_text()
    full=(PROOF/"full_func_header_alloc_source.py").read_text()
    old_doc=ast.get_docstring(ast.parse(prior)); new_doc=ast.get_docstring(ast.parse(full))
    assert [s for s in old_doc.splitlines() if s.startswith("Global(")]==[s for s in new_doc.splitlines() if s.startswith("Global(")]
    definition=next(n for n in ast.parse(full).body if isinstance(n,ast.FunctionDef) and n.name==extract.ALLOC_NAME)
    # Exactly the generated occurrence of the one selected source header
    # write is represented numerically, not other source effects.
    assert extract.translated_projection(prior,definition,12)==1
    assert [s for s in new_doc.splitlines() if s.startswith("Semantic object-header ")]==[
        "Semantic object-header b0: PY_FLAG_IMMORTAL = 1",
        "Semantic object-header b1: PY_FLAG_GC_TRACKED = 2",
        "Semantic object-header b2: PY_FLAG_GC_DEALLOCATING = 524288"]


def test_original_allocates_premises_preserved():
    prior=ast.parse((PROOF/"fixed_func_alloc.py").read_text())
    new=ast.parse((PROOF/"full_func_header_alloc.py").read_text())
    args=next(n.args for n in prior.body if isinstance(n,ast.FunctionDef) and n.name=="allocates")
    assert len(args.args)==11
    for name in ("full_allocates","actual_full_allocation_pair"):
        candidate=next(n.args for n in new.body if isinstance(n,ast.FunctionDef) and n.name==name)
        assert ast.dump(candidate,include_attributes=False)==ast.dump(args,include_attributes=False)


@pytest.mark.parametrize("path,keyword,fn,old,new,pattern",[
    (extract.OBJECTS,"objects","pcc_gc_alloc","store_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET, flags)","store_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET, flags + 0)", "actual initialized full flag dataflow/store"),
    (extract.FUNC,"func","_func_new","fn = pcc_gc_alloc(96, PY_TYPE_FUNC, 0)","fn = pcc_gc_alloc(96, PY_TYPE_FUNC, 0 + 0)", "FUNC size/type/flags"),
])
def test_source_only_equivalent_syntax_identity(tmp_path,path,keyword,fn,old,new,pattern):
    # Harmless equivalent syntax in a private source fixture; no actual
    # runtime code edited or executed.
    source=path.read_text()
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name==fn)
    lines=source.splitlines(keepends=True)
    text="".join(lines[node.lineno-1:node.end_lineno])
    assert text.count(old)==1
    changed=tmp_path/"source.py"
    changed.write_text("".join(lines[:node.lineno-1])+text.replace(old,new)+"".join(lines[node.end_lineno:]))
    with pytest.raises(ValueError,match=pattern):
        extract.translate(**{keyword:changed})


@pytest.mark.parametrize("name,old,new",[
    ("projection_zero", "Eq[project_header(0),disabled()]", "Eq[project_header(0),Bits(False,True,False,False,False,False,False)]"),
    ("full_allocates", "Done(full_headed(n),At(n.next,0))]:", "Done(headed(n),At(n.next,0))]:"),
    ("full_initialized_word", "Count(nonneg(0))]:", "Count(nonneg(1))]:"),
    ("full_nonheader", "cell(headed(n),At(b,o),0)]:", "Count(nonneg(0))]:"),
])
def test_false_full_header_theorem_rejected(tmp_path,name,old,new):
    # Change only a named formal proposition, preserving its proof body.
    source=(PROOF/"full_func_header_alloc.py").read_text()
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name==name)
    lines=source.splitlines(keepends=True)
    text="".join(lines[node.lineno-1:node.end_lineno])
    assert text.count(old)==1
    changed=tmp_path/"false_header.py"
    changed.write_text("".join(lines[:node.lineno-1])+text.replace(old,new)+"".join(lines[node.end_lineno:]))
    checker="""import sys
from pathlib import Path
from pcc.proof.session import CheckError, Session
try:
    Session()._check_source('<false ordinary full header theorem>', 'pcc.proof.full_func_header_alloc',Path(sys.argv[1]).read_text())
except CheckError as error:
    assert error.path=='<false ordinary full header theorem>'
    assert int(sys.argv[2])<=error.line<=int(sys.argv[3])
    print('rejected the changed theorem')
else:
    raise AssertionError('false ordinary full header theorem accepted')
"""
    result=subprocess.run([sys.executable,"-c",checker,str(changed),str(node.lineno),str(node.end_lineno)],
                          cwd=PROOF.parents[1],capture_output=True,text=True,timeout=600)
    assert (result.returncode,result.stdout,result.stderr)==(0,"rejected the changed theorem\n",""),(
        result.returncode,result.stdout,result.stderr)
