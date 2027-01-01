"""Source-bound exact collector ownership and incremental handover synchronization."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_collection_entry import translate as entry_projection

ROOT=Path(extract.RUNTIME)
GLOBALS={
    "py_gc_collecting":"define_global_i32",
    "pcc_gc_tracking_materialized":"define_global_i32",
    "pcc_gc_full_marking":"define_global_i32",
    "pcc_gc_full_handover_active":"define_global_i32",
    "pcc_gc_young_handover_blocks":"define_global_ptr_null",
}
FINGERPRINTS={'freestanding_gc_cycle_collector.py': {'pcc_gc_cycle_is_weak_candidate': '28b412a727b2172dc4f296fb8b58ebfc883b73b085871b161e8b0874458a4504',
                                           '_collect': '8e804b69b2c7d7ee9c52a3138eb42d2fea6df9b16d591fc69f3f74cdf7634bf8'},
 'freestanding_gc_cycle_incremental.py': {'_mark': '0a1320775daf947ccfcea37f1b3f0edc64414f18c5f7b59e584ea82a1caf35a5',
                                             '_awaits_verdict': '2e2cec5165a647a2c15f096dc82f04b47c27f1edd4868b84da9027c35b850fa1',
                                             '_demote': '10ec559c5b6d411df06f241d0a2144f8ec537dab2e0fc5ddfcbb228996c5d794',
                                             '_finish': '35cdef0a70d9e838ef097d270f8ce777c571bb82cc49bd808a341646cf919f18',
                                             'pcc_gc_cycle_full_abort': 'ba929f2c0e1bc6640549bb6bc6d7e1a86f85eb8588b0f89a070d389eed046ec1',
                                             '_start': '5d4709590cba679718aa7fec667a3d084596e08e6c23bdd1f33ccd3410b69e1f',
                                             '_advance': '350d4fc3c6efddf2d9553b2a20ac883fecce40764be27bf98235ec69b025c52f',
                                             '_stop': 'c4f79411f619abf9a4bb981ec7948c9d967d1faa238df7de3a764ced104cb991',
                                             '_concurrent_batch': 'b36a7193dcc00302fd72851956bc310fe27e586a5c3ab25dbebdc29b522795d2'},
 'freestanding_gc_cycle_slots.py': {'pcc_gc_cycle_mark_reachable': '7cbd12df386ed8a00b42d18b63aa68eba9c6c5b5817c8520a43d0d7e96e587af'},
 'freestanding_gc_permanent.py': {'_change': '4930505c812037ea3a70524a2043709c96dc047379a52e3e8ea2383942f6faad'},
 'freestanding_gc_pressure.py': {'_pressure_allowed': '6d60fa65eef2d8aff86ffa85d05e9efa62a53514a1a54d68ed078beeaccecd6d'},
 'freestanding_gc_tracking.py': {'_flag_only_tracking': '6d108f801532840bc793c9228aee02b185e4496a45741795c386cfaa71c1bad5',
                                 '_visit_young_log': '37dbec70a3079f470c8f0d08b94334412c54347842f2baae6e4c3e2217c0c836',
                                 '_collect_logged_items': '7261714e9caca7c4c58c7284b289570c4758ec526f9b61a6205f17979316b95f',
                                 '_young_log_reset': 'b84e5de9033bd23ed3b9d432bb86a25aaf2ac95ebe10012cb009d129eed59ef8',
                                 'pcc_gc_tracked_materialize': 'e9db69dc2f7e353e3b450f52dd4f9d9401e1b0755d28ae4e88c5d95b37813d64',
                                 '_materialize_one': 'a9dc8569e830830f381cc4511c56eb59f17579463c70766618c7b55c6609c5e2',
                                 'pcc_gc_tracked_dematerialize': '89ebb9f2abeec605b1f402c9b787e1c39f7110eab41a4bba617fee4b9fbf7d0d',
                                 '_release_tracked_view': '5507b596046203f058eaa4c2a4dccfcc5a9b37ef19bef4622e4013f97da76605',
                                 'pcc_gc_tracking_enter_flag_mode': 'a8ba2868fe71d37cc938aaf268c2677f06a5042c855e48c806fb26d5a300b5fa'},
 'py_obj.py': {'_gc_full_turn': '90f08693e5eedbb34facfe074c3338b9926ca6c87f9d6c179e6f4c6cd1c160a8',
               '_gc_maybe_auto_collect': '5312f59d9303b360a384314a33f169b10a1668ee7f572d8c342e738bf1b1a031',
               'pcc_gc_collect': 'fb72f1eefbbf94939f94a871eeeebffc68606423b8498e1a25a4375b643b1fb8'},
 'py_obj_gc.py': {'_tracked_snapshot_enter': '6d0d739211f22f15806dbac397b9639622533bb9bc9e871da2436de33187d83f'}}
CENSUS={'freestanding_gc_cycle_collector.py': ['pcc_gc_cycle_is_weak_candidate', '_collect'],
 'freestanding_gc_cycle_incremental.py': ['_mark',
                                             '_awaits_verdict',
                                             '_demote',
                                             '_finish',
                                             '_start',
                                             '_stop',
                                             '_concurrent_batch'],
 'freestanding_gc_cycle_slots.py': ['pcc_gc_cycle_mark_reachable'],
 'freestanding_gc_permanent.py': ['_change'],
 'freestanding_gc_pressure.py': ['_pressure_allowed'],
 'freestanding_gc_tracking.py': ['_flag_only_tracking',
                                 '_visit_young_log',
                                 '_young_log_reset',
                                 'pcc_gc_tracked_materialize',
                                 '_release_tracked_view',
                                 'pcc_gc_tracking_enter_flag_mode',
                                 # The only thread asks with a plain load, as nobody else writes: lone_tracking.py.
                                 'py_gc_track',
                                 'py_gc_untrack'],
 'py_obj.py': ['_gc_full_turn', '_gc_maybe_auto_collect', 'pcc_gc_collect'],
 'py_obj_gc.py': ['_tracked_snapshot_enter']}

CONSTANTS={
    "freestanding_gc_cycle_incremental.py":{
        "_BLOCK_NEXT":0,"_BLOCK_COUNT":8,"_BLOCK_FIRST":16,
        "_STATE_CANDIDATES":112,"_STATE_INDEX":24,"_STATE_PIECE_OPEN":208,
        "_STATE_HANDED":216,"_STATE_DEMOTED":168,"_PACK_MORE":8208,
    },
    "freestanding_gc_tracking.py":{
        "_HANDOVER_NEXT":0,"_HANDOVER_COUNT":8,"_HANDOVER_ITEMS":16,
    },
}

def translate(root=ROOT):
    root=Path(root)
    for file,hashes in FINGERPRINTS.items():
        tree=ast.parse((root/file).read_text())
        primitives={"atomic_load_i32","atomic_store_i32","atomic_load_i64",
                    "atomic_rmw_i32","global_addr","global_load_ptr","global_store_ptr",
                    "load_i32","load_i64","load_ptr","store_i64","store_ptr",
                    "ptr_add","ptr_is_null","free","malloc","null"}
        used={n.id for name in hashes for n in ast.walk(function(tree,name))
              if isinstance(n,ast.Name) and n.id in primitives}
        validate_bindings(tree,{**{name:("function",name) for name in hashes},
                                **{name:("pcc.unsafe",name) for name in used}})
        for name,digest in hashes.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported handover synchronization source: "+name)
        for name,value in CONSTANTS.get(file,{}).items():
            expected=normalized(ast.parse(f"{name}: i64 = {value}").body[0])
            if sum(normalized(s)==expected for s in tree.body)!=1:
                raise ValueError("changed handover block layout "+name)
    census={}
    for file in root.glob("*.py"):
        tree=ast.parse(file.read_text())
        for fn in tree.body:
            if not isinstance(fn,ast.FunctionDef):
                continue
            if any(isinstance(n,ast.Constant) and n.value in GLOBALS for n in ast.walk(fn)):
                census.setdefault(file.name,set()).add(fn.name)
    if census!={k:set(v) for k,v in CENSUS.items()}:
        raise ValueError("unaccounted handover flag or block consumer")
    state=ast.parse((root/"freestanding_gc_state.py").read_text())
    for name,owner in GLOBALS.items():
        definition=f"{owner}({name!r}, 0)" if owner=="define_global_i32" else f"{owner}({name!r})"
        if sum(normalized(s)==normalized(ast.parse(definition).body[0]) for s in state.body)!=1:
            raise ValueError("changed handover global declaration "+name)
    # Account for the collecting-slot alias, recheck after the actual stop,
    # all exits and the callback windows. The source theorem consumes facts
    # from this exact parser rather than trusting an early collecting hint.
    if entry_projection(str(root)) != (Path(__file__).parent/"collection_entry_source.py").read_text():
        raise ValueError("collection entry projection changed")
    return '''"""Actual handover chain ownership cuts, under stopped-world admission.

The collecting, materialized, full-mark and handover flags use acquire
observations and release publication. The exact collector rechecks under
world stop, sets its ownership before the view, and keeps it across
callback windows; clearing before dematerialization is still stopped.
Any reader outside protection sees a hint, never ownership.

Under stopped-world/table ownership, _demote saves the successor before
relinking the completed block onto the handed chain; the state owns its
remaining chain, not the transferred block. Discard/lost-log cases free
only its consumed block, retaining the exact flag fallback as required.
A partial piece is marked active; _visit_young_log omits its blocks and
_young_log_reset does not detach them. _advance never demotes on the
concurrent graph-only pass. Completed/aborted handover clears activity;
the exact full collector may abort to enumerate flags. A lost-log
partial prefix may be selected by flags: it is only a conservative
candidate selection, not a reclamation proof.

The model uses a list of distinct valid block identities. It projects
completed, exclusive transitions and does not expose the intermediate
relink and cursor writes. Address entries are only hints: the stopped
_collect_logged_items admits current managed object starts or current
managed-pointer index members with the required flags, never a stale
address merely because it is in a previously discovered block.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import Cons, List, Nil
from pcc.proof.runtime import Bool, Data, Nat

class Handover(Data):
    pass

@dataclass(frozen=True)
class H(Handover):
    pending: List[Nat]
    handed: List[Nat]
    active: Bool

def open_piece(h: Handover) -> Handover:
    return H(h.pending,h.handed,True)

def transfer(h: Handover,lost: Bool,discard: Bool) -> Handover:
    match h.pending:
        case Nil():
            return h
        case Cons(block,rest):
            if lost or discard:
                return H(rest,h.handed,h.active)
            return H(rest,Cons(block,h.handed),h.active)

def finish_piece(h: Handover) -> Handover:
    return H(h.pending,h.handed,False)

def visit(h: Handover) -> List[Nat]:
    return Nil() if h.active else h.handed

def reset(h: Handover) -> Handover:
    return H(h.pending,h.handed if h.active else Nil(),h.active)

def admitted(current_cell: Bool,current_large: Bool,required_flags: Bool) -> Bool:
    return (current_cell or current_large) and required_flags
'''

if __name__=="__main__":
    sys.stdout.write(translate())
