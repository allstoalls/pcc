"""Bind the exact scoped value-only C-extension clear callback transaction."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={'freestanding_gc_backend0_collector.py': {'_collect': 'fa7651b05755d703917fef93cd2efb88a1d412af3571f095691d1a985d950b90',
                                           '_raw_clear_admitted': '16e359bf182f6a724177c327d422b25fc725db1efd35d441c55ebe7475f65a57',
                                           '_settle_value_only_clear': 'aaadb8ce0db48a45407d13dc07815ada52a43761d769bfb1a65c002bdc2c8f2f',
                                           '_capture_callback_holds': 'a4835a2e3bf9f2e8d7c27fd0005379835fe960d1a09796d2f8e87899ba0372ee',
                                           '_revalidate_callback_holds': '40a3339623dee6947efe14767441d20aa21d5dec2354390b9f4c05003dbfb43b',
                                           '_recheck_batch': 'a251f1284cb1f16ee6a25e7e4b48a48871c1a948137e4fae4eb472ea85012b49',
                                           '_append_dropped_holds': '0a5557aa340ac019b3a1d107299ab0a2c814959e0464296a0ebd41073d530585',
                                           '_settle_late_finalizers': 'afdb2d64e559317dbbc19b371412fd1f00faf739e5e81b594988662d2315bb87'},
 'freestanding_gc_backend0_slots.py': {'pcc_gc_backend0_cext_edge_mode': '7e9697f196ca34c852c03a1d8b09607cf80895df5cd60682df32808131b873f7',
                                       '_readonly_edges': '27ce3499b3260b803de4fce2cfe210cf6bd0ed338545600b7f374a84a814c2d7',
                                       '_subtract_value': '695ed90dc08f1d54cd6b577f26e0a6fb2e179c4972f9e819ac9f992658d9ae70',
                                       '_mark_value': '981cbd8e8f51caf0dc5fbdfd7d9dfb7527276b7afc1c1a9a337d3b63436842b5',
                                       'pcc_gc_backend0_subtract_slot': '4056b102444e9e417f8377dc6c9fe32559318aa15b9e72bd7dc7476a2dde61c0',
                                       'pcc_gc_backend0_mark_slot': 'ff5bbbb1958e2d0edf7d0bd2a02cce8b12d4c38f38b3221ece0541711dbbac83'},
 'freestanding_gc_object_slots.py': {'pcc_gc_visit_object_readonly_edges': '4fa4f3e18dd245ddc4f240cbc9c7b783b8fd998503ca956b1cedcba3e9224616',
                                     'pcc_gc_visit_object_slots': '876dcf9671289a38d5cdc38468a68b570254e8e1115e01f4846008d0ff4d8af7'},
 'py_capi_object_runtime.py': {'pcc_capi_cext_clear_pending': 'b0f016b14e511b5bfa6c68bc0355e1e7daf017545fb06ce2afbdbd0fd9cd3846',
                               'pcc_capi_clear_cext_object': '57b0c87e00dd1edf0fc991992e2e91599ad7b99f6378fff5dbcc5c342d9c9e4b'},
 'freestanding_gc_sweep_slots.py': {'pcc_gc_backend0_clear_slot': '9530080943640aead7be7f1ab1d5e372fa9bd17294c509d441c1e9abebbe73bf',
                                    'pcc_gc_backend0_direct_dispose_tag': 'd841593ec6f3268ac76aa29f6b366f6a0b8dac2bc64e332221873afa0b483ff0'}}

def translate(root=ROOT):
    root=Path(root)
    for file,hashes in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name) for name in hashes})
        for name,digest in hashes.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported extension clear scope: "+name)
    return '''"""Scoped raw-value clear admission and the final opaque-edge fallback.

The initial read-only value traversal is not the disposal verdict. If
a current unreachable candidate has weakrefs or a pending finalizer,
the actual collector reverts to slot-only discovery before batch
selection. Otherwise it has counted collection holds, captures their
object identities and considers one attempt per current candidate. The
clear callback is gated by current unreachable/owned/live identity,
a tp_clear callback and positive detection of a value-only traversal.
If any earlier user window ran, the raw cut declines the stale verdict.
The callback is called after releasing all held table and world levels,
then restores them, renews the stopped-interval timestamp, revalidates owned identities and recomputes the
current value graph. Any newly pending weak or finalizer work excludes
further raw clear attempts. The final disposal verdict is recomputed
with value mode off, and other late settlement stays in the existing
exact collector. A remaining omitted counted edge contributes outside
residue and retains its target.

The model assumes valid synchronous extension traversal and a live
actual hold, complete/unique reported counted edges for initial
discovery, and the existing world/table release and recheck
contracts. It is a scoped no-preexisting-weak/finalizer protocol,
not general direct-value tp_clear support or full GC qualification.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Data,Nat

class Candidate(Data):
    pass

@dataclass(frozen=True)
class C(Candidate):
    safe_batch: Bool
    current_identity: Bool
    held: Bool
    positive: Bool
    reachable: Bool
    has_clear: Bool
    value_only: Bool

def may_clear(c: Candidate) -> Bool:
    return (c.safe_batch and c.current_identity and c.held and c.positive
            and not c.reachable and c.has_clear and c.value_only)

def after_recheck(c: Candidate,current_identity: Bool,reachable: Bool,safe: Bool) -> Candidate:
    return C(safe,current_identity,c.held,c.positive,reachable,c.has_clear,c.value_only)

def initial_value_used(seen: Bool,safe_batch: Bool) -> Bool:
    return seen and safe_batch

def raw_window_may_run(seen: Bool,prior_user_window: Bool) -> Bool:
    return seen and not prior_user_window
'''

if __name__=="__main__":
    sys.stdout.write(translate())
