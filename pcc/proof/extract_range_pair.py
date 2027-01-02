"""Bind the actual immediate range transaction and arithmetic guard."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_instance_payload_publication import translate as publication

ROOT=Path(extract.RUNTIME)
PINS={'py_iter.py': {'_range_next': 'e135ca5bc186fd94672f041880bf498abed56bc4ec6acd8dbc525e8f74ade55d',
                'py_range_iter_next': '42051f3997814e8c8bf5082b3244fd6c77114a2f58f59241ca71496796623517'},
 'py_obj.py': {'pcc_gc_counts_alone': '687c1a2456ebe8dbd93ab4f07a46b6d9cb975cd432d846a22db4d7d34f5b85f2',
               '_fields_lock_themselves': '94ebe0060e0fcf3b3fad1938ea3420b165fc1d7ddaefb15de57935bb010da020',
               'pcc_gc_store_field_ptr': '96dffc62aca59ec8499f702be81c03898055aeff2d1a675e3ecda70468046978'},
 'py_gc_backend.py': {'pcc_gc_fix_backend': '23ffec8446df8ad7f37174fc9b530348b9a217bed7e48c35a52c64ea8192a5c8'},
 'freestanding_thread_kernel_pthread.py': {'pcc_container_lock': 'fe1228c968f9aafb734b925dae150af92561be81b263f97e71b7037f2e7d80f3',
                                           'pcc_container_unlock': 'f8409ebb2cd0445c3da1689544d9716a4b7681e780a6afcfc09aeeabb3e92c86'},
 'freestanding_runtime_high_substrate.py': {'pcc_py_gc_minor_graph_lock_for': '8bf4071eec5c561d834ce2f1a7e57cc9148f82e6b961809d5cf0c3eeb3116f63',
                                            'pcc_py_gc_minor_graph_unlock': '7982b49cd6b55ca67fe077ab5613f84103673fc73dc798a7f68ae028c5035f16'}}

def translate(root=ROOT):
    root=Path(root)
    for file,pins in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{n:("function",n) for n in pins})
        for n,digest in pins.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported range pair: "+n)
    tree=ast.parse((root/"py_iter.py").read_text())
    for declaration in (
        'pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)',
        'pcc_container_lock = extern("pcc_container_lock", (c_ptr,), c_void)',
        'pcc_container_unlock = extern("pcc_container_unlock", (c_ptr,), c_void)',
        'pcc_py_gc_minor_graph_lock_for = extern("pcc_py_gc_minor_graph_lock_for", (c_int64,), c_void)',
        'pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)',
    ):
        expected=normalized(ast.parse(declaration).body[0])
        if sum(normalized(n)==expected for n in tree.body)!=1:
            raise ValueError("unsupported range pair ABI: "+declaration)
    fn=function(tree,"_range_next")
    index=next(i for i,node in enumerate(fn.body) if ast.unparse(node)=="left = py_instance_get_field(o, _STATE_LEFT)")
    prefix=fn.body[:index]
    calls=[n for n in ast.walk(ast.Module(body=prefix,type_ignores=[])) if isinstance(n,ast.Call)]
    allowed={"pcc_gc_counts_alone","load_i32","global_addr","pcc_container_lock",
             "pcc_py_gc_minor_graph_lock_for","load_ptr","null","is_tagged_int",
             "untag_int","store_ptr","tag_int","pcc_container_unlock",
             "pcc_py_gc_minor_graph_unlock","ptr_is_null"}
    if any(not isinstance(n.func,ast.Name) or n.func.id not in allowed for n in calls):
        raise ValueError("unexpected call inside range immediate transaction")
    loads=[ast.unparse(n) for n in calls if n.func.id=="load_ptr"]
    stores=[ast.unparse(n) for n in calls if n.func.id=="store_ptr"]
    if loads!=[
        "load_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + _STATE_AT * C_POINTER_SIZE)",
        "load_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + _STATE_STEP * C_POINTER_SIZE)",
        "load_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + _STATE_LEFT * C_POINTER_SIZE)",
    ] or stores!=[
        "store_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + _STATE_AT * C_POINTER_SIZE, tag_int(reached))",
        "store_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + _STATE_LEFT * C_POINTER_SIZE, tag_int(remains - 1))",
    ]:
        raise ValueError("range immediate field inventory changed")
    # Reuse the field policy, class-layout, counts-word and scan
    # correspondence rather than inventing an independent lock premise.
    if publication(root)!=(Path(__file__).parent/"instance_payload_publication_source.py").read_text():
        raise ValueError("stale range pair publication dependency")
    return '"""Immediate range pair transaction projection.\n\nA live iterator with valid, sealed native state fields is held throughout.\nThe three observed words are checked as tagged before decoding and the\nnew words as representable before publishing either. Declining the gate\nchanges neither slot. Lock mode is the ordinary instance field mode:\n0 sole-counts, 1 container stripe, 2 graph lease. The stripe and graph\noperations provide exclusion and a no-park interval as separately bound.\nThis projection does not cover the fallback heap-int stepping protocol.\n"""\nfrom __future__ import annotations\nfrom pcc.proof.runtime import Bool, Int, Nat\n\ndef lock_mode(alone:Bool,containers:Bool)->Nat:\n    if alone:\n        return 0\n    if containers:\n        return 1\n    return 2\n\ndef stripe_enter(mode:Nat)->Nat:\n    return 1 if mode==1 else 0\n\ndef stripe_leave(mode:Nat)->Nat:\n    return 1 if mode==1 else 0\n\ndef graph_enter(mode:Nat)->Nat:\n    return 1 if mode==2 else 0\n\ndef graph_leave(mode:Nat)->Nat:\n    return 1 if mode==2 else 0\n\ndef small(a:Int)->Bool:\n    if a<=4611686018427387903:\n        return -4611686018427387904<=a\n    return False\n\ndef eligible(at_tag:Bool,step_tag:Bool,left_tag:Bool,\n             at:Int,step:Int,left:Int)->Bool:\n    if at_tag and step_tag and left_tag:\n        if 0<left:\n            return small(at+step)\n    return False\n\ndef resulting_at(take:Bool,at:Int,step:Int)->Int:\n    return at+step if take else at\n\ndef resulting_left(take:Bool,left:Int)->Int:\n    return left-1 if take else left\n\ndef stores(take:Bool)->Nat:\n    return 2 if take else 0\n\ndef edge_changes(take:Bool)->Nat:\n    return 0\n'

if __name__=="__main__":
    sys.stdout.write(translate())
