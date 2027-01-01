"""The actual FIFO drain and each survivor debit/callback precede raw frees."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_private_tail_cost as extract

PROOF = Path(extract.__file__).parent


def test_current_private_tail_source():
    assert extract.translate() == (PROOF / 'private_tail_cost_source.py').read_text()


def test_private_tail_rejects_reordered_drain(tmp_path):
    collector = 'freestanding_gc_cycle_collector.py'
    for source in Path(extract.ROOT).glob('*.py'):
        target = tmp_path / source.name
        if source.name != collector:
            target.symlink_to(source.resolve())
            continue
        old = source.read_text()
        before = '    _drain_deferred_drops(deferred_drops)\n    cext_marks = load_ptr(cext_pending, 0)'
        after = '    cext_marks = load_ptr(cext_pending, 0)'
        assert old.count(before) == 1
        old = old.replace(before, after)
        free_marks = '    if ptr_is_null(cext_marks) == 0:\n        free(cext_marks)'
        assert old.count(free_marks) == 1
        old = old.replace(free_marks, '    _drain_deferred_drops(deferred_drops)\n' + free_marks)
        target.write_text(old)
    with pytest.raises(ValueError):
        extract.translate(tmp_path)


def test_independent_survivor_tail_run(tmp_path):
    cert = tmp_path / 'survivor-tail.cert'
    for command in (
        [sys.executable, '-m', 'pcc.proof', 'export', str(cert), str(PROOF/'gc_survivor_tail_run.py')],
        [sys.executable, '-m', 'pcc.proof.recheck', str(cert)],
    ):
        result = subprocess.run(command, capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
