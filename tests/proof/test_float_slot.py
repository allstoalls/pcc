"""A local gets another float: py_float_store_local against the proof."""
from pathlib import Path

import pytest

from pcc.proof import extract_float_slot as extract
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent
ASKS = '    if owned != 0 and ptr_is_null(held) == 0 and is_tagged_int(held) == 0:\n'
KIND = '        if load_i32(held, 8) == PY_TYPE_FLOAT and (load_i32(held, 12) & PY_FLAG_IMMORTAL) == 0:\n'
COUNT = '            if atomic_load_i64(held, 0, "acquire") == 1:\n                store_f64(held, 16, value)\n                return 0\n'
MAKES = '    if ptr_is_null(made) != 0:\n        return -1\n    store_ptr(slot, 0, made)\n    if owned != 0:\n        py_decref(held)\n    return 0\n'


def altered(tmp_path, folder, name, old, new):
    text = (Path(folder) / name).read_text(encoding='utf-8')
    assert text.count(old) == 1 and old != new, (old, text.count(old))
    for other in ('py_obj_stubs.py', 'float_tree_lowering.py', 'assignment_statement_lowering.py'):
        source = Path(RUNTIME if other == 'py_obj_stubs.py' else extract.CODEGEN) / other
        (tmp_path / other).write_text(text.replace(old, new) if other == name else source.read_text(encoding='utf-8'), encoding='utf-8')
    return extract.translate(str(tmp_path), str(tmp_path))


def test_the_projection_is_current():
    assert (PROOF / 'float_slot_source.py').read_text() == extract.translate()


def test_the_theorems_check():
    proof = str(PROOF / 'float_slot.py')
    Session().check_file(proof)
    confirm_natively(proof)


@pytest.mark.parametrize('old,new', [
    (ASKS, ASKS.replace('owned != 0 and ', '')),
    (KIND, KIND.replace(' and (load_i32(held, 12) & PY_FLAG_IMMORTAL) == 0', '')),
    (KIND, KIND.replace('load_i32(held, 8) == PY_TYPE_FLOAT and ', '')),
    (ASKS, ASKS.replace(' and is_tagged_int(held) == 0', '')),
    (COUNT, COUNT.replace('            if atomic_load_i64(held, 0, "acquire") == 1:\n    ', '').replace('\n    ', '\n', 1)),
    (COUNT, COUNT.replace('                store_f64(held, 16, value)\n', '')),
    (COUNT, COUNT.replace('                return 0\n', '')),
    (MAKES, MAKES.replace('    if owned != 0:\n        py_decref(held)\n', '')),
    (MAKES, MAKES.replace('    if owned != 0:\n        py_decref(held)\n', '    py_decref(held)\n')),
    (MAKES, MAKES.replace('    store_ptr(slot, 0, made)\n', '')),
    (MAKES, MAKES.replace('    if ptr_is_null(made) != 0:\n        return -1\n    store_ptr(slot, 0, made)\n',
                          '    store_ptr(slot, 0, made)\n    if ptr_is_null(made) != 0:\n        return -1\n')),
])
def test_a_wrong_store_has_no_proof(tmp_path, old, new):
    """The projection refuses it, or a theorem fails."""
    try:
        generated = altered(tmp_path, RUNTIME, 'py_obj_stubs.py', old, new)
    except Unsupported:
        return
    assert generated != extract.translate()
    session = Session()
    session._check_source('<altered float store>', 'pcc.proof.float_slot_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.float_slot')
    assert Path(error.value.path).name == 'float_slot.py'


@pytest.mark.parametrize('folder,name,old,new', [
    (RUNTIME, 'py_obj_stubs.py', COUNT, COUNT.replace('acquire', 'relaxed')),
    (RUNTIME, 'py_obj_stubs.py', '    if py_float_store_local(slot, owned, first) != 0:\n', '    if py_float_store_local(slot, 1, first) != 0:\n'),
    (extract.CODEGEN, 'float_tree_lowering.py', '    held = host.builder.load(flag, name=host._fresh(name + ".owned.load"))\n',
     '    held = ir.Constant(ir.IntType(1), 1)\n'),
    (extract.CODEGEN, 'assignment_statement_lowering.py',
     '    if name in host._borrowed_gc_rooted_local_names and host._owned_local_flag_for(name, slot) is None:\n        # The assignment gives a borrowed parameter another slot.\n        return None\n    return slot\n',
     '    return slot\n'),
])
def test_another_change_asks_for_a_review(tmp_path, folder, name, old, new):
    with pytest.raises(Unsupported):
        altered(tmp_path, folder, name, old, new)
