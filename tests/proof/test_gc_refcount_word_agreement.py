"""Bind ordinary completed source count writes to modeled heap headers."""
import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_refcount_word_history as extract

PROOF = Path(extract.__file__).parent


def test_refcount_word_source_current():
    assert extract.translate() == (PROOF / "refcount_word_history_source.py").read_text()


@pytest.mark.parametrize("name,old,new", [
    ("py_incref", 'atomic_rmw_i64("add", o, PYOBJECTHEADER_REFCOUNT_OFFSET, 1, "relaxed")',
     'atomic_rmw_i64("add", o, PYOBJECTHEADER_REFCOUNT_OFFSET, 2, "relaxed")'),
    ("py_decref", 'count, count - 1, "release", "relaxed"',
     'count, count - 1, "relaxed", "relaxed"'),
])
def test_refcount_changed_atomic_write_rejected(tmp_path, name, old, new):
    source = extract.ROOT / "py_obj.py"
    text = source.read_text()
    module = ast.parse(text)
    node = next(n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == name)
    lines = text.splitlines(keepends=True)
    body = "".join(lines[node.lineno-1:node.end_lineno])
    assert body.count(old) == 1
    (tmp_path / source.name).write_text("".join(lines[:node.lineno-1]) + body.replace(old,new) + "".join(lines[node.end_lineno:]))
    (tmp_path / "py_abi_constants.py").write_text((extract.ROOT / "py_abi_constants.py").read_text())
    with pytest.raises(ValueError, match="unsupported ordinary count transition source"):
        extract.translate(tmp_path)


def test_refcount_wrong_header_offset_rejected(tmp_path):
    (tmp_path / "py_obj.py").write_text((extract.ROOT / "py_obj.py").read_text())
    abi = (extract.ROOT / "py_abi_constants.py").read_text()
    assert abi.count("PYOBJECTHEADER_REFCOUNT_OFFSET = 0") == 1
    (tmp_path / "py_abi_constants.py").write_text(abi.replace("PYOBJECTHEADER_REFCOUNT_OFFSET = 0", "PYOBJECTHEADER_REFCOUNT_OFFSET = 8"))
    with pytest.raises(ValueError, match="changed reference-count word offset"):
        extract.translate(tmp_path)


def test_independent_refcount_word_agreement(tmp_path):
    cert = tmp_path / "refcount-word.cert"
    for command in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "gc_refcount_word_agreement.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=900)
        assert result.returncode == 0, (result.stdout, result.stderr)
