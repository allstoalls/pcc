"""Current source, checked root-transfer proof, and deliberate source mutants."""
from pathlib import Path

import pytest

from pcc.proof import extract_root_transfer as extract
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent


def test_root_transfer_extraction_current():
    assert (PROOF / 'root_transfer_source.py').read_text() == extract.translate()


def test_source_bound_root_transfer_theorems():
    path = str(PROOF / 'root_transfer.py')
    session = Session()
    session.check_file(path)
    confirm_natively(path)


def altered_move(tmp_path, old, new):
    text = extract.SOURCE.read_text()
    # Change only the actual move entry, not other root operations.
    first = text.index('def pcc_gc_root_move(')
    last = text.index('\n\n@c_abi_export', first)
    body = text[first:last]
    assert body.count(old) == 1
    path = tmp_path / extract.SOURCE.name
    path.write_text(text[:first] + body.replace(old, new) + text[last:])
    return path


@pytest.mark.parametrize('old,new', [
    ('        store_ptr(source, 0, null())', '        store_ptr(source, 0, load_ptr(source, 0))'),
    ('        if ptr_is_null(load_ptr(destination, 0)) == 0:\n            return -4',
     '        if ptr_is_null(load_ptr(destination, 0)) == 0:\n            return 0'),
])
def test_wrong_root_move_has_no_proof(tmp_path, old, new):
    changed = extract.translate(altered_move(tmp_path, old, new))
    assert changed != extract.translate()
    session = Session()
    session._check_source('<mutant>', 'pcc.proof.root_transfer_source', changed)
    with pytest.raises(CheckError) as rejected:
        session.load('pcc.proof.root_transfer')
    assert Path(rejected.value.path).name == 'root_transfer.py'


def test_unknown_gate_is_refused(tmp_path):
    path = altered_move(tmp_path, "global_addr('pcc_gc_config_initialized')", "global_addr('wrong_flag')")
    with pytest.raises(ValueError, match='unsupported root transfer guard'):
        extract.translate(path)


def test_primitive_rebinding_is_refused(tmp_path):
    text = extract.SOURCE.read_text()
    path = tmp_path / extract.SOURCE.name
    path.write_text(text + '\nstore_ptr = null\n')
    with pytest.raises(ValueError, match='unsupported root transfer primitive binding'):
        extract.translate(path)
