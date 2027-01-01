"""Image retention source projection and independent certificate."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_extension_image_lifetime as extract


def test_projection():
    assert extract.translate()==Path(extract.__file__).with_name("extension_image_lifetime_source.py").read_text()


def test_independent_image_retention(tmp_path):
    proof=Path(extract.__file__).parent
    cert=tmp_path/"image-lifetime.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(proof/"extension_image_lifetime.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=180)
        assert result.returncode==0,(result.stdout,result.stderr)
