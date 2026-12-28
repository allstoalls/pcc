"""The cells of a new generator's frame: py_gen_make against the proof."""
from pathlib import Path

import pytest

from pcc.proof import extract_frame_cells as extract
from pcc.proof.extract_keyword_words import Unsupported
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

BOUND = '    bound: int = (shape >> 20) & 0xFFFFF\n'
COUNT = '    count: int = shape >> 40\n'
COPY = '    pcc_gc_share_run(arguments, given, 1, cells)\n'
BEGIN = '    index: int = given\n    while index < bound:\n        store_ptr(cells, index * C_POINTER_SIZE, none)\n'
LAST = '    while index < count:\n        store_ptr(cells, index * C_POINTER_SIZE, null())\n        index = index + 1\n'
LENGTH = '    store_i64(gen, PYINLINEGENOBJECT_LENGTH_OFFSET, count)\n'
SIZE = 'pcc_gc_alloc(PYINLINEGENOBJECT_ITEMS_OFFSET + count * C_POINTER_SIZE, PY_TYPE_GEN, PY_FLAG_GEN_INLINE_FRAME | flags)'
PACKED = 'shape = len(runtime_args) | source_frame_count << 20 | len(frame_names) << 40\n'


def altered(role, old, new):
    text = extract.SOURCES[role].read_text(encoding='utf-8')
    assert text.count(old) == 1, (old, text.count(old))
    assert old != new
    return {role: text.replace(old, new)}


def test_the_projection_is_current():
    assert (PROOF / 'frame_cells_source.py').read_text() == extract.translate()


def test_the_theorems_check():
    proof = str(PROOF / 'frame_cells.py')
    Session().check_file(proof)
    confirm_natively(proof)


@pytest.mark.parametrize('role,old,new', [
    ('maker', BOUND, BOUND.replace('>> 20', '>> 21')),
    ('maker', BOUND, BOUND.replace('0xFFFFF', '0x7FFFF')),
    ('maker', COUNT, COUNT.replace('40', '39')),
    ('maker', COPY, COPY.replace('given', 'bound')),
    ('maker', BEGIN, BEGIN.replace('= given', '= given + 1')),
    ('maker', BEGIN, BEGIN.replace('= given', '= 0')),
    ('maker', BEGIN, BEGIN.replace('none', 'null()')),
    ('maker', LAST, LAST.replace('null()', 'none')),
    ('maker', LAST, LAST.replace('< count', '< count + 1')),
    ('maker', LENGTH, LENGTH.replace('count', 'bound')),
    ('maker', SIZE, SIZE.replace('count *', 'bound *')),
    ('caller', PACKED, PACKED.replace('<< 20', '<< 19')),
    ('caller', PACKED, PACKED.replace('source_frame_count << 20 | len(frame_names) << 40', 'len(frame_names) << 20 | source_frame_count << 40')),
])
def test_a_wrong_cell_has_no_proof(role, old, new):
    generated = extract.translate(altered(role, old, new))
    assert generated != extract.translate()
    session = Session()
    session._check_source('<altered frame cells>', 'pcc.proof.frame_cells_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.frame_cells')
    assert Path(error.value.path).name == 'frame_cells.py'


@pytest.mark.parametrize('role,old,new', [
    ('maker', LENGTH + '    py_gc_track(gen)\n', '    py_gc_track(gen)\n' + LENGTH),
    ('maker', '    store_ptr(gen, PYGENOBJECT_CODE_OFFSET, descriptor)\n    store_i64(gen, PYINLINEGENOBJECT_LENGTH_OFFSET, 0)\n',
     '    store_ptr(gen, PYGENOBJECT_CODE_OFFSET, descriptor)\n'),
    ('maker', COPY, '    pcc_gc_share_run(arguments, given, 2, cells)\n'),
    ('caller', '    if len(frame_names) >= 1 << 20:\n        return False\n', ''),
    ('caller', '        if parameter.name in boxed:\n            return False\n', ''),
])
def test_another_change_asks_for_a_review(role, old, new):
    with pytest.raises(Unsupported):
        extract.translate(altered(role, old, new))
