"""Callback identities and acquired hold ownership must survive untracking."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_callback_hold_ownership as extract
from pcc.proof import callback_hold_ownership_source as source
from pcc.proof.prelude import Nothing
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_callback_hold_source_is_current():
    assert (PROOF / "callback_hold_ownership_source.py").read_text() == extract.translate()


@pytest.mark.parametrize("old,new", [
    ("node = py_gc_index_find(obj)\n            if (", "node = load_ptr(unreachable, i * 8)\n            if ("),
    ("store_i64(record, _CALLBACK_STATE, _CALLBACK_DROPPED)", "store_i64(record, _CALLBACK_STATE, 0)"),
    ("if load_i64(record, _CALLBACK_STATE) == _CALLBACK_DROPPED:",
     "if load_i64(record, _CALLBACK_STATE) == _CALLBACK_ZERO:"),
    ("_maybe_finalize_unreachable(callback_holds, count)", "_maybe_finalize_unreachable(unreachable, count)"),
    ("    survivor_count = _append_dropped_holds(callback_holds, count, survivors, survivor_count)\n", ""),
])
def test_missing_or_stale_identity_effect_is_rejected(tmp_path, old, new):
    original = extract.SOURCE.read_text()
    assert old in original
    path = tmp_path / "collector.py"
    path.write_text(original.replace(old, new))
    with pytest.raises(ValueError):
        extract.translate(path)


def test_dropped_owned_record_cannot_be_declared_absent():
    program = """
from pcc.proof.callback_hold_ownership_source import Captured, NoHold, classify
from pcc.proof.prelude import Eq, Refl

def false_drop() -> Eq[classify(Captured(5,7,0,0,False,False)),NoHold()]:
    return Refl()
"""
    with pytest.raises(CheckError):
        Session().check_source("false_callback_drop", program)


def test_dropped_identity_keeps_original_object_even_when_saved_node_is_reused():
    for current in (0, 7, 8):
        for owner in (5, 6):
            for held in (False, True):
                for retire in (False, True):
                    record = source.Captured(5,7,current,owner,held,retire)
                    valid = current == 7 and owner == 5 and held
                    outcome = source.classify(record)
                    if valid:
                        assert isinstance(outcome, source.Consumed if retire else source.Survivor)
                    else:
                        assert isinstance(source.candidate(record), Nothing)
                        assert isinstance(outcome, source.Dropped)
                    assert outcome.obj == 5
                    assert source.callback_object(record).value == 5


def test_callback_hold_ownership_independent_certificate(tmp_path):
    cert = tmp_path / "callback-hold.cert"
    for args in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "callback_hold_release.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=600)
        assert result.returncode == 0, (result.stdout, result.stderr)
