"""Private survivor suffix frame, tied to the production tail's source."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_private_return, extract_cext_terminal

PROOF = Path(extract_private_return.__file__).parent


def test_private_tail_source():
    assert extract_private_return.translate() == (PROOF / "private_return_source.py").read_text()
    assert extract_cext_terminal.translate() == (PROOF / "cext_terminal_source.py").read_text()


def test_independent_private_tail_named_frame(tmp_path):
    certificate = tmp_path / "private-tail-named-frame.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_private_tail_named_frame.py"), str(PROOF / "gc_private_tail_credit_history.py"), str(PROOF / "gc_private_tail_hold_transfer.py"), str(PROOF / "gc_private_tail_count_step.py"), str(PROOF / "gc_private_tail_clear_held.py"),str(PROOF / "gc_private_tail_actual_clear_held.py"),str(PROOF / "gc_private_tail_callback_transition.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable,*command], capture_output=True,text=True,timeout=1800)
        assert result.returncode == 0,(result.stdout,result.stderr)
