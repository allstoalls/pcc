"""Source-exact ordinary FUNC allocation, never a mutated native runtime."""
from pathlib import Path

import pytest

from pcc.proof import extract_fixed_func_alloc as extract
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_source_is_exact():
    assert (PROOF / 'fixed_func_alloc_source.py').read_text() == extract.translate()


def test_successful_func_allocation_and_heap_bridge():
    # The generic certificate test independently checks the complete leaf
    # signature, including imported lemmas, using exact whole-group partitions.
    Session().check_file(str(PROOF / 'fixed_func_alloc.py'))


def changed(tmp_path, source, old, new):
    text = source.read_text()
    assert text.count(old) == 1, (source, old, text.count(old))
    path = tmp_path / source.name
    path.write_text(text.replace(old, new))
    return path


@pytest.mark.parametrize('source,arg,old,new', [
    # That of _func_new: a method object has an allocation of its own.
    (extract.FUNC, 'func', '        return null()\n    fn = pcc_gc_alloc(96, PY_TYPE_FUNC, 0)',
     '        return null()\n    fn = pcc_gc_alloc(88, PY_TYPE_FUNC, 0)'),
    (extract.OBJECTS, 'objects', 'store_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)\n    store_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET, type_tag)',
     'store_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET, 2)\n    store_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET, type_tag)'),
    (extract.OBJECTS, 'objects', '    memset(obj, 0, size)\n    store_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)',
     '    memset(obj, 0, size - 8)\n    store_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)'),
    (extract.OBJECTS, 'objects', '    store_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)\n    store_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET, type_tag)',
     '    store_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET, type_tag)\n    store_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)'),
])
def test_changed_allocation_contract_cannot_prove(tmp_path, source, arg, old, new):
    generated = extract.translate(**{arg: changed(tmp_path, source, old, new)})
    assert generated != extract.translate()
    session = Session()
    session._check_source('<changed ordinary FUNC allocation>', 'pcc.proof.fixed_func_alloc_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.fixed_func_alloc')
    assert Path(error.value.path).name == 'fixed_func_alloc.py'


@pytest.mark.parametrize('old,new', [
    ('    store_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)\n    store_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET, type_tag)',
     '    store_i32(obj, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)\n    store_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET, type_tag)'),
    ('    if published == 0:\n        if pcc_gc_pointer_register(obj) < 0:',
     '    store_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)\n    if published == 0:\n        if pcc_gc_pointer_register(obj) < 0:'),
    ('    pcc_thread_safepoint()\n    pcc_gc_note_alloc(size)\n    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:',
     '    pcc_gc_note_alloc(size)\n    pcc_thread_safepoint()\n    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:'),
])
def test_unsupported_payload_or_gate_changes_fail_closed(tmp_path, old, new):
    altered = changed(tmp_path, extract.OBJECTS, old, new)
    with pytest.raises(ValueError, match='unsupported ordinary FUNC allocation'):
        extract.translate(objects=altered)
