"""A quiet source verdict may dispose of the selected isolate without recheck."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract, extract_collector_finalization_schedule as schedule
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_quiet_source_is_current():
    assert (PROOF / "collector_source.py").read_text() == extract.translate()
    assert (PROOF / "collector_disposal_source.py").read_text() == extract.translate_disposal()
    assert (PROOF / "collector_finalization_schedule_source.py").read_text() == schedule.translate()


def test_quiet_disposal_does_not_admit_external_ownership():
    source = """
from pcc.proof.prelude import Eq, Refl
from pcc.proof.candidate_revalidation import retain

def false_quiet() -> Eq[retain(True,2,0,True,False,True),False]:
    return Refl()
"""
    with pytest.raises(CheckError) as error:
        Session().check_source("false_quiet_seed", source)
    assert error.value.path == "<source>"


def test_quiet_source_independent_certificate(tmp_path):
    cert = tmp_path / "quiet.cert"
    for args in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "collector_quiet_disposal.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=600)
        assert result.returncode == 0, (result.stdout, result.stderr)
