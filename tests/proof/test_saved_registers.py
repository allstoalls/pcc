"""A function pops the registers that it saved into their own places."""
from pathlib import Path

import pytest

from pcc.proof import extract_saved_registers as extract
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent
PUSH = 'lines.extend("  push "+reg for reg in reversed(saved))'
POP = 'lines=["  pop "+_text(_register(reg,8)) for reg in self.allocation.saved]'


def altered(old, new):
    text = extract.SOURCE.read_text(encoding='utf-8')
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


def test_the_projection_is_current():
    assert (PROOF / 'saved_registers_source.py').read_text() == extract.translate()


def test_the_theorems_check():
    proof = str(PROOF / 'saved_registers.py')
    Session().check_file(proof)
    confirm_natively(proof)


@pytest.mark.parametrize('old,new', [
    (PUSH, PUSH.replace('reversed(saved)', 'saved')),
    (POP, POP.replace('self.allocation.saved', 'reversed(self.allocation.saved)')),
])
def test_another_order_has_no_proof(old, new):
    generated = extract.translate(altered(old, new))
    assert generated != extract.translate()
    session = Session()
    session._check_source('<altered order>', 'pcc.proof.saved_registers_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.saved_registers')
    assert Path(error.value.path).name == 'saved_registers.py'


@pytest.mark.parametrize('old,new', [
    ('if len(saved)%2:lines.append("  push 0")', 'lines.append("  push 0")'),
    ('lines.append("  leave" if self.physical_frame_size or len(lines)%2 else "  pop rbp")', 'lines.append("  pop rbp")'),
    (PUSH, PUSH + '\n            lines.append("  push rax")'),
])
def test_other_changes_are_refused(old, new):
    with pytest.raises(extract.Unsupported, match='unsupported frame source'):
        extract.translate(altered(old, new))
