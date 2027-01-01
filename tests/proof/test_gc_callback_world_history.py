"""One actual callback source history and world publication trace."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_world, extract_table_callback_handoff, extract_scheduler_roster

PROOF = Path(extract_world.__file__).parent


def test_current_callback_world_history_sources():
    assert extract_world.translate() == (PROOF / "world_source.py").read_text()
    assert extract_table_callback_handoff.translate() == (PROOF / "table_callback_handoff_source.py").read_text()
    assert extract_scheduler_roster.translate() == (PROOF / "scheduler_roster_source.py").read_text()


def test_independent_callback_world_history(tmp_path):
    cert = tmp_path / "callback-world-history.cert"
    for command in (
        ["-m", "pcc.proof", "export", str(cert),
         str(PROOF / "gc_callback_mutator_world_history.py"), str(PROOF / "gc_callback_world_depth_run.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
