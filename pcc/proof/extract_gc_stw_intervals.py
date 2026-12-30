"""Source-bind the actual exact-collector stopped interval timestamp token."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof import extract_collection_entry as entry
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
COLLECTOR="freestanding_gc_cycle_collector.py"
SCHEDULER="freestanding_gc_incremental_concurrent_scheduler.py"
TOKEN="collection_stw_start"
RECORD="pcc_gc_record_collection_stw_pause"
CLOCK="pcc_platform_monotonic_us"
RETURN="return collection_stw_start"
RECORD_DIGEST="103a18d57a64befb77c00f89ed76691c9ac6f5d5c7d75e6dd767b06d390feafa"


def require(ok,detail):
    if not ok:
        raise ValueError("unsupported collection interval: "+detail)


def references(node,name):
    return sum(isinstance(n,ast.Name) and n.id==name for n in ast.walk(node))


def exact_token_sites(fn,wanted):
    # Each allowed node is a simple statement; none can contain another
    # allowed statement. Reject an extra read, overwrite, returned old
    # token, alias of a timer, or metric call outside a supported site.
    approved=[]
    for text,count in wanted.items():
        hits=[n for n in ast.walk(fn) if isinstance(n,ast.stmt) and ast.unparse(n)==text]
        require(len(hits)==count,fn.name+" "+text)
        approved.extend(hits)
    for name in (TOKEN,RECORD,CLOCK):
        require(references(fn,name)==sum(references(n,name) for n in approved),
                fn.name+" unaccounted "+name)


def translate(root=ROOT):
    root=Path(root)
    tree=ast.parse((root/COLLECTOR).read_text())
    scheduler=ast.parse((root/SCHEDULER).read_text())
    names=("_collect","_settle_late_finalizers","_settle_value_only_clear","_settle_managed_buffers")
    validate_bindings(tree,{n:("function",n) for n in names})
    collect,late,raw,managed=(function(tree,n) for n in names)
    for n,expected in ((RECORD,'extern("pcc_gc_record_collection_stw_pause", (c_int64, c_int64), c_void)'),
                       (CLOCK,'extern("pcc_platform_monotonic_us", (), c_int64)')):
        decl=normalized(ast.parse(n+" = "+expected).body[0])
        stores=[s for s in tree.body if isinstance(s,ast.Assign) and
                any(isinstance(t,ast.Name) and t.id==n for t in s.targets)]
        require(len(stores)==1 and normalized(stores[0])==decl,"timer ABI "+n)
    for helper in (late,raw,managed):
        token_arg=helper.args.args[-2] if helper is late else helper.args.args[-1]
        require(token_arg.arg==TOKEN and ast.unparse(token_arg.annotation)=="i64"
                and ast.unparse(helper.returns)=="i64",helper.name+" token type")
    exact_token_sites(collect,{
        entry.TIME:1, entry.PAUSE_END:4, entry.PAUSE_RESTART:1,
        TOKEN+" = "+entry.LATE_CALL:1,TOKEN+" = "+entry.LATE_RAW_CALL:1,TOKEN+" = "+entry.RAW_CALL:1,
        TOKEN+" = "+entry.MANAGED_CALL:1,
    })
    exact_token_sites(late,{entry.PAUSE_END:1,entry.PAUSE_RESTART:1,RETURN:1})
    exact_token_sites(raw,{entry.PAUSE_END:1,entry.PAUSE_RESTART:1,RETURN:2})
    # The finalizers that the release of a buffer leaves pending take the
    # token on, and give back that of the interval they end in.
    exact_token_sites(managed,{entry.PAUSE_END:1,entry.PAUSE_RESTART:1,RETURN:1,
        TOKEN+" = "+entry.LATE_CALL.replace("callback_holds","records"):1})
    # The entry checker matches the exact initial acquisition, final stop
    # exits, all-depth first callback, bounded late/readonly windows and
    # private post-verdict tail. The token census above ensures those
    # regions are the only consumers/writers of the interval timestamp.
    body=collect.body
    texts=[ast.unparse(n) for n in body]
    begin=texts.index(entry.BEGINS)
    end,window=entry.collection_paths(body[begin+1:])
    require(end and window and entry.late_handoff_valid(tree,collect)
            and entry.raw_handoff_valid(tree,collect)
            and entry.managed_handoff_valid(tree,collect),"actual synchronized windows")
    require(texts.index(entry.TIME)==texts.index(entry.STOPPED[1])+2,
            "clock must begin after successful stop and owner rejection")
    require(texts[texts.index(entry.STOPPED[1])+1]==entry.GIVES_WAY,"entry owner gate")
    raw_guard=next(n for n in ast.walk(raw) if isinstance(n,ast.If)
                   and ast.unparse(n.test)=="_pending_finalizer_index(unreachable, count, 0) < count")
    require([ast.unparse(n) for n in raw_guard.body]==[RETURN],"early raw return token")
    for fn in tree.body:
        if isinstance(fn,ast.FunctionDef) and fn.name not in names:
            require(references(fn,RECORD)==0 and references(fn,TOKEN)==0,"unaccounted recorder")
    record=function(scheduler,RECORD)
    require(hashlib.sha256(normalized(record).encode()).hexdigest()==RECORD_DIGEST,"counter update/clamp")
    return '''"""Exact GC0 collection interval accounting, excluding unlocked user windows.

A successful initial stop obtains one clock token after the second
ownership gate. In each first, late-finalizer, value-clear or managed-buffer handoff,
the preceding interval is recorded before relinquishing the world;
successful restoration replaces that token immediately after world
reacquisition, before table reacquisition. Each helper returns its
current token, including an early raw-clear exit. Each normal terminal
exit records the current interval once. The post-verdict private
release does not belong to this interval ledger.

The atomic public recorder increments count once per accepted sample,
adds the nonnegative duration (clamped to one for identical timestamps),
and updates max by CAS. Monotonic valid timestamps and a quiescent
telemetry snapshot are premises. The measured intervals begin *after*
successful stop and end *before* world release; rendezvous/release
latency is not measured here. An unlocked callback's elapsed time
is excluded. This is not a proof of a wall-clock pause-budget cap.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data,Nat

class Windows(Data):
    pass

@dataclass(frozen=True)
class Last(Windows):
    stopped: Nat

@dataclass(frozen=True)
class Before(Windows):
    stopped: Nat
    gap: Nat
    rest: Windows

def measured(duration: Nat) -> Nat:
    return 1 if duration==0 else duration

def samples(w: Windows) -> list[Nat]:
    match w:
        case Last(stopped):
            return [measured(stopped)]
        case Before(stopped,_,rest):
            return [measured(stopped),*samples(rest)]

def stopped_sum(w: Windows) -> Nat:
    match w:
        case Last(stopped):
            return stopped
        case Before(stopped,_,rest):
            return stopped+stopped_sum(rest)

def gap_sum(w: Windows) -> Nat:
    match w:
        case Last(_):
            return 0
        case Before(_,gap,rest):
            return gap+gap_sum(rest)

def elapsed(w: Windows) -> Nat:
    match w:
        case Last(stopped):
            return stopped
        case Before(stopped,gap,rest):
            return stopped+gap+elapsed(rest)

def windows(w: Windows) -> Nat:
    match w:
        case Last(_):
            return 0
        case Before(_,_,rest):
            return 1+windows(rest)
'''


if __name__=="__main__":
    sys.stdout.write(translate())
