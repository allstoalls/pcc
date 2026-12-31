from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_numeric_constructor_roots as source


def test_source_current():
    assert source.translate()==Path('pcc/proof/numeric_constructor_roots_source.py').read_text()


@pytest.mark.parametrize('old,new',[
    ('pcc_gc_store_root(method_slot, method)','pass'),
    ('if pcc_gc_publish_owned_root(instance_slot) != 0 or py_err_occurred() != 0:',
     'if py_err_occurred() != 0:'),
    ('pcc_gc_store_root(method_slot, null())\n    owner = _constructed_class',
     'pcc_gc_store_root(instance_slot, null())\n    owner = _constructed_class'),
    ('pcc_gc_root_move(result_slot, result)','pcc_gc_root_move(result, result_slot)'),
    ('py_tls_exc_swap_slot(ptr_add(roots, _DIRECT_CALL_ERROR * C_POINTER_SIZE))\n        pcc_gc_store_root(result, null())',
     'pcc_gc_store_root(result, null())\n        py_tls_exc_swap_slot(ptr_add(roots, _DIRECT_CALL_ERROR * C_POINTER_SIZE))'),
    ('pcc_gc_store_root(value_slot, null())\n        initialized: int =', 'initialized: int ='),
        ('return -1 if _direct_class_init(roots, sources, 1, owner) < 0 else 0', 'return _direct_class_init(roots, sources, 1, owner)'),
    ('    if pcc_gc_publish_owned_root(instance_slot) != 0 or py_err_occurred() != 0:\n        return -1\n    pcc_gc_store_root(method_slot, null())\n    owner = _constructed_class(load_ptr(instance_slot, 0), load_ptr(cls_slot, 0))\n    if ptr_is_null(owner) != 0:\n        return 0\n    if ptr_eq',
     '    if ptr_eq'),
    ('define_global_i32("pcc_direct_call_frame_map", 7)','define_global_i32("pcc_direct_call_frame_map", 6)'),
])
def test_changed_source_rejected(tmp_path,old,new):
    for name in source.PINS:shutil.copy2(source.ROOT/name,tmp_path/name)
    p=tmp_path/'py_class_special.py';s=p.read_text();assert old in s
    p.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):source.translate(tmp_path)


@pytest.mark.parametrize('name,old,new',[
    ('py_class_builtin_types.py','store_ptr(value_slot, 0, py_list_new(0))','store_ptr(instance_slot, 0, py_list_new(0))'),
    ('py_class_builtin_types.py','_instance_with_payload(load_ptr(cls_slot, 0), load_ptr(value_slot, 0)))','py_instance_new(load_ptr(cls_slot, 0)))'),
    ('py_class_create.py','load_ptr(callable_slot, 0), receiver_slot, sources, count, result_slot))\n            if direct <= 0:\n',
     'load_ptr(callable_slot, 0), receiver_slot, sources, count, result_slot))\n            if direct < 0:\n'),
    ('py_inherited_members.py','(ptr_is_null(load_ptr(method, _FUNC_SELF_OFFSET)) == 0\n            or (load_i32(',
     '((load_i32('),
])
def test_changed_callee_rejected(tmp_path,name,old,new):
    for file in source.PINS:shutil.copy2(source.ROOT/file,tmp_path/file)
    path=tmp_path/name;text=path.read_text();assert old in text
    path.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):source.translate(tmp_path)


def test_independent(tmp_path):
    certificate=tmp_path/'numeric-roots.cert'
    subprocess.run([sys.executable,'-m','pcc.proof','export',str(certificate),
                    'pcc/proof/numeric_constructor_roots.py','pcc/proof/eqsat_allocator.py',
                    'pcc/proof/root_transfer.py'],check=True)
    subprocess.run([sys.executable,'-m','pcc.proof.recheck',str(certificate)],check=True)
