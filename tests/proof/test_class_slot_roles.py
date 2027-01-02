"""Class/instance role and terminal-owner source controls."""
import ast
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_class_slot_roles as extract

PROOF=Path(extract.__file__).parent

def test_current_projection():
    assert extract.translate()==(PROOF/"class_slot_roles_source.py").read_text()

@pytest.mark.parametrize("file,name,old,new",[
    ("freestanding_gc_object_slots.py","pcc_gc_visit_object_slots_slice",
     "role = 2","role = 3"),
    ("freestanding_gc_object_slots.py","pcc_gc_visit_object_slots_slice",
     "total = n_bases + n_mro + n_methods + 3","total = n_bases + n_mro + n_methods + 2"),
    ("py_class_create.py","py_class_dealloc","py_decref(base)","py_incref(base)"),
    ("py_class_create.py","_class_new_body",
     "store_i32(c, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET, inst_size + C_POINTER_SIZE)",
     "store_i32(c, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET, inst_size + 2 * C_POINTER_SIZE)"),
    ("py_class.py","_instance_reserved_owner_slot",
     "PYINSTANCEOBJECT_FIELDS_OFFSET + n_fields * C_POINTER_SIZE",
     "PYINSTANCEOBJECT_FIELDS_OFFSET + (n_fields+1) * C_POINTER_SIZE"),
])
def test_changed_role_or_layout_rejected(tmp_path,file,name,old,new):
    for p in extract.ROOT.glob("*.py"):
        if p.name!=file:
            (tmp_path/p.name).symlink_to(p)
    text=(extract.ROOT/file).read_text()
    node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name==name)
    lines=text.splitlines(keepends=True)
    body="".join(lines[node.lineno-1:node.end_lineno])
    assert old in body
    (tmp_path/file).write_text("".join(lines[:node.lineno-1])+body.replace(old,new,1)+"".join(lines[node.end_lineno:]))
    with pytest.raises(ValueError,match="unsupported class slot"):
        extract.translate(tmp_path)


def test_independent_certificate(tmp_path):
    cert=tmp_path/"class-slot-roles.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"class_slot_roles.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*command],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=120)
        assert r.returncode==0,(r.stdout,r.stderr)
