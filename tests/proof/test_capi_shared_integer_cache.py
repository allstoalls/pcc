"""Source-bound shared-integer CAS ownership and the counted publication interval."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest

from pcc.proof import extract_capi_shared_integer_cache as extract
from pcc.proof import capi_shared_integer_cache_source as model
from pcc.proof.prelude import Just,Nothing

PROOF=Path(extract.__file__).parent


def test_source():
    assert extract.translate()==(PROOF/"capi_shared_integer_cache_source.py").read_text()


@pytest.mark.parametrize("file,old,new",[
    ("py_capi_type_runtime.py",'ptr_to_int(candidate), "acq_rel", "acquire"','ptr_to_int(candidate), "relaxed", "relaxed"'),
    ("py_capi_type_runtime.py","py_decref(candidate)","py_decref(int_to_ptr(bits))"),
    ("py_capi_type_runtime.py","pcc_gc_immortalize(result)","pass"),
    ("py_int_core.py","store_i64(b, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)","store_i64(b, PYOBJECTHEADER_REFCOUNT_OFFSET, 0)"),
])
def test_incorrect_source_refused(tmp_path,file,old,new):
    for source in extract.ROOT.glob("*.py"):
        shutil.copy2(source,tmp_path/source.name)
    path=tmp_path/file
    text=path.read_text()
    assert old in text
    path.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):
        extract.translate(tmp_path)


def test_two_publishers_and_visible_counted_interval():
    for first,second in [(10,20),(20,10)]:
        winner=model.publish(model.Empty(),first)
        assert winner.transfer==1 and winner.release==0
        assert model.counted_credit(winner.slot)==1 and model.returned(winner.slot)==Nothing()
        for finish_first in (False,True):
            prior=model.finish(winner.slot) if finish_first else winner.slot
            loser=model.publish(prior,second)
            assert loser.chosen==first and loser.transfer==0 and loser.release==1
            ready=model.finish(loser.slot)
            assert model.returned(ready)==Just(first)
            assert model.cache_credit(ready)==1 and model.counted_credit(ready)==0
            assert model.finish(ready)==ready


def test_independent(tmp_path):
    cert=tmp_path/"shared-int.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_capi_shared_integer_cache.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=600)
        assert result.returncode==0,(result.stdout,result.stderr)
