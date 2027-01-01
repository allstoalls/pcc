"""Bind continuation cache map publication and linked root traversal."""
import ast
import hashlib
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
ROOT=Path(extract.RUNTIME)
PINS={
    ('freestanding_gc_root_registry.py','_continuation_writers_need_graph'):"02af150dfba4f8c21188bcf2f18f441674b4ad4a89ca184bc5d2c9703ae9e844",
    ('freestanding_gc_root_registry.py','pcc_gc_register_continuation_root_node'):"adfc9d3846e813e5d90d0469d9ed9c2d6e50ce87a1d6024cc03664348f30556d",
    ('freestanding_gc_root_registry.py','pcc_gc_unregister_continuation_root_node'):"9f7b5d263c475c3e8900dc055ed927f9d1ceedffdf25db23b6195bc326e793e6",
    ('freestanding_gc_root_registry.py','pcc_gc_continuation_root_unlink_locked'):"dd39d148d0782c175752c29aa21af3d8d74753f2dafaafe8f6721dcb1968c92d",
    ('freestanding_gc_root_registry.py','pcc_gc_continuation_root_tls_cache_drain'):"00dc30acf0ecf3b9b23ef0bf1e0751af53ed2ed26a4422e204250b6432a1f34d",
    ('freestanding_gc_root_registry.py','pcc_gc_root_slot_count_from_map'):"71d4cbd75ccf704a653eb73eb543c1736acf6b4e5f300a8057721f02ade32388",
    ('freestanding_gc_root_registry.py','pcc_gc_root_map_is_borrowed'):"e4843377a9508a4f1d330f3185d64fb6e1ead14e08a9a0825427a475576f32a4",
    ('freestanding_gc_root_registry.py','pcc_gc_cycle_requested_store_release'):"e53c52e8025417288fdb72a3d1dac4deb8e68f7fe612ce3d24e5b54a2dc96439",
    ('freestanding_gc_cycle_collector.py','_mapped_root_count'):"da1ad7f234d4663f64357243142aafe58517cae5ac4de8b393c2356a150a5887",
    ('freestanding_gc_cycle_collector.py','_visit_mapped_root_slots'):"bf874bd32285493d507c6a60ea5df1abf3cc45e11e032da041494f7c5cd7624b",
    ('freestanding_gc_cycle_collector.py','_mark_runtime_roots'):"3dce35de876a033a5fffb65d7cebb44640a732bcb783157f31c6c0042fce2c6c",
}

def translate(root=ROOT):
    root=Path(root)
    trees={}
    for (file,name),digest in PINS.items():
        if file not in trees:
            trees[file]=ast.parse((root/file).read_text())
        tree=trees[file]
        validate_bindings(tree,{name:("function",name)})
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
            raise ValueError("changed continuation root source: "+name)
    registry=trees["freestanding_gc_root_registry.py"]
    def positions(name,statements):
        body=list(ast.walk(function(registry,name)))
        result=[]
        for statement in statements:
            key=normalized(ast.parse(statement).body[0])
            hits=[n.lineno for n in body if isinstance(n,ast.stmt) and normalized(n)==key]
            if len(hits)!=1:
                raise ValueError("changed continuation publication cut: "+statement)
            result+=hits
        if result!=sorted(result):
            raise ValueError("changed continuation publication order")
    positions("pcc_gc_register_continuation_root_node",(
        "store_ptr(cached, 8, slots)","store_i64(cached, 24, root_count)",
        "store_ptr(cached, 0, frame_map)"))
    positions("pcc_gc_unregister_continuation_root_node",(
        "store_ptr(node, 0, null())","store_ptr(node, 8, null())","store_i64(node, 24, 0)",
        'store_ptr(node, 56, global_load_ptr("pcc_gc_continuation_root_tls_cache"))'))
    positions("pcc_gc_continuation_root_tls_cache_drain",(
        "pcc_gc_continuation_root_unlink_locked(node)","free(node)"))
    return SOURCE_TEXT

SOURCE_TEXT='"""Continuation root cache publication and withdrawal, under a stable cut.\n\nA linked cache entry is dormant with null map and slots and zero count.\nReuse fills the slot pointer and count before publishing the map last.\nWithdrawal clears the map first and then clears slots/count before\nputting the node on the thread-private cache. The graph-mode path\nallocates and publishes a fully initialized linked node instead.\n"""\nfrom __future__ import annotations\nfrom dataclasses import dataclass\nfrom pcc.proof.runtime import Nat,Bool,Data\n\n\nclass Row(Data):pass\n@dataclass(frozen=True)\nclass RootRow(Row):\n    mapped:Bool\n    slots:Bool\n    count:Nat\n    capacity:Nat\n\n\ndef dormant(cap:Nat)->Row:\n    return RootRow(False,False,0,cap)\n\n\ndef fill_slots(r:Row)->Row:\n    return RootRow(r.mapped,True,r.count,r.capacity)\n\n\ndef fill_count(r:Row,n:Nat)->Row:\n    return RootRow(r.mapped,r.slots,n,r.capacity)\n\n\ndef publish(r:Row)->Row:\n    return RootRow(True,r.slots,r.count,r.capacity)\n\n\ndef clear_map(r:Row)->Row:\n    return RootRow(False,r.slots,r.count,r.capacity)\n\n\ndef clear_slots(r:Row)->Row:\n    return RootRow(r.mapped,False,r.count,r.capacity)\n\n\ndef clear_count(r:Row)->Row:\n    return RootRow(r.mapped,r.slots,0,r.capacity)\n\n\ndef ready(r:Row,n:Nat)->Bool:\n    return r.slots and (0<n and (n<=r.capacity and r.count==n))\n\n\ndef visible(r:Row)->Bool:\n    return r.mapped\n\n\ndef prepare_cached(cap:Nat,n:Nat)->Row:\n    return fill_count(fill_slots(dormant(cap)),n)\n\n\ndef reuse_cached(cap:Nat,n:Nat)->Row:\n    return publish(prepare_cached(cap,n))\n\n\ndef retire_cached(r:Row)->Row:\n    return clear_count(clear_slots(clear_map(r)))\n'

if __name__=="__main__":
    Path(__file__).with_name("continuation_root_cache_source.py").write_text(translate())
