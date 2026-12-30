"""Source identity, kernel and independent checks of direct side indexing."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_primary_side_index as extract
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_actual_index_projection():
    assert (PROOF / "primary_side_index_source.py").read_text() == extract.translate()


def test_mismatched_index_source_is_not_admitted(tmp_path):
    tree = ast.parse(extract.INDEX.read_text())
    insert = extract.function(tree, "py_gc_index_insert")
    branch = insert.body[2]
    store = branch.body[2]
    assert ast.dump(store,include_attributes=False) == ast.dump(ast.parse('atomic_store_i64(side, 0, ptr_diff(node, null()), "release")').body[0],include_attributes=False)
    # A text-only alternative is not a source projection of the actual write.
    branch.body[2] = ast.parse('atomic_store_i64(side, 0, ptr_diff(obj, null()), "release")').body[0]
    copy = tmp_path / "unaccepted_index.py"
    copy.write_text(ast.unparse(tree) + "\n")
    with pytest.raises(ValueError, match="actual py_gc_index_insert side branch"):
        extract.translate(index=copy)


def test_primary_side_index_kernel_and_independent_certificate(tmp_path):
    certificate = tmp_path / "side-index.certificate"
    for args in (
        ["-m", "pcc.proof", "export", str(certificate), str(PROOF / "primary_side_index.py")],
        ["-m", "pcc.proof.recheck", str(certificate)],
    ):
        checked = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                 capture_output=True, text=True, timeout=600)
        assert checked.returncode == 0, (checked.stdout, checked.stderr)
    assert certificate.stat().st_size > 0


def test_false_duplicate_result_is_rejected():
    source = (PROOF / "primary_side_index.py").read_text()
    node = extract.function(ast.parse(source), "duplicate_then_find")
    lines = source.splitlines(keepends=True)
    original = "".join(lines[node.lineno-1:node.end_lineno])
    old = "Done(m,At(existing,0))]:"
    assert original.count(old) == 1
    changed = "".join(lines[:node.lineno-1]) + original.replace(old, "Done(m,At(node,0))]:") + "".join(lines[node.end_lineno:])
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false duplicate result>", "pcc.proof.primary_side_index", changed)
    assert error.value.path == "<false duplicate result>"
    assert node.lineno <= error.value.line <= node.end_lineno
