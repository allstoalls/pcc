"""The ordinary list's item pointer is canonically inline or external."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_core_slot_slices
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function

PROOF=Path(extract.__file__).parent
RUNTIME=Path(extract.RUNTIME)


def test_actual_list_creation_and_growth_storage_binding():
    assert extract_core_slot_slices.translate()==(PROOF/"core_slot_slices_source.py").read_text()
    source=ast.parse((RUNTIME/"py_list.py").read_text())
    init=ast.unparse(function(source,"_list_allocate_unpublished"))
    assert "store_ptr(l, PYLISTOBJECT_ITEMS_OFFSET, ptr_add(l, PYLISTOBJECT_SIZE))" in init
    assert "items = malloc(cap * stride)" in init
    assert "store_ptr(l, PYLISTOBJECT_ITEMS_OFFSET, items)" in init
    for name,owner in (("_grow_if_needed","l"),("_append_grow_gc0","lst")):
        body=ast.unparse(function(source,name))
        copy=body.index("memmove(new_items, old_items,")
        publish=body.index(f"store_ptr({owner}, PYLISTOBJECT_ITEMS_OFFSET, new_items)")
        clear=body.index("memset(old_items, 0, 4 * C_POINTER_SIZE)")
        release=body.index("free(old_items)",clear)
        fn=function(source,name)
        assert any(isinstance(n,ast.If) and ast.unparse(n.test)=="old_inline == 0" and
                   any(ast.unparse(x)=="free(old_items)" for x in n.body) for n in ast.walk(fn))
        assert copy<publish<clear<release
        assert f"ptr_eq(old_items, ptr_add({owner}, PYLISTOBJECT_SIZE))" in body
    abi=ast.parse((RUNTIME/"py_abi_constants.py").read_text())
    assert any(isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="PYLISTOBJECT_SIZE" for t in n.targets) and
               ast.literal_eval(n.value)==40 for n in abi.body)


def test_independent_list_storage_identity(tmp_path):
    cert=tmp_path/"list-storage-identity.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_list_storage_identity.py"),str(PROOF/"gc_list_storage_retarget.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
