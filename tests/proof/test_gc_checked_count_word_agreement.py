"""Checked atomic count writes and terminal handoff are source-bound."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_checked_count_words as extract

PROOF=Path(extract.__file__).parent


def test_current_checked_count_source():
    assert extract.translate()==(PROOF/"checked_count_words_source.py").read_text()


@pytest.mark.parametrize("old,new",[
    ('atomic_rmw_i64("sub", slot, 0, 1, "acq_rel")','atomic_rmw_i64("sub", slot, 0, 1, "relaxed")'),
    ('atomic_rmw_i64("add", slot, 0, 1, "relaxed")','atomic_rmw_i64("add", slot, 0, 2, "relaxed")'),
])
def test_checked_count_rejects_changed_kernel(tmp_path,old,new):
    names={file for file,_ in extract.PINS}
    names.add("py_abi_constants.py")
    for name in names:
        (tmp_path/name).write_text((extract.ROOT/name).read_text())
    kernel=tmp_path/"freestanding_thread_kernel_pthread.py"
    text=kernel.read_text()
    assert old in text
    kernel.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError,match="unsupported checked count source"):
        extract.translate(tmp_path)


def test_independent_checked_count_words(tmp_path):
    cert=tmp_path/"checked-count-words.cert"
    for command in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"gc_checked_count_word_agreement.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=900)
        assert result.returncode==0,(result.stdout,result.stderr)
