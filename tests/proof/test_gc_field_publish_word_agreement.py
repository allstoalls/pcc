"""Check the actual ordinary field publication lock and word boundaries."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_field_rebind_words as extract

PROOF = Path(extract.__file__).parent


def test_current_field_publication_source():
    assert extract.translate() == (PROOF / "field_rebind_words_source.py").read_text()


@pytest.mark.parametrize("old,new", [
    ("pcc_container_lock(owner)", "pcc_container_unlock(owner)"),
    ("pcc_container_unlock(owner)", "pcc_container_lock(owner)"),
])
def test_field_publication_rejects_changed_lock(tmp_path, old, new):
    import ast
    for name in ("py_obj.py", "py_abi_constants.py", "freestanding_thread_kernel_pthread.py"):
        (tmp_path / name).write_text((extract.ROOT / name).read_text())
    file = tmp_path / "py_obj.py"
    lines = file.read_text().splitlines(keepends=True)
    node = next(n for n in ast.parse("".join(lines)).body
                if isinstance(n, ast.FunctionDef) and n.name == "pcc_gc_store_field_ptr")
    body = "".join(lines[node.lineno-1:node.end_lineno])
    assert old in body
    file.write_text("".join(lines[:node.lineno-1]) + body.replace(old, new, 1) + "".join(lines[node.end_lineno:]))
    with pytest.raises(ValueError, match="unsupported field publication source"):
        extract.translate(tmp_path)


def test_independent_field_publication(tmp_path):
    cert = tmp_path / "field-publication.cert"
    for command in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "gc_field_publish_word_agreement.py"), str(PROOF / "gc_field_reads_publication.py"), str(PROOF / "gc_field_edge_agreement.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=900)
        assert result.returncode == 0, (result.stdout, result.stderr)
