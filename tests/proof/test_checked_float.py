"""A number that should be a float is converted once, and only a zero asks for the error: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import checked_float_source, extract_checked_float
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(checked_float_source.__file__).parent
FILE = extract_checked_float.FILE

#: The theorems as they are to be read, so weaker ones fail here.
CLAIMS = '''
from pcc.proof.checked_float import a_number_is_kept, a_zero_is_enough, after, found, sound
from pcc.proof.checked_float_source import checked
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool


def enough(
    none: Bool, small: Bool, real: Bool, whole: Bool, truth: Bool, within: Bool, foreign: Bool, failed: Bool, own: Bool,
) -> Eq[
    found(checked(none, small, real, whole, truth, within, foreign, failed), own, failed, none),
    after(checked(none, small, real, whole, truth, within, foreign, failed), failed, none),
]:
    return a_zero_is_enough(none, small, real, whole, truth, within, foreign, failed, own)


def no_zero_instead(
    none: Bool, small: Bool, real: Bool, whole: Bool, truth: Bool, within: Bool, foreign: Bool, failed: Bool,
) -> Eq[sound(checked(none, small, real, whole, truth, within, foreign, failed), failed, none), True]:
    return a_number_is_kept(none, small, real, whole, truth, within, foreign, failed)
'''


def with_runtime(folder, old, new):
    text = (Path(RUNTIME) / FILE).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    (folder / FILE).write_text(text.replace(old, new), "utf-8")
    return extract_checked_float.translate(str(folder))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "checked_float_source.py").read_text("utf-8") == extract_checked_float.translate(), (
        "run python -m pcc.proof.extract_checked_float > pcc/proof/checked_float_source.py and repair the proof"
    )


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


CHECK = "    value: float = py_float_to_f64(o)\n    if py_err_occurred() != 0:\n        return 0.0\n"


@pytest.mark.parametrize("old, new", [
    # An int that is too large answered infinity beside its error.
    (CHECK, CHECK.replace("return 0.0", "return value")),
    (CHECK, CHECK.replace("!= 0", "== 0")),
])
def test_an_answer_that_hides_the_error_has_no_proof(tmp_path, old, new):
    source = with_runtime(tmp_path, old, new)
    session = Session()
    session._check_source("<source>", "pcc.proof.checked_float_source", source)
    with pytest.raises(CheckError):
        session._check_source("checked_float.py", "pcc.proof.checked_float", (PROOF / "checked_float.py").read_text("utf-8"))


def test_another_conversion_is_refused(tmp_path):
    with pytest.raises(Unsupported):
        with_runtime(tmp_path, CHECK, CHECK.replace("py_float_to_f64(o)", "PyFloat_AsDouble(o)"))
