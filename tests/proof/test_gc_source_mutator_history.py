"""The ordinary mutator history uses the checked source transition contracts."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_lone_birth,extract_lone_death,extract_kept_method,extract_callback_hold_ownership,extract_scheduler_roster,extract_field_rebind_words
from tests.proof.test_gc_field_store_plan_moves import test_prepared_commit_source as prepared_source

PROOF=Path(extract.__file__).parent


def test_actual_history_source():
    prepared_source()
    assert extract_field_rebind_words.translate()==(PROOF/"field_rebind_words_source.py").read_text()
    assert extract_lone_birth.translate()==(PROOF/"lone_birth_source.py").read_text()
    assert extract_lone_death.translate()==(PROOF/"lone_death_source.py").read_text()
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()
    assert extract_kept_method.translate()==(PROOF/"kept_method_source.py").read_text()
    assert extract_callback_hold_ownership.translate()==(PROOF/"callback_hold_ownership_source.py").read_text()
    assert extract_scheduler_roster.translate()==(PROOF/"scheduler_roster_source.py").read_text()


def test_independent_source_mutator_history(tmp_path):
    cert=tmp_path/"source-mutator-history.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_source_mutator_history.py"),str(PROOF/"gc_ordinary_physical_history.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1800)
        assert result.returncode==0,(result.stdout,result.stderr)
