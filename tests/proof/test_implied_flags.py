"""A flag that is 0 only over an empty slot changes nothing when it is always 1."""
from pathlib import Path

import pytest

import pcc.proof.implied_flags as proof
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

SOURCE = Path(proof.__file__)


def test_the_theorems_check():
    Session().check_file(str(SOURCE))
    confirm_natively(str(SOURCE))


@pytest.mark.parametrize('old,new', [
    # A flag can be 0 over a value, or a value be stored without the flag.
    ('        case Just(_):\n            return flag\n', '        case Just(_):\n            return True\n'),
    ('        case [Fill(value), *rest]:\n            return released(rest, True, Just(value))',
     '        case [Fill(value), *rest]:\n            return released(rest, False, Just(value))'),
    # To let go of an empty slot releases something.
    ('        case Nothing():\n            return then\n', '        case Nothing():\n            return [0, *then]\n'),
])
def test_another_flag_has_no_proof(old, new):
    text = SOURCE.read_text(encoding='utf-8')
    assert text.count(old) == 1, (old, text.count(old))
    session = Session()
    with pytest.raises(CheckError):
        session._check_source('<altered flags>', 'pcc.proof.implied_flags', text.replace(old, new))


def test_a_run_of_both_kinds():
    steps = [proof.Fill(3), proof.Drop(), proof.Drop(), proof.Swap(4), proof.Take(), proof.Drop(), proof.Fill(5), proof.Swap(6)]
    assert proof.released(steps, False, proof.Nothing()) == proof.released_always(steps, proof.Nothing()) == [3, 5]
    assert proof.left(steps, False, proof.Nothing()) == proof.left_always(steps, proof.Nothing()) == proof.Just(6)
