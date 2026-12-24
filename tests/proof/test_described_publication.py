"""Source-bound allocation/publication ordering and failure counterexamples."""
from pathlib import Path
import pytest
from pcc.proof import extract_described_publication as extract
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent


def test_publication_extraction_is_current():
    assert (PROOF/'described_publication_source.py').read_text()==extract.translate()


def test_publication_theorems_check():
    path=str(PROOF/'described_publication.py')
    session=Session();session.check_file(path);confirm_natively(path)


def altered(tmp_path, owner, before, after):
    source=extract.OBJECTS if owner=='objects' else extract.BACKEND
    text=source.read_text()
    name='pcc_gc_described_alloc_into_root' if owner=='objects' else 'pcc_gc_pointer_register_raw_into_root'
    first=text.index('def '+name+'(');last=text.index('\n\n@c_abi_export',first)
    part=text[first:last];assert part.count(before)==1
    path=tmp_path/source.name;path.write_text(text[:first]+part.replace(before,after)+text[last:])
    return {owner:path}


@pytest.mark.parametrize('owner,before,after', [
    ('objects','    store_i64(obj,PYOBJECTHEADER_REFCOUNT_OFFSET,1)','    store_i64(obj,PYOBJECTHEADER_REFCOUNT_OFFSET,2)'),
    ('objects','        store_ptr(output,0,obj)\n        pcc_thread_no_park_exit()','        pcc_thread_no_park_exit()\n        store_ptr(output,0,obj)'),
    ('backend','    if result == 1:\n        store_ptr(output,0,o)\n    _object_graph_unlock()','    _object_graph_unlock()\n    if result == 1:\n        store_ptr(output,0,o)'),
    ('backend','    if result == 1:\n        store_ptr(output,0,o)','    if result == 0:\n        store_ptr(output,0,o)'),
])
def test_wrong_publication_has_no_proof(tmp_path,owner,before,after):
    changed=extract.translate(**altered(tmp_path,owner,before,after));assert changed!=extract.translate()
    session=Session();session._check_source('<mutant>','pcc.proof.described_publication_source',changed)
    with pytest.raises(CheckError) as rejected:session.load('pcc.proof.described_publication')
    assert Path(rejected.value.path).name=='described_publication.py'


def test_geometry_query_cannot_disappear(tmp_path):
    change=altered(tmp_path,'objects','    small_class: int = pcc_allocator_size_class(size)\n','')
    with pytest.raises(ValueError,match='unsupported publication geometry prefix'):extract.translate(**change)
