"""Bind the private module namespace registry's actual publication and setdefault paths."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={'py_module_attrs_runtime.py': {'_module_attrs_mutex': '2012fc3cac88c822791c2462d3b6b4f50ff1f0e1a1254e0feabb9383ad424d69',
                                '_module_cache': 'bb7c8e8a3af30701fe405b951982c804098de9cf78b149a93d9cf0d51d347a94',
                                '_module_find': '3422e95f45c9af0cacbed1920554764fbb51560a02cf98b3ccdb5bcd6ba9d583',
                                '_module_insert': 'e3f84ae10a216dfc62ad8bf46fd367d734ac562bdf447e958d36f6b3ed0c8a70',
                                '_module_ensure': 'e7cdf1f2a59f523cdd3dadb241487a4887ef6234bb288920803bf39750f2ce8d',
                                'py_module_attrs_dict': 'e692810fa158676cec9fa9996b5a8b951db4fc9f73fcdeb06341d8961c848460',
                                'py_module_namespace_of_file': '0d5ade1ffbd26ac55ef0721c09c45f8a82d0ee2ab831880578bca611af098c44',
                                '_sys_modules_drop': '1c2690a05e6a0db0e851e84fe5e1c9dd6f2224a7475c2f97cc89380a853875b1',
                                '_sys_modules_finish': '2045e63dd392084d0ff58348eaa4fbb1213951d83a9703a221c57304589a41e5',
                                '_module_name_key': '521ef112f9d30d70024c66b1fa3f00b945b91cdf8d0d7994e8f3405d4c79cf10',
                                '_name_entry': '17e7f824f820fab0aa893b55a43e9985c7d683e464abe2cdfea1fc2fdf29c52d',
                                '_name_entry_publish': 'b9cd227534f83ba474c9444d1a99ab753e1c5be2e5f98f20ba07555f6f06731f',
                                '_name_entry_retire': 'b61bc28d5cd11c5b7d94a31966db20393e97019514dfc53db92ba3846c7e93ab',
                                '_name_table_grow': 'b4f273e02216f0ae1c12c0db3da5bf83cd31158a6fab9d29a2c6d1f363fc3589'},
 'py_dict.py': {'py_dict_setdefault_slots': '5e1506ddd1781ac4f652d8bab8501a8889ff4a792bf760ace6a5ed3e370777d1',
                '_dict_set_gc0_locked': 'ad34848225237b4fcbf7f78a226827e249142c73c3d0e0367b4ef0986c64660b',
                '_dict_slot_set_bound': '17e0647bcef39457a2a43d57eae299f8da639ebb1470cb7fb25bfe9941ea7449',
                '_dict_slot_set_core': 'fd19e17c38fd8e7672687871860cc6a49837d98551033259ad5910ee3f84d70c',
                '_dict_insert_rooted_slot': '3c2b96980e20db7528b727063bd4590b330f93aaaf11f979b1d9efe78032e936',
                '_dict_hashed_slots': 'a923aad57480105c4aac31924a10399ea68d4135190f9e05892b1e16133210be',
                '_dict_hashed_slots_done': '12ce7e8d7d1b2c098de6b5c1b26e710cea9d69918a9506ebf0cac8e3a5163653',
                '_dict_same_tables_locked': 'c562604b34d69e2b10b048180d644f7ab011341d010758baf007767034188ed8',
                '_dict_probe_fast0': 'd643a36adc916cb80129b30847b53e3f3aed6ba388f4f1c3773a8b2ada41e91f',
                '_dict_probe_rounds': 'c1f93dece77a42abcf5aa749b03e93546541d77cc3f896c929b458d5474f06a3',
                '_dict_graph_table_lock': '86699a22b3e6e4ee33723664e5913490f5348cacb0682ad4acc737a45f8b0075',
                '_dict_graph_table_unlock': 'd7bab6b9dd744e7cab105d74a5b13cd74d9be6d6cbe9b54fd401c965da47026f',
                '_dict_table_lock': '8519bd84aa68f58ddaf0522ef72639d5b32a5964b053b3a72165753b3a9b798f',
                '_dict_table_unlock': '1dca820d0416ff262496495e4243d01e260aeafcecaff00801b690e73cdaa232'},
 'freestanding_gc_root_registry.py': {'pcc_gc_scheduler_root_register_handle': 'd95bdd0851e9cc4c025eb422bddfd790c383e7b6114ee530b8524516d17508bf',
                                      '_scheduler_root_node_take': 'e4d6193ec832d667dd69794944e95a415558a74faf5cdfc30bd2227565ab8643',
                                      '_scheduler_root_spin_acquire': 'e481ff38c7cd0517920d1bfd03d933bf1992002b00771ecbf7b4401de0f4aa40',
                                      '_scheduler_root_spin_release': 'a10af0c555656959240ea4a3d898619b8df6ed2f2636320e02350abbbfa505dc',
                                      '_scheduler_root_link': '08a7bdf70477f6fc0925660fb32f887134682137bb18ec751202f161291bfabf',
                                      'pcc_gc_scheduler_root_link_locked': '312bc45cc652f3bf0d9abbb6b77db92c13ec4d731eedeeedaaddfe4fb3f5db72'}}

def translate(root=ROOT):
    root=Path(root)
    for file,pins in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{n:("function",n) for n in pins})
        for n,digest in pins.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported module registry: "+n)
    tree=ast.parse((root/"py_module_attrs_runtime.py").read_text())
    for declaration in (
        'py_dict_setdefault_slots = extern("py_dict_setdefault_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)',
        'pcc_gc_scheduler_root_register_handle = extern("pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr)',
        'define_global_ptr_null("pcc_module_attrs_cache")',
        'define_global_ptr_null("pcc_module_attrs_root_handle")',
        'define_global_i64("pcc_module_attrs_mutex_bits", 0)',
    ):
        expected=normalized(ast.parse(declaration).body[0])
        if sum(normalized(n)==expected for n in tree.body)!=1:
            raise ValueError("unsupported module registry declaration: "+declaration)
    # The raw cache is not exposed as a mutable application dictionary.
    # Only the pinned lookup, insertion and read-only file lookup consume
    # it. No other runtime file may name the publication roots.
    symbols=("pcc_module_attrs_cache","pcc_module_attrs_root_handle","pcc_module_attrs_mutex_bits")
    for path in root.glob("*.py"):
        if path.name!="py_module_attrs_runtime.py" and any(symbol in path.read_text() for symbol in symbols):
            raise ValueError("unaccounted module registry global consumer: "+path.name)
    calls=[]
    for fn in tree.body:
        if not isinstance(fn,ast.FunctionDef):
            continue
        for n in ast.walk(fn):
            if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in (
                    "_module_cache","_module_insert"):
                calls.append((fn.name,n.func.id))
    if sorted(calls)!=sorted([
        ("_module_find","_module_cache"),("_module_ensure","_module_cache"),
        ("_module_ensure","_module_insert"),("py_module_namespace_of_file","_module_cache"),
    ]):
        raise ValueError("unaccounted module registry consumer")
    return '"""Stable namespace registry publication and retained result projection.\n\nA valid exact dict receives an exact string key and valid owned candidate;\nthe serialized lookup/insert transaction preserves an existing value.\nThe private registry is never exposed for mutation or replacement. The\ncache mutex guards the empty slot, whose registered physical root gains\nthe candidate\'s reference before any successful read. The name-key\ndirectory\'s published entry remains live. These are scoped premises, not\nan arbitrary dictionary or platform memory-ordering proof.\n"""\nfrom __future__ import annotations\nfrom pcc.proof.runtime import Bool,Nat\n\ndef choose(bound:Bool,old:Nat,candidate:Nat)->Nat:\n    return old if bound else candidate\n\ndef cache_next(bound:Bool,registered:Bool,old:Nat,candidate:Nat)->Nat:\n    if bound:\n        return old\n    if registered:\n        return candidate\n    return 0\n\ndef transfer_cache(bound:Bool,registered:Bool)->Bool:\n    if bound:\n        return False\n    return registered\n\ndef local_after_publish(transferred:Bool)->Nat:\n    return 0 if transferred else 1\n\ndef published_owner(transferred:Bool)->Nat:\n    return 1 if transferred else 0\n\ndef losing_drop(transferred:Bool)->Nat:\n    return local_after_publish(transferred)\n\ndef retained_result(outside:Nat)->Nat:\n    return outside+2\n\ndef borrowed_result(outside:Nat)->Nat:\n    return outside+1\n\ndef rooted_retry_matches(observed_used:Nat,current_used:Nat)->Bool:\n    return observed_used==current_used\n\ndef insert_allowed(bound:Bool,tables:Bool,same_used:Bool,free:Bool)->Bool:\n    if bound:\n        return False\n    return tables and same_used and free\n'

if __name__=="__main__":
    sys.stdout.write(translate())
