"""Exact ordinary capture projection and benign logical ownership controls."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_func_capture

PROOF = Path(extract_func_capture.__file__).parent


def test_actual_ordinary_capture_source_projection():
    assert (PROOF/"func_capture_source.py").read_text() == extract_func_capture.translate()


def reject_false_capture_theorem(tmp_path,name,old,new):
    path = PROOF/"func_capture.py"
    text = path.read_text()
    declaration = next(n for n in ast.parse(text).body
                       if isinstance(n,ast.FunctionDef) and n.name==name)
    lines = text.splitlines(keepends=True)
    body = "".join(lines[declaration.lineno-1:declaration.end_lineno])
    assert body.count(old)==1
    body = body.replace(old,new)
    changed = tmp_path/"false-capture-theorem.py"
    changed.write_text("".join(lines[:declaration.lineno-1])+body+"".join(lines[declaration.end_lineno:]))
    checker = """import sys
from pathlib import Path
from pcc.proof.session import CheckError, Session
try:
    Session()._check_source('<false capture theorem>', 'pcc.proof.func_capture',
                            Path(sys.argv[1]).read_text())
except CheckError as error:
    assert error.path=='<false capture theorem>'
    assert int(sys.argv[2])<=error.line<=int(sys.argv[3])
    print('rejected the changed theorem')
else:
    raise AssertionError('false capture theorem accepted')
"""
    result = subprocess.run([sys.executable,"-c",checker,str(changed),
                             str(declaration.lineno),str(declaration.end_lineno)],
                            cwd=PROOF.parents[1],capture_output=True,text=True,timeout=600)
    assert (result.returncode,result.stdout,result.stderr)==(0,"rejected the changed theorem\n",""),(
        result.returncode,result.stdout,result.stderr)


def test_capture_link_does_not_add_a_caller_owner(tmp_path):
    # A retaining field adds one edge/count, not a second external owner.
    reject_false_capture_theorem(tmp_path,"capture_owners_unchanged",
        "perform(h,HeapLink(owner,tuple_)).owners(x),h.owners(x)]:",
        "perform(h,HeapLink(owner,tuple_)).owners(x),h.owners(x)+1]:")


def test_retaining_field_cannot_leave_the_header_count_unchanged(tmp_path):
    # Change only the logical conclusion, not the actual runtime/source.
    reject_false_capture_theorem(tmp_path,"capture_count_agrees",
        "Count(nonneg(perform(h,HeapLink(owner,tuple_)).counts(tuple_)))]:",
        "Count(nonneg(h.counts(tuple_)))]:")
