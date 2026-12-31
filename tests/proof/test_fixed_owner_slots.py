"""Both fixed builtin visitor families must agree with actual disposal maps."""
from pathlib import Path

import pytest

from pcc.proof import extract_fixed_owner_slots as extract
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent


def altered(path, old, new):
    text = (extract.ROOT / path).read_text(encoding='utf-8')
    assert text.count(old) == 1, (path, old, text.count(old))
    return {path: text.replace(old, new)}


def test_fixed_owner_source_projection_is_current():
    assert (PROOF / 'fixed_owner_slots_source.py').read_text() == extract.translate()


def test_fixed_owner_theorems_check():
    proof = str(PROOF / 'fixed_owner_slots.py')
    Session().check_file(proof)
    confirm_natively(proof)


# Changes within the supported numeric data grammar must change the actual
# source-derived terms and be rejected by independent ownership/trace claims.
@pytest.mark.parametrize('path,old,new', [
    (extract.SLOTS, '_visit_slot(o, 64, 1, visitor, context)\n        _visit_slot(o, 80, 1, visitor, context)',
     '_visit_slot(o, 40, 1, visitor, context)\n        _visit_slot(o, 80, 1, visitor, context)'),
    (extract.SLOTS, '_visit_slot(o, 56, 1, visitor, context)\n        _visit_slot(o, 64, 1, visitor, context)\n        _visit_slot(o, 72, 1, visitor, context)',
     '_visit_slot(o, 56, 2, visitor, context)\n        _visit_slot(o, 64, 1, visitor, context)\n        _visit_slot(o, 72, 1, visitor, context)'),
    (extract.SLOTS, 'elif cursor == 2:\n                slot_offset = 64\n            elif cursor == 3:',
     'elif cursor == 2:\n                slot_offset = 40\n            elif cursor == 3:'),
    (extract.SLOTS, 'elif family == 23:\n            slot_offset = 56 + cursor * 8',
     'elif family == 23:\n            slot_offset = 56 + cursor * 0'),
    (extract.SLOTS, 'elif tag == abi_constant("object.type.file"):\n        total = 3',
     'elif tag == abi_constant("object.type.file"):\n        total = 1'),
    (extract.SLOTS, 'role: i64 = 1\n        present: i64 = 1', 'role: i64 = 2\n        present: i64 = 1'),
    (extract.SLOTS, 'o, 0, 9223372036854775807, visitor, context, state', 'o, 0, 2, visitor, context, state'),
    (extract.DEALLOC, 'py_decref(pcc_gc_load_ptr(o, ptr_add(o, 72)))\n    pcc_gc_free_object_memory(o)',
     'py_decref(pcc_gc_load_ptr(o, ptr_add(o, 56)))\n    pcc_gc_free_object_memory(o)'),
])
def test_changed_numeric_runtime_map_has_no_proof(path, old, new):
    generated = extract.translate(overrides=altered(path, old, new))
    assert generated != extract.translate()
    session = Session()
    session._check_source('<mutated fixed owner>', 'pcc.proof.fixed_owner_slots_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.fixed_owner_slots')
    assert Path(error.value.path).name == 'fixed_owner_slots.py'


# Changes to control flow, provenance or unmodeled effects are not part of
# this restricted translation. They must fail closed, not be ignored.
@pytest.mark.parametrize('path,old,new', [
    (extract.SLOTS, 'cursor = cursor + 1\n        examined = examined + 1\n    if cursor < total:',
     'cursor = cursor + 2\n        examined = examined + 1\n    if cursor < total:'),
    (extract.SLOTS, 'cursor = cursor + 1\n        examined = examined + 1\n    if cursor < total:',
     'cursor = cursor + 1\n        examined = examined + 2\n    if cursor < total:'),
    (extract.SLOTS, '_visit_slot(o, 56, 1, visitor, context)\n        _visit_slot(o, 64, 1, visitor, context)\n        _visit_slot(o, 72, 1, visitor, context)',
     '_visit_slot(o, 56, 1, visitor, context)'),
    (extract.FUNC, 'store_ptr(function, _FUNC_DEFINITION_OFFSET, definition)',
     'pcc_gc_store_ptr(function, ptr_add(function, _FUNC_DEFINITION_OFFSET), definition)'),
    (extract.FUNC, '_FUNC_DEFINITION_OFFSET = 40', '_FUNC_DEFINITION_OFFSET = 64'),
    (extract.CEXT, 'def pcc_capi_is_cext_type_tag(type_tag: int) -> int:\n    count: int = atomic_load_i32(global_addr("pcc_capi_cext_type_count"), 0, "acquire")',
     'def pcc_capi_is_cext_type_tag(type_tag: int) -> int:\n    count: int = load_i32(global_addr("pcc_capi_cext_type_count"), 0)'),
    (extract.CEXT, 'def pcc_capi_is_cext_type_tag(type_tag: int) -> int:\n    count: int = atomic_load_i32(global_addr("pcc_capi_cext_type_count"), 0, "acquire")',
     'def pcc_capi_is_cext_type_tag(type_tag: int) -> int:\n    count: int = atomic_load_i32(global_addr("pcc_capi_cext_type_count"), 0, "relaxed")'),
    (extract.LAYERS, '_DICT = 64', '_DICT = 56'),
    (extract.FILE, '_FILE_SIZE = 96', '_FILE_SIZE = 64'),
    (extract.DEALLOC, 'py_decref(pcc_gc_load_ptr(o, ptr_add(o, 72)))\n    pcc_gc_free_object_memory(o)',
     'pcc_gc_free_object_memory(o)'),
    (extract.SLOTS, 'call_void_ptr_i64_ptr(\n        visitor, ptr_add(slot_base, slot_offset), role, context\n    )',
     'call_void_ptr_i64_ptr(\n        visitor, ptr_add(slot_base, slot_offset), 0, context\n    )'),
])
def test_unsupported_runtime_source_is_refused(path, old, new):
    with pytest.raises(extract.Unsupported, match='unsupported fixed-owner source'):
        extract.translate(overrides=altered(path, old, new))
