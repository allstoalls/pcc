"""Bind once-only tracking representation and young-bit publication."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
WORDS={"pcc_gc_tracking_flag_mode","pcc_gc_tracking_young_bit"}
PINS={'freestanding_gc_backend0_collector.py': {'_collect': 'fa7651b05755d703917fef93cd2efb88a1d412af3571f095691d1a985d950b90'},
 'freestanding_gc_backend0_incremental.py': {'_build': 'bc84ec8c208f7746446ba50932a852e5f57a83815242b93bbbd6a7b03d7acd6b',
                                             '_demote': '2923cf54aa396d3cfc9f3f9bbd90c6b7c9c00680203d44b146e3d61e22ce4cab',
                                             '_start': '45acf604fbfd85ea9ffab45b613fd761911c1030b19dd03e5f069eb7c7ec7af6'},
 'freestanding_gc_permanent.py': {'_change': '19232b6a1ea5d2d0b54867dac12300f1631954d31ae6a9f0fb8b05f2926134b3',
                                  'py_gc_get_freeze_count': '6393ad968e9e3ca43358fc1544ded00f277b531c4e82d5b5f9e301f1ac548c47'},
 'freestanding_gc_tracking.py': {'_flag_only_tracking': '6d108f801532840bc793c9228aee02b185e4496a45741795c386cfaa71c1bad5',
                                 'py_gc_track': 'af0b383ab220d734447e6593eb4cb8a38476ccd2ebcfb32299c755ea0a9f42a5',
                                 '_young_log_sweep': 'ec45c67cd32f49288324fd6e6c34f9f2cf21b6e3eb5ff93c70435f56bd53e4f6',
                                 '_tracked_growth': '9fad2a3d7ff2573bb3d9df11d52b085f721f184ed0a22e2f851af201051589f6',
                                 'py_gc_untrack': '7760cdb822d89c92ad1073737410585cfaf172cf43974e522f4b3f185e580fae',
                                 'pcc_gc_tracked_materialize': 'ed1d38626c0ddccacf224ad4917405fe9466d7faa6986767beb689ad2d1a49b6',
                                 'pcc_gc_tracked_dematerialize': '89ebb9f2abeec605b1f402c9b787e1c39f7110eab41a4bba617fee4b9fbf7d0d',
                                 '_release_tracked_view': '5507b596046203f058eaa4c2a4dccfcc5a9b37ef19bef4622e4013f97da76605',
                                 'pcc_gc_tracking_enter_flag_mode': 'a8ba2868fe71d37cc938aaf268c2677f06a5042c855e48c806fb26d5a300b5fa'},
 'freestanding_gc_young_sieve.py': {'pcc_gc_young_sieve': '6ac87490610414aca73bb51f50709dec4c415e589a74051e6c7634d7e8d04fc5'},
 'py_gc_backend.py': {'pcc_gc_fix_backend': '23ffec8446df8ad7f37174fc9b530348b9a217bed7e48c35a52c64ea8192a5c8'},
 'py_obj.py': {'_gc_maybe_auto_collect': '584dd8329684db425b9ac794ff5662811ddab1be7fa5688adea4b46570a716b2'},
 'py_obj_gc.py': {'_tracked_snapshot_enter': '6d0d739211f22f15806dbac397b9639622533bb9bc9e871da2436de33187d83f'}}
CENSUS={'freestanding_gc_backend0_collector.py': ['_collect'],
 'freestanding_gc_backend0_incremental.py': ['_build', '_demote', '_start'],
 'freestanding_gc_permanent.py': ['_change', 'py_gc_get_freeze_count'],
 'freestanding_gc_tracking.py': ['_flag_only_tracking',
                                 'py_gc_track',
                                 '_young_log_sweep',
                                 '_tracked_growth',
                                 'py_gc_untrack',
                                 'pcc_gc_tracked_materialize',
                                 '_release_tracked_view',
                                 'pcc_gc_tracking_enter_flag_mode'],
 'freestanding_gc_young_sieve.py': ['pcc_gc_young_sieve'],
 'py_obj.py': ['_gc_maybe_auto_collect'],
 'py_obj_gc.py': ['_tracked_snapshot_enter']}

def translate(root=ROOT):
    root=Path(root)
    for file,hashes in PINS.items():
        tree=ast.parse((root/file).read_text())
        primitives={"atomic_load_i32","atomic_store_i32","global_addr"}
        used={n.id for name in hashes for n in ast.walk(function(tree,name))
              if isinstance(n,ast.Name) and n.id in primitives}
        validate_bindings(tree,{**{name:("function",name) for name in hashes},
                                **{name:("pcc.unsafe",name) for name in used}})
        for name,digest in hashes.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported tracking init synchronization: "+name)
    actual={}
    writer=[]
    for path in root.glob("*.py"):
        for fn in ast.parse(path.read_text()).body:
            if not isinstance(fn,ast.FunctionDef):
                continue
            literals={n.value for n in ast.walk(fn) if isinstance(n,ast.Constant) and n.value in WORDS}
            if literals:
                actual.setdefault(path.name,set()).add(fn.name)
                count=0
                for call in ast.walk(fn):
                    if not isinstance(call,ast.Call) or not isinstance(call.func,ast.Name) or not call.args:
                        continue
                    addr=call.args[0]
                    if not isinstance(addr,ast.Call) or not isinstance(addr.func,ast.Name) or addr.func.id!="global_addr":
                        continue
                    if not addr.args or not isinstance(addr.args[0],ast.Constant) or addr.args[0].value not in WORDS:
                        continue
                    count+=1
                    if call.func.id=="atomic_store_i32":
                        if ast.literal_eval(call.args[-1])!="release":
                            raise ValueError("unordered mode write")
                        writer.append((path.name,fn.name,addr.args[0].value))
                    elif call.func.id!="atomic_load_i32" or ast.literal_eval(call.args[-1])!="acquire":
                        raise ValueError("non-acquire mode observer")
                if count!=sum(isinstance(n,ast.Constant) and n.value in WORDS for n in ast.walk(fn)):
                    raise ValueError("unaccounted mode alias")
    if actual!={name:set(fns) for name,fns in CENSUS.items()}:
        raise ValueError("unaccounted tracking mode reference")
    if sorted(writer)!=sorted(("freestanding_gc_tracking.py","pcc_gc_tracking_enter_flag_mode",n) for n in WORDS):
        raise ValueError("multiple tracking mode publishers")
    backend=ast.parse((root/"py_gc_backend.py").read_text())
    binding=normalized(ast.parse('pcc_gc_tracking_enter_flag_mode = extern("pcc_gc_tracking_enter_flag_mode", (), c_void)').body[0])
    if sum(normalized(s)==binding for s in backend.body)!=1:
        raise ValueError("changed tracking mode transition ABI")
    state=ast.parse((root/"freestanding_gc_state.py").read_text())
    for name in WORDS:
        expected=normalized(ast.parse(f"define_global_i32({name!r},0)").body[0])
        if sum(normalized(s)==expected for s in state.body)!=1:
            raise ValueError("changed tracking mode initialization")
    return '''"""Actual once-only mode transition at its locked admission point.

pcc_gc_fix_backend holds the graph lease and rechecks frozen before
calling enter_flag_mode. The mode helper independently rechecks after
taking every tracked shard, so a contender that initially observed zero
cannot retire/reset a later already published young representation.
Completed transition: materialized old nodes are released; then the
young bit is set; the release mode publication is last. Readers acquire
both words. This is an initialization cut, not an invariant that prevents
later legitimate materialization, nor a hardware memory-model proof.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool, Data, Nat

class Mode(Data):
    pass

@dataclass(frozen=True)
class M(Mode):
    published: Bool
    young: Nat
    materialized: Bool
    retirements: Nat

def admit(observed: Bool,locked: Mode) -> Mode:
    if observed or locked.published:
        return locked
    return M(True,131072,False,locked.retirements+1)

def flag_only(mode: Mode) -> Bool:
    return mode.published and not mode.materialized
'''

if __name__=="__main__":
    sys.stdout.write(translate())
