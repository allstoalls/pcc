"""Root publication source order and physical counted-credit preservation."""
from pathlib import Path
import ast
import subprocess
import sys
import pytest

from pcc.proof import extract_root_publication_word as extract

PROOF = Path(extract.__file__).parent


def test_current_root_publication_source():
    assert extract.translate() == (PROOF / "root_publication_word_source.py").read_text()


@pytest.mark.parametrize("old,new", [
    ("store_ptr(slot, 0, value)", "store_ptr(slot, 0, fast_old)"),
    ('atomic_rmw_i64("add", value, PYOBJECTHEADER_REFCOUNT_OFFSET, 1, "relaxed")',
     'atomic_rmw_i64("add", value, PYOBJECTHEADER_REFCOUNT_OFFSET, 2, "relaxed")'),
])
def test_root_publication_rejects_changed_source(tmp_path,old,new):
    for name in ("py_obj.py","py_abi_constants.py"):
        (tmp_path/name).write_text((extract.ROOT/name).read_text())
    file=tmp_path/"py_obj.py"
    lines=file.read_text().splitlines(keepends=True)
    node=next(n for n in ast.parse("".join(lines)).body if isinstance(n,ast.FunctionDef)
              and n.name=="_pcc_gc_store_root_counted")
    body="".join(lines[node.lineno-1:node.end_lineno])
    assert old in body
    file.write_text("".join(lines[:node.lineno-1])+body.replace(old,new,1)+"".join(lines[node.end_lineno:]))
    with pytest.raises(ValueError,match="unsupported root publication source"):
        extract.translate(tmp_path)


def test_independent_root_publication_ledger(tmp_path):
    cert=tmp_path/"root-publication-ledger.cert"
    for command in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"gc_root_publication_ledger.py"),str(PROOF/"gc_root_ledger_liveness.py"),str(PROOF/"gc_root_inventory_ledger.py"),str(PROOF/"gc_ordinary_registry_frame.py"),str(PROOF/"gc_callback_hold_preservation.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1800)
        assert result.returncode==0,(result.stdout,result.stderr)
