"""Actual super operand prefix, root frame, and result transfer."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest

from pcc.proof import extract_gc_super_proxy_roots as extract

PROOF = Path(extract.__file__).parent


def test_current_super_proxy_root_source():
    assert extract.translate() == (PROOF / "super_proxy_roots_source.py").read_text()


@pytest.mark.parametrize("old,new", [
    ("index = index + 1\n    result = ptr_add(operands", "index = index + 2\n    result = ptr_add(operands"),
    ("while index > 0:\n        index = index - 1\n        pcc_gc_store_root(ptr_add(operands", "while index > 1:\n        index = index - 1\n        pcc_gc_store_root(ptr_add(operands"),
    ('define_global_i32("pcc_super_proxy_owned", 4)', 'define_global_i32("pcc_super_proxy_owned", 3)'),
])
def test_changed_super_root_protocol_refused(tmp_path, old, new):
    for file in {file for file, _ in extract.PINS}:
        shutil.copy2(extract.ROOT / file, tmp_path / file)
    path = tmp_path / "py_class_members.py"
    text = path.read_text()
    assert text.count(old) == 1
    path.write_text(text.replace(old, new))
    with pytest.raises(ValueError):
        extract.translate(tmp_path)


def test_independent_gc_super_proxy_roots(tmp_path):
    certificate = tmp_path / "gc-super-proxy-roots.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_super_proxy_roots.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
