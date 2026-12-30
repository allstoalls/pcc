"""Source identity and harmless theorem controls for ordinary registration."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_ordinary_func_tracking as extract

LEAF = "ordinary_func_tracking"


def test_exact_actual_source_and_appended_symbols():
    generated = (extract.PROOF/"ordinary_func_tracking_source.py").read_text()
    assert generated == extract.translate()
    def symbols(text):
        return [s for s in ast.get_docstring(ast.parse(text)).splitlines() if s.startswith("Global(")]
    assert symbols(generated) == symbols((extract.PROOF/"tracking_young_note_source.py").read_text()) + [
        "Global(25) is pcc_gc_tracking_flag_mode.", "Global(26) is pcc_gc_tracking_materialized.",
        "Global(27) is pcc_empty_tuple_storage."]
    track = extract.one(ast.parse(generated), "ordinary_positive_func_track")
    def calls(name):
        return sum(isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id==name for n in ast.walk(track))
    assert [calls(s) for s in ("ordinary_or_previous","ordinary_previous_clear","ordinary_count_log_suffix")] == [1,1,1]


def test_b2_bridge_uses_derived_numeric_word_not_result():
    leaf = ast.parse((extract.PROOF/(LEAF+".py")).read_text())
    bridge = extract.one(leaf,"after_actual_owned_cut")
    arguments = [a.arg for a in bridge.args.args]
    assert arguments == ["w","h","m","n","entry","tuple_","name","heap","words","cut","d","first","chunk","k","old","before"]
    call = next(n for n in ast.walk(bridge) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
                and n.func.id=="actual_registration")
    assert ast.unparse(call.args[-2]) == "cut.full_to_owned.numeric_word"
    assert ast.unparse(call.args[-1]) == "before"


@pytest.mark.parametrize("which", ["suffix","contract"])
def test_text_identity_fails_closed(tmp_path, which):
    # These are isolated text copies. Change only documentation, never
    # executable runtime source, an object, or the repository itself.
    copy = tmp_path/"changed_doc.py"
    if which=="suffix":
        original=(extract.PROOF/"tracking_young_note_source.py").read_text()
        marker="Actual ordinary current-carrier candidate note"
        assert original.count(marker)==1
        copy.write_text(original.replace(marker,"A different documented candidate note"))
        with pytest.raises(ValueError,match="literal previous ordinary count/log source projection"):
            extract.translate(prior=copy)
    else:
        original=(extract.alloc.RUNTIME.parents[1]/"unsafe"/"__init__.py").read_text()
        node=extract.one(ast.parse(original),"atomic_rmw_i32")
        lines=original.splitlines(keepends=True)
        snippet="".join(lines[node.lineno-1:node.end_lineno])
        marker="returns the OLD value"
        assert snippet.count(marker)==1
        copy.write_text("".join(lines[:node.lineno-1])+snippet.replace(marker,"returns the prior value")+
                        "".join(lines[node.end_lineno:]))
        with pytest.raises(ValueError,match="source intrinsic returns old word"):
            extract.translate(unsafe=copy)


@pytest.mark.parametrize("name,old,new", [
    ("or_returns_zero","Done(headed(m,owner),nonneg(0))]:","Done(headed(m,owner),nonneg(131074))]:"),
    ("registered_header","Count(nonneg(131074))]:","Count(nonneg(2))]:"),
])
def test_different_proposition_rejected(tmp_path, name, old, new):
    # Only the claim changes in an isolated proof text. Acceptance by a
    # different error/timeout is not a successful control.
    source=(extract.PROOF/(LEAF+".py")).read_text()
    node=extract.one(ast.parse(source),name)
    lines=source.splitlines(keepends=True)
    definition="".join(lines[node.lineno-1:node.end_lineno])
    assert definition.count(old)==1
    tmp=tmp_path/"different_claim.py"
    tmp.write_text("".join(lines[:node.lineno-1])+definition.replace(old,new)+"".join(lines[node.end_lineno:]))
    probe="""import sys
from pathlib import Path
from pcc.proof.session import CheckError, Session
try:
    Session()._check_source('<different ordinary registration claim>', 'pcc.proof.ordinary_func_tracking', Path(sys.argv[1]).read_text())
except CheckError as error:
    assert error.path == '<different ordinary registration claim>'
    assert int(sys.argv[2]) <= error.line <= int(sys.argv[3])
    print('rejected the designated theorem')
else:
    raise AssertionError('different proposition accepted')
"""
    result=subprocess.run([sys.executable,"-c",probe,str(tmp),str(node.lineno),str(node.end_lineno)],
                          cwd=extract.PROOF.parents[1],capture_output=True,text=True,timeout=600)
    assert (result.returncode,result.stdout,result.stderr)==(0,"rejected the designated theorem\n",""),(
        result.returncode,result.stdout,result.stderr)
