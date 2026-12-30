"""Actual count-note source lock and benign abstract proof controls."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_tracking_count_note as extract

PROOF = Path(extract.__file__).parent


def test_actual_count_note_source_projection():
    assert (PROOF/"tracking_count_note_source.py").read_text() == extract.translate()


@pytest.mark.parametrize("old,new,pattern",[
    ("load_i32(slot, 0) + change", "load_i32(slot, 0) + (change + 0)", "actual local read/add/range/store/return"),
    ("_tracked_count_note(1)", "_tracked_count_note(1 + 0)", "actual selected count-one call"),
])
def test_source_only_syntax_identity(tmp_path,old,new,pattern):
    # Semantics-preserving textual variations in an isolated source fixture
    # must not silently inherit the old source projection. No runtime code
    # is modified or executed.
    original=extract.TRACKING.read_text()
    assert original.count(old)==1
    changed=tmp_path/"tracking.py"
    changed.write_text(original.replace(old,new))
    with pytest.raises(ValueError,match=pattern):
        extract.translate(tracking=changed)


def test_old_symbol_mapping_and_appended_actual_words():
    old=ast.get_docstring(ast.parse(extract.CAPTURE_SOURCE.read_text()))
    new=ast.get_docstring(ast.parse((PROOF/"tracking_count_note_source.py").read_text()))
    assert [line for line in new.splitlines() if line.startswith("Global(")] == [
        line for line in old.splitlines() if line.startswith("Global(")]+[
        "Global(21) is pcc_tls_tracked_delta.", "Global(22) is py_gc_tracked_count."]


@pytest.mark.parametrize("name,old,new",[
    ("actual_count_result", "Done(noted(m,d),Tt())]:", "Done(m,Tt())]:"),
    ("note_local_count", "Count(nonneg(d)+nonneg(1))]:", "Count(nonneg(d)+nonneg(2))]:"),
    ("note_other_global", "cell(m,Global(s),0)]:", "Count(nonneg(0))]:"),
    ("note_contribution", "(nonneg(d)+shared)+nonneg(1)]:", "(nonneg(d)+shared)+nonneg(2)]:"),
])
def test_false_count_model_theorem_rejected(tmp_path,name,old,new):
    # Only a named formal proposition is mutated. Preserve the actual
    # checker and proof body; require rejection at that altered declaration.
    source=(PROOF/"tracking_count_note.py").read_text()
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name==name)
    lines=source.splitlines(keepends=True)
    text="".join(lines[node.lineno-1:node.end_lineno])
    assert text.count(old)==1
    changed=tmp_path/"false_count_note.py"
    changed.write_text("".join(lines[:node.lineno-1])+text.replace(old,new)+"".join(lines[node.end_lineno:]))
    checker="""import sys
from pathlib import Path
from pcc.proof.session import CheckError, Session
try:
    Session()._check_source('<false ordinary count note>', 'pcc.proof.tracking_count_note',Path(sys.argv[1]).read_text())
except CheckError as error:
    assert error.path=='<false ordinary count note>'
    assert int(sys.argv[2])<=error.line<=int(sys.argv[3])
    print('rejected the changed theorem')
else:
    raise AssertionError('false count note theorem accepted')
"""
    result=subprocess.run([sys.executable,"-c",checker,str(changed),str(node.lineno),str(node.end_lineno)],
                          cwd=PROOF.parents[1],capture_output=True,text=True,timeout=600)
    assert (result.returncode,result.stdout,result.stderr)==(0,"rejected the changed theorem\n",""),(
        result.returncode,result.stdout,result.stderr)
