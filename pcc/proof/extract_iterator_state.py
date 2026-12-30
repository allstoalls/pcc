"""Bind actual lazy iterator state transactions, snapshot use and bit reads."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_instance_payload_publication import translate as publication
from pcc.proof.extract_moved_owners import translate as moved
from pcc.proof.extract_unpack_roots import translate as unpack, FUNCTIONS as UNPACK_FUNCTIONS

ROOT=Path(extract.RUNTIME)
PINS={'py_iter.py': {'_state_word': '11c8a1b2485dbde9b40df5b8d94358332efc023280abe98e18bae906a7eb9bd5',
                '_state_snapshot': '91c1c26fa152269e0becf4d0160db89629295007c601b1dac658b2760c8cf733',
                '_state_set_int': '82a99086b0f0fef5364a8fab5b52c917dfab95e414031e3536105816b6e0b4e5',
                '_state_give': 'd3b23f0492ac0d866e491ece4b0e67e22ef7f83cd616d6a5b85d44ba87df1ddf',
                '_zip_next': '6d8e0299f29659a0aaf38bcb0b7c3c1d917a4b16fb10a53df0dd54f56c211743',
                '_zip_unpack': '899a2306f49ccff2d1a114d6256b3d3ce6e6f822a172ca65f2b9e1f1507797a2',
                '_enumerate_next': 'b4876d89db2e232282340565508d3cff34e0503583d7ac414eacf7aebd5090d6',
                '_reversed_next': 'a49af2875b9da845228e487eafad9df1a31aaea8536042e9dd1be7d595ba17ee',
                '_range_next': '1d3194495838143c7dbd82a166760a30aad8adf50677a53b2b94fd785ac28b7a',
                'py_range_small_numbers': '8ef41b09c4ddc8314b9a209dbd5f6e1af550a5ff6136ade00232835b4d0a8153',
                '_range_make': '34ae300ba2c221fdaa677fbc9f202a6bd1f5c04eea6dd42bef72fc24e7d5ec30',
                '_adapter_new': 'e7e80d0ffe455efe0a903b8b6a3a3ea5d5e8f22ad791521aa6248d29a2c50582',
                '_adapter_items': '676d70c125c6b35affe9c99b58541a5a4931d2c47cb303640df1c9f3dbd62568',
                '_adapter_end': '00fd95c8b348de8e9e2c82ddbb2151380519a1f36db8bcc07c41c9c748479755',
                '_range_iterator': 'e8f8ab306d3c0218e5d0120d2906813e77ac6e97eadefe6b4da9e369eacccd1d',
                '_map_or_zip_new': 'a70ad5ecb5ece57158420c9bf62998e5e59c282d838bba5558fb00e17e1ad5a9',
                '_enumerate_new': '18abdf25297694c9d757a2b00bf05df78edb675a1b6e36987dd4826c44975ef2',
                'py_filter_of': '0fa5266130fe80485b0d41213f60bc670d99e955dca4bd6e0cea112ea6ed4173',
                '_reversed_of': 'cbfb59e323d75787b776bcdca59cf74f2cc4fc5482d81aed6558effed125658e'},
 'py_class.py': {'py_instance_get_field': '070655340192d1b159dc56376c51429bcd495ddebad8b75720d2d786938b0afb',
                 '_field_read': '85497add20cfcad1197ee8e9f4e23390cddf8d419b098b3cd51e9cd7024d674e',
                 '_field_alone': '25976ffcade92f62e1ce64dedec762825e5ab00970d97a9b67dd9637bd4c5494',
                 '_instance_field_load': '498108c520475de6f00e1d405d362451348cc801d34a67b5abf2f1872f795034',
                 '_fields_lock_themselves': '42db361536e024c5c380b71f149ffd9da808e36ca7c42c483a1846d55f84f3d6',
                 'py_instance_new': '46b5b6ad8d46bdc081f1da2133c0c1aa06ed69e7da1b1117a2d33888bd3e9eca'},
 'py_obj.py': {'pcc_gc_store_field_ptr': '96dffc62aca59ec8499f702be81c03898055aeff2d1a675e3ecda70468046978',
               'pcc_gc_retain_alone': '0dec59e8e606b40377a37cd4020574f3b857e66d6e80cfe828ae5077dbbe70f1',
               'pcc_gc_retain_plan_prepare_locked': 'fe9f3eefdb7aacf48508955bf7861aed5afb5c098620171deb6987fd7b9c238b',
               'pcc_gc_retain_plan_finish': '263a29a3baf36d00dd0e09980be0fdf0395231071adf8c3f95551c3946885205'},
 'py_list.py': {'pcc_list_item_alone': '5745e38b670506a1a652d64e27d53f56d1f264ee2b9ca5286e377edb8e6ec26c',
                '_is_list_alone': '543457a05eb4e0c67298d06a12f869f3f0b24f67a4ef49b5c8cf72b277d8a9b0'}}

def translate(root=ROOT):
    root=Path(root)
    for file,pins in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{n:("function",n) for n in pins})
        for n,digest in pins.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported iterator state: "+n)
    tree=ast.parse((root/"py_iter.py").read_text())
    for declaration in (
        'pcc_class_instance_field_load = extern("pcc_class_instance_field_load", (c_ptr, c_int64, c_ptr), c_int64)',
        'pcc_gc_store_field_ptr = extern("pcc_gc_store_field_ptr", (c_ptr, c_ptr, c_ptr), c_void)',
    ):
        expected=normalized(ast.parse(declaration).body[0])
        if sum(normalized(n)==expected for n in tree.body)!=1:
            raise ValueError("unsupported iterator state ABI: "+declaration)
    # All direct bit observations are scalar fields; the actual consumers
    # are pinned above, so an observed heap word must not be dereferenced.
    # Source edges are loaded through the owned field snapshot instead.
    found=[]
    for fn in tree.body:
        if not isinstance(fn,ast.FunctionDef):
            continue
        for n in ast.walk(fn):
            if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in (
                "_state_word","_state_snapshot","_state_give","_state_set_int"):
                found.append((fn.name,n.func.id,ast.unparse(n.args[1])))
    if sorted(found)!=sorted([
        ("_zip_next","_state_snapshot","_STATE_SOURCE"),
        ("_zip_unpack","_state_snapshot","_STATE_SOURCE"),
        ("_enumerate_next","_state_snapshot","_STATE_SOURCE"),
        ("_enumerate_next","_state_word","_STATE_AT"),
        ("_enumerate_next","_state_set_int","_STATE_AT"),
        ("_reversed_next","_state_word","_STATE_AT"),
        ("_reversed_next","_state_set_int","_STATE_AT"),
        ("_map_or_zip_new","_state_give","_STATE_SOURCE"),
        ("_map_or_zip_new","_state_give","_STATE_STRICT"),
        ("_map_or_zip_new","_state_give","_STATE_FN"),
        ("py_filter_of","_state_give","_STATE_SOURCE"),
        ("py_filter_of","_state_give","_STATE_FN"),
        ("_enumerate_new","_state_give","_STATE_SOURCE"),
        ("_enumerate_new","_state_give","_STATE_AT"),
        ("_reversed_of","_state_give","_STATE_SOURCE"),
        ("_reversed_of","_state_give","_STATE_AT"),
        ("_range_make","_state_set_int","_RANGE_FIELD_START"),
        ("_range_make","_state_set_int","_RANGE_FIELD_STOP"),
        ("_range_make","_state_set_int","_RANGE_FIELD_STEP"),
        ("_range_make","_state_set_int","_RANGE_FIELD_LEN"),
        ("py_range_small_numbers","_state_word","_RANGE_FIELD_START"),
        ("py_range_small_numbers","_state_word","_RANGE_FIELD_STOP"),
        ("py_range_small_numbers","_state_word","_RANGE_FIELD_STEP"),
        ("py_range_small_numbers","_state_word","_RANGE_FIELD_LEN"),
        ("_range_next","_state_word","_STATE_AT"),
        ("_range_next","_state_word","_STATE_STEP"),
        ("_range_next","_state_word","_STATE_LEFT"),
        ("_range_next","_state_set_int","_STATE_AT"),
        ("_range_next","_state_set_int","_STATE_LEFT"),
    ]):
        raise ValueError("unaccounted iterator state access")
    proof=Path(__file__).parent
    if publication(root)!=(proof/"instance_payload_publication_source.py").read_text():
        raise ValueError("stale iterator state field dependency")
    if moved({f:(root/f).read_text() for f in ("py_tuple.py","py_list.py","py_iter.py")})!=(proof/"moved_owners_source.py").read_text():
        raise ValueError("stale iterator state transfer dependency")
    if unpack({n:(root/f).read_text() for n,f in UNPACK_FUNCTIONS.items()})!=(proof/"unpack_roots_source.py").read_text():
        raise ValueError("stale iterator state unpack dependency")
    return '"""Iterator state field ownership, with a valid live receiver and slot.\n\nThe concrete source snapshot owns a counted heap reference independently\nof the receiver\'s field. Null and tagged values own no count; an immediate\nobservation is used only for tag tests and decoding. The source holds a\nstable internal tuple while traversing it. Field publication, scalar\nreplacement and collector traversal use the same instance transaction.\nLogical concurrent next() ordering is not a premise or a conclusion.\n"""\nfrom __future__ import annotations\nfrom pcc.proof.runtime import Bool, Nat\n\ndef units(present:Bool)->Nat:\n    return 1 if present else 0\n\ndef before_snapshot(outside:Nat,present:Bool)->Nat:\n    return outside+units(present)\n\ndef after_snapshot(outside:Nat,present:Bool)->Nat:\n    return outside+units(present)+units(present)\n\ndef after_replacement(outside:Nat,present:Bool)->Nat:\n    return outside+units(present)\n\ndef after_release(outside:Nat)->Nat:\n    return outside\n\ndef snapshot_releases(acquired:Bool)->Nat:\n    return units(acquired)\n\ndef scalar_prepare(outside:Nat,old_counted:Bool)->Nat:\n    return outside+units(old_counted)\n\ndef scalar_finish(outside:Nat)->Nat:\n    return outside\n\ndef reader_uses_stripe(alone:Bool,immediate:Bool,containers:Bool)->Bool:\n    if alone or immediate:\n        return False\n    return containers\n'

if __name__=="__main__":
    sys.stdout.write(translate())
