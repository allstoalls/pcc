"""Actual private copy/source increment projection and checked counterexamples."""
from pathlib import Path
import pytest
from pcc.proof import extract_described_copy as extract
from pcc.proof import extract_root_transfer
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent


def test_described_copy_extraction_is_current():
    source = extract.translate()
    assert (PROOF / 'described_copy_source.py').read_text() == source
    assert 'bind(py_incref(w, m, value)' in source and 'bind(retain(' not in source
    assert (PROOF / 'root_transfer_source.py').read_text() == extract_root_transfer.translate()


def test_described_copy_theorems_check():
    path = str(PROOF / 'described_copy.py')
    session = Session()
    session.check_file(path)
    confirm_natively(path)


def changed_function(tmp_path, source, name, old, new):
    text = source.read_text()
    first = text.index('def '+name+'(')
    last = text.index('\n\n', first) if name == 'pcc_refcount_incref' else text.index('\n\ndef ', first) if name == 'py_incref' else text.index('\n\ndef _gc_root_copy_local_locked', first)
    body = text[first:last]
    assert body.count(old) == 1
    path = tmp_path / source.name
    path.write_text(text[:first]+body.replace(old,new)+text[last:])
    return path


@pytest.mark.parametrize('owner,name,old,new', [
    ('kernel','pcc_refcount_incref','atomic_rmw_i64("add", slot, 0, 1, "relaxed")','atomic_rmw_i64("add", slot, 0, 2, "relaxed")'),
    ('objects','pcc_gc_root_copy_local','            py_incref(value)','            py_incref(value)\n            py_incref(value)'),
    ('objects','pcc_gc_root_copy_local','        store_ptr(destination, 0, value)','        store_ptr(destination, 0, null())'),
    ('objects','py_incref','    _py_incref_checked_tail(o)','    return'),
])
def test_wrong_retain_or_store_has_no_proof(tmp_path, owner, name, old, new):
    path = changed_function(tmp_path, extract.KERNEL if owner == 'kernel' else extract.OBJECTS, name, old, new)
    altered = extract.translate(**{owner:path})
    assert altered != extract.translate()
    session = Session()
    session._check_source('<mutant>', 'pcc.proof.described_copy_source', altered)
    with pytest.raises(CheckError) as rejected:
        session.load('pcc.proof.described_copy')
    assert Path(rejected.value.path).name == 'described_copy.py'


def test_unknown_atomic_order_is_rejected(tmp_path):
    path=changed_function(tmp_path,extract.KERNEL,'pcc_refcount_incref','"relaxed"','"release"')
    with pytest.raises(extract.extract.Unsupported, match='unsupported refcount atomic RMW'):
        extract.translate(kernel=path)


def test_wrong_extern_binding_is_rejected(tmp_path):
    text=extract.OBJECTS.read_text()
    old='pcc_refcount_incref = extern("pcc_refcount_incref", (c_ptr,), c_int64)'
    assert text.count(old)==1
    path=tmp_path/extract.OBJECTS.name
    path.write_text(text.replace(old,old.replace('extern("pcc_refcount_incref"','extern("pcc_refcount_decref"')))
    with pytest.raises(ValueError,match='unsupported described copy refcount extern'):
        extract.translate(objects=path)
