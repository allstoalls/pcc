"""Bind module instance namespace transfers to the production field ABI."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_instance_payload_publication import translate as publication
from pcc.proof.extract_module_registry import translate as registry

ROOT=Path(extract.RUNTIME)
PINS={'py_compiled_module_runtime.py': {'_create_module_object': '925dfce8188ad27d5fd5154d2cbbc427717000f11d65921aefd607f6bfcec0af',
                                   '_leave_globals': '798c945b0acd9a36c9e728205f4e01151de16c423dd8e1a96c9784e702a699e2',
                                   '_take_globals': '5fdad319d33322caf9bcddb8777a2817bb0b2b2b31083dd68112843cb19a688b',
                                   'py_linked_module_exec': '5f42c279f563fc20d34a338cee1a469edec27a6cdc20a9e7abe725e016a9188b',
                                   '_create_compiled_module': '0588a04e4d0f9d038ec08048a7c89696bb308faf2b582513148df1dc2f0d3bf5',
                                   '_compiled_module_import_into': 'e951c791efa8374f31ef849df0ad3e95ea1b70e9ccd87a61da837401947b146f',
                                   'py_linked_module_import': 'da7a2a363217ecc4ce12661ef5f1e272652b78b882357ade3b5feacfb7446cbf',
                                   'py_linked_module_new': 'a51b8bbfba92c9cde94f9b2776f9cb61389a83d5dd51dceb157de05de0684d26',
                                   '_publish_main_module': '45cda598420a013fb3dc25309f136a68bfac62eb33a3dc886a2eea304a7440ed',
                                   '_remember_module': '0a6ba0e0f79823847b0f51542114171c165932dab6ecb8be79dba2809967e6d1'},
 'py_module_attrs_runtime.py': {'py_module_object_stream': 'f1e7f32f855f9b180313d6d893f588d39b011041d635275e332e4dcda9db63a9',
                                '_sys_modules_drop': '1c2690a05e6a0db0e851e84fe5e1c9dd6f2224a7475c2f97cc89380a853875b1',
                                '_sys_modules_finish': '2045e63dd392084d0ff58348eaa4fbb1213951d83a9703a221c57304589a41e5',
                                'py_module_attrs_dict': 'e692810fa158676cec9fa9996b5a8b951db4fc9f73fcdeb06341d8961c848460',
                                '_module_ensure': 'e7cdf1f2a59f523cdd3dadb241487a4887ef6234bb288920803bf39750f2ce8d',
                                '_module_find': '3422e95f45c9af0cacbed1920554764fbb51560a02cf98b3ccdb5bcd6ba9d583'},
 'py_class.py': {'_instance_field_load': '498108c520475de6f00e1d405d362451348cc801d34a67b5abf2f1872f795034',
                 '_fields_lock_themselves': '42db361536e024c5c380b71f149ffd9da808e36ca7c42c483a1846d55f84f3d6',
                 'py_instance_new': '46b5b6ad8d46bdc081f1da2133c0c1aa06ed69e7da1b1117a2d33888bd3e9eca'},
 'py_obj.py': {'pcc_gc_store_field_ptr': '96dffc62aca59ec8499f702be81c03898055aeff2d1a675e3ecda70468046978',
               'pcc_gc_retain_alone': '0dec59e8e606b40377a37cd4020574f3b857e66d6e80cfe828ae5077dbbe70f1',
               'pcc_gc_retain_plan_prepare_locked': 'fe9f3eefdb7aacf48508955bf7861aed5afb5c098620171deb6987fd7b9c238b',
               'pcc_gc_retain_plan_finish': '263a29a3baf36d00dd0e09980be0fdf0395231071adf8c3f95551c3946885205'}}

def translate(root=ROOT):
    root=Path(root)
    for file,pins in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{n:("function",n) for n in pins})
        for n,digest in pins.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported module namespace: "+n)
    for file,declarations in {
        "py_compiled_module_runtime.py":(
            'pcc_class_instance_field_load = extern("pcc_class_instance_field_load", (c_ptr, c_int64, c_ptr), c_int64)',
            'pcc_gc_store_field_ptr = extern("pcc_gc_store_field_ptr", (c_ptr, c_ptr, c_ptr), c_void)',
        ),
        "py_module_attrs_runtime.py":(
            'pcc_class_instance_field_load = extern("pcc_class_instance_field_load", (c_ptr, c_int64, c_ptr), c_int64)',
        ),
    }.items():
        body=ast.parse((root/file).read_text()).body
        for declaration in declarations:
            expected=normalized(ast.parse(declaration).body[0])
            if sum(normalized(n)==expected for n in body)!=1:
                raise ValueError("unsupported module namespace ABI: "+declaration)
    # Check compiled-module field access inventory, not all arbitrary module
    # readers or the entire name-cache/in-flight import protocol.
    found=[]
    for file in ("py_compiled_module_runtime.py","py_module_attrs_runtime.py"):
        for fn in ast.parse((root/file).read_text()).body:
            if not isinstance(fn,ast.FunctionDef):
                continue
            for n in ast.walk(fn):
                if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and any(
                    isinstance(v,ast.Name) and v.id=="PYINSTANCEOBJECT_FIELDS_OFFSET"
                    for v in ast.walk(n)):
                    if n.func.id in ("pcc_class_instance_field_load","pcc_gc_store_field_ptr","pcc_gc_load_ptr","pcc_gc_store_ptr"):
                        found.append((file,fn.name,n.func.id))
    if sorted(found)!=sorted([
        ("py_compiled_module_runtime.py","_create_module_object","pcc_gc_store_field_ptr"),
        ("py_compiled_module_runtime.py","_leave_globals","pcc_class_instance_field_load"),
        ("py_compiled_module_runtime.py","_leave_globals","pcc_gc_store_field_ptr"),
        ("py_compiled_module_runtime.py","_take_globals","pcc_class_instance_field_load"),
        ("py_compiled_module_runtime.py","_take_globals","pcc_gc_store_field_ptr"),
        ("py_compiled_module_runtime.py","py_linked_module_exec","pcc_class_instance_field_load"),
        ("py_module_attrs_runtime.py","py_module_object_stream","pcc_class_instance_field_load"),
    ]):
        raise ValueError("unaccounted module namespace reader/writer")
    if registry(root)!=(Path(__file__).parent/"module_registry_source.py").read_text():
        raise ValueError("stale module namespace registry dependency")
    if publication(root)!=(Path(__file__).parent/"instance_payload_publication_source.py").read_text():
        raise ValueError("stale module namespace publication dependency")
    return '"""Ownership projection for a valid module instance namespace field.\n\nThe registry namespace stays owned for the operation, the receiver is live,\nand all observed instance slots are valid. A retained snapshot and the\nfield\'s owner are separate units. The old and new objects can also alias.\nThe import protocol and dictionary copying are independent premises.\n"""\nfrom __future__ import annotations\nfrom pcc.proof.runtime import Bool, Nat\n\ndef units(present:Bool)->Nat:\n    return 1 if present else 0\n\ndef total(outside:Nat,field:Bool,snapshot:Bool)->Nat:\n    return outside+units(field)+units(snapshot)\n\ndef old_before(outside:Nat,present:Bool)->Nat:\n    return total(outside,present,False)\n\ndef old_after_snapshot(outside:Nat,present:Bool)->Nat:\n    return total(outside,present,present)\n\ndef old_after_swap(outside:Nat,present:Bool)->Nat:\n    return total(outside,False,present)\n\ndef old_after_drop(outside:Nat)->Nat:\n    return total(outside,False,False)\n\ndef alias_after_swap(outside:Nat)->Nat:\n    return total(outside,True,True)\n\ndef alias_after_drop(outside:Nat)->Nat:\n    return total(outside,True,False)\n\ndef new_prepared(outside:Nat)->Nat:\n    return outside+1\n\ndef new_published(outside:Nat)->Nat:\n    return total(outside,True,False)\n\ndef reader_uses_stripe(alone:Bool,immediate:Bool,containers:Bool)->Bool:\n    if immediate or alone:\n        return False\n    return containers\n'

if __name__=="__main__":
    sys.stdout.write(translate())
