"""The table publication theorem covers the actual non-null write paths."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function

PROOF=Path(extract.__file__).parent
RUNTIME=Path(extract.RUNTIME)


def publication_sites(tree,field):
    return {f.name for f in tree.body if isinstance(f,ast.FunctionDef) and any(
        isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=="store_ptr" and
        len(n.args)==3 and ast.unparse(n.args[1])==field and ast.unparse(n.args[2])!="null()"
        for n in ast.walk(f))}


def test_all_public_table_backing_writes_are_bound():
    d=ast.parse((RUNTIME/"py_dict.py").read_text())
    s=ast.parse((RUNTIME/"py_set.py").read_text())
    assert publication_sites(d,"PYDICTOBJECT_ENTRIES_OFFSET")==\
        {"_dict_with_tables","_dict_first_tables","_rehash","py_dict_clear","_dict_take_tables"}
    assert publication_sites(s,"40")=={"_rehash","py_set_new","_set_call_replace_capacity"}
    kept=ast.unparse(function(d,"_dict_keep_entries"))
    assert "indices = _tables_room(capacity)" in kept and "out = _tables_entries(indices, capacity)" in kept
    take=ast.unparse(function(d,"_dict_take_tables"))
    assert take.index("store_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET")<take.index("free(old_indices)")
    for name in ("_dict_fromkeys_plain","_dict_update_plain"):
        caller=function(d,name)
        assert any(isinstance(n,ast.If) and "_dict_take_tables(d, kept)" in ast.unparse(n.test) and
                   any(isinstance(x,ast.Return) and ast.unparse(x.value)=="1" for x in n.body)
                   for n in ast.walk(caller))
    # A dict's entries are in one piece of memory with its index slots.
    for tree,freed in ((d,"free(old_indices)"),(s,"free(old_entries)")):
        assert freed in ast.unparse(function(tree,"_rehash"))


def test_independent_table_storage_transition(tmp_path):
    cert=tmp_path/"table-storage.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_external_table_storage_ownership.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
