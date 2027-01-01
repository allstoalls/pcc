"""The revalidation deletion cut preserves the original unique inventory."""
from pathlib import Path
from pcc.proof import extract_callback_hold_ownership as extract

PROOF=Path(extract.__file__).parent


def test_actual_callback_capture_and_revalidation_projection():
    assert extract.translate()==(PROOF/"callback_hold_ownership_source.py").read_text()
