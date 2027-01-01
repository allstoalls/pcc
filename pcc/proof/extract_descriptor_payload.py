"""Pin the actual descriptor snapshot, lazy admission, and synchronized field operations."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_instance_payload_publication import translate as publication

ROOT=Path(extract.RUNTIME)
PINS={'py_descriptor_members.py': {'_payload_slot': 'c4b59ba7424f37e24672dece9787e1ca61e3ae3ded18dad9cc0a1077a3dcf980',
                              '_load_held': 'd6413c4dd31d9a38a83294fca3c5a514265e130e9bd167af75cf3a3a4e3904e9',
                              'pcc_descriptor_owned': '380945a6bc5d3419cc705fb653bb7a464289f9d70af0e71562caa44de057d15d',
                              'pcc_descriptor_behind_owned': '0dc0f69762a7dd823575b4ee5b500d5e6ce01aea4aee54979eb42959dcbe5d2c',
                              '_init': '0a4bccb3a18b1bbd3d18d0465414f4157dc866a7d188433b30cdfcc5be0473b2',
                              '_new': 'ff82e9f51ed44f1d687778159839317a8bbdd3e01e26d7c8d8910f534780bd14',
                              '_entry': '8339124398b1462c37d084303239d05cd0377dc201477a7dedd144590186ed78',
                              '_replace': 'fba00a311b5b716fcd6b734862ab433cf134c3e3555aaf14d767814406ef7d81'},
 'py_slot_members.py': {'_slot_access': '5fded571b9bf45f5a521a45dc300c470fe2352c72f7978ba95906302f6ace199'},
 'py_class_members.py': {'_property_own_name': 'd83f6ad109538e5a7b55822014ca8e373f7c88a36b463592e536d84abf7fbeaa'},
 'py_capi_type_runtime.py': {'pcc_capi_property_payload_slot': 'bd84eb201f18a4bba546d75d6a5918671304f4cab4f1093c59127a8e00ce164e'},
 'py_class.py': {'_instance_field_load': '498108c520475de6f00e1d405d362451348cc801d34a67b5abf2f1872f795034',
                 '_fields_lock_themselves': '42db361536e024c5c380b71f149ffd9da808e36ca7c42c483a1846d55f84f3d6',
                 '_instance_builtin_payload_slot': '23f75f0d399c037b9c580803c113445170b30c9f1317142d559508d55be84599'},
 'py_obj.py': {'pcc_gc_store_field_ptr_if_empty': 'b7cfb1b107207814ff71b9164305d5418535feb433c9bead6c803d79a027b676',
               'pcc_gc_store_field_ptr': '96dffc62aca59ec8499f702be81c03898055aeff2d1a675e3ecda70468046978',
               'pcc_gc_store_ptr_plan_commit_locked': 'ad7964b88c187720bc4febfde20b2aefb2f8abf2be3a9a21a35f2384857dd086',
               '_pcc_gc_store_plan_commit_locked': 'b0b44869f07ab62ff016a45231edeb5750a95e5a9b6df0d12ad977419cccc567',
               'pcc_gc_store_ptr_plan_finish': 'ebb86c721bac22ff1931966db6a7117deebed6de76a8be05501e30e881ce6426',
               '_pcc_gc_store_plan_finish': 'd3519bc9b2c44ad29acf1618c1f5435f9ff2ff74dd58e5df5fea17bff1d9f5e5',
               'pcc_gc_retain_plan_prepare_locked': 'fe9f3eefdb7aacf48508955bf7861aed5afb5c098620171deb6987fd7b9c238b',
               'pcc_gc_retain_plan_finish': '263a29a3baf36d00dd0e09980be0fdf0395231071adf8c3f95551c3946885205',
               'pcc_gc_retain_alone': '0dec59e8e606b40377a37cd4020574f3b857e66d6e80cfe828ae5077dbbe70f1'}}

def translate(root=ROOT):
    root=Path(root)
    for file,pins in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{n:("function",n) for n in pins})
        for n,digest in pins.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported descriptor payload: "+n)
    for file,declarations in {
        "py_descriptor_members.py":(
            'pcc_class_instance_field_load = extern("pcc_class_instance_field_load", (c_ptr, c_int64, c_ptr), c_int64)',
            'pcc_gc_store_field_ptr_if_empty = extern("pcc_gc_store_field_ptr_if_empty", (c_ptr, c_ptr, c_ptr), c_int64)',
            'pcc_gc_store_field_ptr = extern("pcc_gc_store_field_ptr", (c_ptr, c_ptr, c_ptr), c_void)',
        ),
        "py_slot_members.py":(
            'pcc_descriptor_behind_owned = extern("pcc_descriptor_behind_owned", (c_ptr, c_ptr), c_ptr)',
        ),
        "py_class_members.py":(
            'pcc_descriptor_owned = extern("pcc_descriptor_owned", (c_ptr, c_int64), c_ptr)',
            '_instance_field_load = extern("pcc_class_instance_field_load", (c_ptr, c_int64, c_ptr), c_int64)',
        ),
    }.items():
        body=ast.parse((root/file).read_text()).body
        for declaration in declarations:
            expected=normalized(ast.parse(declaration).body[0])
            if sum(normalized(n)==expected for n in body)!=1:
                raise ValueError("unsupported descriptor payload ABI: "+declaration)
    # Tie the owned snapshot to the only declared runtime consumers, including
    # the non-descriptor pass-through which also returns a retained reference.
    calls=[]
    for path in root.glob("*.py"):
        text=path.read_text()
        if "pcc_descriptor_owned" not in text and "pcc_descriptor_behind_owned" not in text:
            continue
        for fn in ast.parse(text).body:
            if not isinstance(fn,ast.FunctionDef):
                continue
            for node in ast.walk(fn):
                if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in (
                        "pcc_descriptor_owned","pcc_descriptor_behind_owned"):
                    calls.append((path.name,fn.name,node.func.id))
    if sorted(calls)!=sorted([
        ("py_descriptor_members.py","pcc_descriptor_behind_owned","pcc_descriptor_owned"),
        ("py_descriptor_members.py","_entry","pcc_descriptor_owned"),
        ("py_slot_members.py","_slot_access","pcc_descriptor_behind_owned"),
        ("py_class_members.py","_property_own_name","pcc_descriptor_owned"),
        # A property subclass of an extension reads and writes through the
        # snapshot and gives it back after the call.
        ("py_capi_type_runtime.py","pcc_capi_property_get","pcc_descriptor_owned"),
        ("py_capi_type_runtime.py","pcc_capi_property_set","pcc_descriptor_owned"),
    ]):
        raise ValueError("unaccounted descriptor snapshot consumer")
    # Recheck the real field publication/instance scan and frozen geometry.
    if publication(root)!=(Path(__file__).parent/"instance_payload_publication_source.py").read_text():
        raise ValueError("stale descriptor publication dependency")
    return '"""Counted ownership projection for a valid descriptor subclass payload.\n\nThe receiver and slot identity are held valid. The field transaction makes\nthe empty check and successful retain/publication indivisible. A reader\nreturns its own reference, and replacing the slot transfers only the slot\nowner, not the reader\'s reference. Valid refcounts and mutual exclusion\nof the actual lock are premises.\n"""\nfrom __future__ import annotations\nfrom pcc.proof.runtime import Bool, Nat\n\ndef units(present:Bool)->Nat:\n    return 1 if present else 0\n\ndef installs(bound:Bool,valid:Bool)->Bool:\n    if bound:\n        return False\n    return valid\n\ndef bound_after(bound:Bool,valid:Bool)->Bool:\n    if bound:\n        return True\n    return valid\n\ndef reader_held(outside:Nat,slot:Bool)->Nat:\n    return outside+units(slot)+units(slot)\n\ndef reader_after_replacement(outside:Nat,slot:Bool)->Nat:\n    return outside+units(slot)\n\ndef reader_finished(outside:Nat)->Nat:\n    return outside\n\ndef candidate_after_first_install(outside:Nat)->Nat:\n    return outside+2\n\ndef candidate_after_lost_install(outside:Nat)->Nat:\n    return outside\n'

if __name__=="__main__":
    sys.stdout.write(translate())
