"""Exact materialize-one source and checked direct index/list publication."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_materialized_node as extract
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_actual_materialize_one_projection():
    assert (PROOF / "materialized_node_source.py").read_text() == extract.translate()


@pytest.mark.parametrize("rebinding", [
    "_NODE_NEXT = 24",
    "_NODE_PREV += 8",
    "def f(x=(lambda y=(_NODE_NEXT := 24): y)):\n    pass",
    "@(_NODE_NEXT := lambda x: x)\ndef f():\n    pass",
    "def f():\n    global _NODE_NEXT\n    def inner(x=(_NODE_NEXT := 24)):\n        pass\nf()",
    "def f():\n    global _NODE_PREV\n    from offsets import slot as _NODE_PREV",
    "def f():\n    global _NODE_PREV\n    def _NODE_PREV():\n        pass",
    "values = [(_NODE_PREV := i) for i in range(2)]",
    "if True:\n    _NODE_GC_REFS = 16",
    "from offsets import reach as _NODE_REACHABLE",
    "del _NODE_SHARD",
    "try:\n    pass\nexcept Exception as _SHARD_COUNT:\n    pass",
    "match 8:\n    case _NODE_OBJECT:\n        pass",
    "match []:\n    case [*_NODE_PREV]:\n        pass",
    "match {}:\n    case {**_NODE_NEXT}:\n        pass",
])
def test_rebinding_a_checked_layout_word_is_refused(tmp_path, rebinding):
    # Mutate a source copy only. Keep the original typed declaration and
    # the selected function body intact to exercise the binding check.
    path = tmp_path / "rebound.py"
    path.write_text(extract.TRACKING.read_text() + "\n" + rebinding + "\n")
    with pytest.raises(ValueError, match="primitive binding"):
        extract.translate(tracking=path)


def test_changed_head_link_is_refused(tmp_path):
    # Text-only source variation, never compiled or executed as runtime.
    tree = ast.parse(extract.TRACKING.read_text())
    node = extract.direct.function(tree, "_materialize_one")
    old = "store_ptr(head, _NODE_PREV, node)"
    matches = [stmt for stmt in ast.walk(node) if isinstance(stmt, ast.Expr) and ast.unparse(stmt) == old]
    assert len(matches) == 1
    matches[0].value.args[-1] = ast.Name(id="head", ctx=ast.Load())
    copy = tmp_path / "changed_materialize.py"
    copy.write_text(ast.unparse(tree) + "\n")
    with pytest.raises(ValueError, match="actual positive materialize-one body and guards"):
        extract.translate(tracking=copy)


def test_materialize_kernel_and_independent_certificate(tmp_path):
    certificate = tmp_path / "materialize.certificate"
    for args in (
        ["-m", "pcc.proof", "export", str(certificate), str(PROOF / "materialized_node.py")],
        ["-m", "pcc.proof.recheck", str(certificate)],
    ):
        checked = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                 capture_output=True, text=True, timeout=600)
        assert checked.returncode == 0, (checked.stdout, checked.stderr)
    assert certificate.stat().st_size > 0


def test_false_prepend_previous_head_is_rejected():
    source = (PROOF / "materialized_node.py").read_text()
    node = extract.direct.function(ast.parse(source), "prepend_previous_head_word")
    lines = source.splitlines(keepends=True)
    original = "".join(lines[node.lineno-1:node.end_lineno])
    old = "Link(At(n,0))]:"
    assert original.count(old) == 1
    changed = "".join(lines[:node.lineno-1]) + original.replace(old, "Link(At(old,0))]:") + "".join(lines[node.end_lineno:])
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false head backlink>", "pcc.proof.materialized_node", changed)
    assert error.value.path == "<false head backlink>"
    assert node.lineno <= error.value.line <= node.end_lineno
