"""Actual source identity and exact-cell arithmetic proof controls."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_allocator_side_cell as extract
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_allocator_side_projection_is_current():
    assert (PROOF / "allocator_side_cell_source.py").read_text() == extract.translate()


@pytest.mark.parametrize("change", [
    "def f(x=(SPAN_PREFIX_OFFSET := 64)):\n    pass",
    "async def f(*, x=(SPAN_PREFIX_OFFSET := 64)):\n    pass",
    "def f():\n    global SPAN_PREFIX_OFFSET\n    SPAN_PREFIX_OFFSET = 64\nf()",
    "class Holder:\n    global SPAN_PREFIX_OFFSET\n    SPAN_PREFIX_OFFSET = 64",
    "class Holder((SPAN_PREFIX_OFFSET := object)):\n    pass",
    "def f():\n    global SPAN_PREFIX_OFFSET\n    del SPAN_PREFIX_OFFSET\nf()",
])
def test_layout_rebinding_outside_the_selected_function_is_refused(tmp_path, change):
    path = tmp_path / "allocator.py"
    path.write_text(extract.SOURCE.read_text() + "\n" + change + "\n")
    with pytest.raises(ValueError, match="primitive binding"):
        extract.translate(allocator=path)


def test_local_layout_names_are_independent_of_global_readers(tmp_path):
    path = tmp_path / "allocator.py"
    path.write_text(extract.SOURCE.read_text() + """
def read():
    global SPAN_PREFIX_OFFSET
    return SPAN_PREFIX_OFFSET

def f(SPAN_PREFIX_OFFSET=0):
    SPAN_PREFIX_OFFSET += 1
    return lambda: (SPAN_PREFIX_OFFSET := 64)

class Holder:
    SPAN_PREFIX_OFFSET = 64

copies = [SPAN_PREFIX_OFFSET for SPAN_PREFIX_OFFSET in range(3)]
""")
    assert extract.translate(allocator=path) == extract.translate()


def test_changed_exact_cell_guard_is_refused(tmp_path):
    # Text-only source variation; no modified runtime is built or run.
    tree = ast.parse(extract.SOURCE.read_text())
    node = extract.function(tree, "pcc_allocator_object_side_slot")
    matches = [n for n in ast.walk(node) if isinstance(n,ast.Compare)
               and ast.unparse(n) == "cell * stride != carve_offset"]
    assert len(matches) == 1
    matches[0].ops = [ast.Eq()]
    copy = tmp_path / "changed_allocator.py"
    copy.write_text(ast.unparse(tree) + "\n")
    with pytest.raises(ValueError, match="actual side resolver range and array branch"):
        extract.translate(allocator=copy)


def test_allocator_side_cell_kernel_and_independent_certificate(tmp_path):
    certificate = tmp_path / "allocator-side-cell.certificate"
    for args in (
        ["-m", "pcc.proof", "export", str(certificate), str(PROOF / "allocator_side_cell.py")],
        ["-m", "pcc.proof.recheck", str(certificate)],
    ):
        checked = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                 capture_output=True, text=True, timeout=90)
        assert checked.returncode == 0, (checked.stdout, checked.stderr)
    assert certificate.stat().st_size > 0


def test_false_interior_acceptance_theorem_is_rejected():
    source = (PROOF / "allocator_side_cell.py").read_text()
    node = extract.function(ast.parse(source), "interior_rejected")
    lines = source.splitlines(keepends=True)
    original = "".join(lines[node.lineno-1:node.end_lineno])
    old = "admitted_cell(stride,count,prefix,offset),Nothing()]:"
    assert original.count(old) == 1
    changed = "".join(lines[:node.lineno-1]) + original.replace(old, "admitted_cell(stride,count,prefix,offset),Just(k)]:") + "".join(lines[node.end_lineno:])
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false interior acceptance>", "pcc.proof.allocator_side_cell", changed)
    assert error.value.path == "<false interior acceptance>"
    assert node.lineno <= error.value.line <= node.end_lineno
