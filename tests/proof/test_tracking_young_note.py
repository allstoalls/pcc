"""Source binding and benign logical controls for the ordinary count/log cut."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_tracking_young_note as extract

PROOF = Path(extract.__file__).parent


def test_actual_young_note_projection():
    assert (PROOF/"tracking_young_note_source.py").read_text()==extract.translate()


def test_prior_count_map_and_actual_appended_symbols():
    old=ast.get_docstring(ast.parse(extract.COUNT_SOURCE.read_text()))
    new=ast.get_docstring(ast.parse((PROOF/"tracking_young_note_source.py").read_text()))
    assert [line for line in new.splitlines() if line.startswith("Global(")]==[
        line for line in old.splitlines() if line.startswith("Global(")]+[
        "Global(23) is pcc_tls_young_log_chunk.","Global(24) is pcc_gc_tracking_young_bit."]


def test_actual_consecutive_source_uses_existing_count_definition():
    tree=ast.parse((PROOF/"tracking_young_note_source.py").read_text())
    assert sum(isinstance(s,ast.ImportFrom) and s.module=="pcc.proof.tracking_count_note_source" and
               [a.name for a in s.names]==["tracked_count_note"] for s in tree.body)==1
    assert all(not isinstance(s,ast.FunctionDef) or s.name!="tracked_count_note" for s in tree.body)
    suffix=next(s for s in tree.body if isinstance(s,ast.FunctionDef) and s.name=="ordinary_count_log_suffix")
    calls=[s.func.id for s in ast.walk(suffix) if isinstance(s,ast.Call) and isinstance(s.func, ast.Name)]
    assert calls.count("tracked_count_note")==calls.count("young_log_note")==calls.count("load_number")==1


@pytest.mark.parametrize("old,new,pattern",[
    ("store_i64(chunk, _YOUNG_CHUNK_USED, used + 1)",
     "store_i64(chunk, _YOUNG_CHUNK_USED, used + (1 + 0))", "actual selected in-room candidate/store/count order"),
    ("if atomic_load_i32(global_addr(\"pcc_gc_tracking_young_bit\"), 0, \"acquire\") != 0:\n                _young_log_note(obj)",
     "if atomic_load_i32(global_addr(\"pcc_gc_tracking_young_bit\"), 0, \"acquire\") != (0 + 0):\n                _young_log_note(obj)",
     "actual selected consecutive count/query/append source cut"),
])
def test_source_only_equivalent_syntax_identity(tmp_path,old,new,pattern):
    source=extract.TRACKING.read_text()
    # The first pattern can occur in another helper. Change only the
    # exact selected AST function in a harmless isolated text fixture.
    name=extract.LOG if old.startswith("store_i64") else extract.count.CALLER
    target=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name==name)
    lines=source.splitlines(keepends=True)
    inside="".join(lines[target.lineno-1:target.end_lineno])
    assert inside.count(old)==1
    changed=tmp_path/"tracking.py"
    changed.write_text("".join(lines[:target.lineno-1])+inside.replace(old,new)+"".join(lines[target.end_lineno:]))
    with pytest.raises(ValueError,match=pattern):
        extract.translate(tracking=changed)


@pytest.mark.parametrize("name,old,new",[
    ("appended_candidate", "Link(At(owner,0))]:", "Link(At(owner+1,0))]:"),
    ("appended_used", "Count(nonneg(k)+nonneg(1))]:", "Count(nonneg(k)+nonneg(2))]:"),
    ("preserves_earlier", "cell(m,At(chunk,candidate_offset(j)),0)]:", "Link(At(owner,0))]:"),
    ("actual_count_log_suffix", "Done(combined(m,d,chunk,k,owner),Tt())]:", "Done(noted(m,d),Tt())]:"),
    ("combined_local_count", "Count(nonneg(d)+nonneg(1))]:", "Count(nonneg(d)+nonneg(2))]:"),
])
def test_false_young_candidate_theorem_rejected(tmp_path,name,old,new):
    # False *formal proposition* only; no runtime modification or execution.
    source=(PROOF/"tracking_young_note.py").read_text()
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name==name)
    lines=source.splitlines(keepends=True)
    text="".join(lines[node.lineno-1:node.end_lineno])
    assert text.count(old)==1
    changed=tmp_path/"false_young_note.py"
    changed.write_text("".join(lines[:node.lineno-1])+text.replace(old,new)+"".join(lines[node.end_lineno:]))
    checker="""import sys
from pathlib import Path
from pcc.proof.session import CheckError, Session
try:
    Session()._check_source('<false ordinary count/log theorem>', 'pcc.proof.tracking_young_note',Path(sys.argv[1]).read_text())
except CheckError as error:
    assert error.path=='<false ordinary count/log theorem>'
    assert int(sys.argv[2])<=error.line<=int(sys.argv[3])
    print('rejected the changed theorem')
else:
    raise AssertionError('false ordinary count/log theorem accepted')
"""
    result=subprocess.run([sys.executable,"-c",checker,str(changed),str(node.lineno),str(node.end_lineno)],
                          cwd=PROOF.parents[1],capture_output=True,text=True,timeout=600)
    assert (result.returncode,result.stdout,result.stderr)==(0,"rejected the changed theorem\n",""),(
        result.returncode,result.stdout,result.stderr)
