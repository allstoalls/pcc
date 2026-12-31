"""Stopped lease-list roster and two-phase export-count transfer.

Each valid PccBufferMeta is linked once by its raw address. Its returned
view owner is stable until removal; marker zero is external. A nonzero
marker identifies the exact managed buffer with the matching graph edge.
Unlinking a row transfers its export decrement to a pending local
obligation: a stopped view may see the conservative count until that
decrement has executed. The registered roots bridge acquisition before
the real Py_buffer.obj reference is installed.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data,Nat,Bool,Fn
from pcc.proof.prelude import Cons,Nil,List,Maybe,Just,Nothing,monus
from pcc.proof.collection import tally,Ref,Edge

class Lease(Data): pass
@dataclass(frozen=True)
class Row(Lease):
    address:Nat
    owner:Nat
    view:Bool
    manager:Nat

def names_view(r:Lease,v:Nat)->Bool:
    match r:
        case Row(_,owner,view,_): return view and owner==v

def external_hit(r:Lease,v:Nat)->Bool:
    match r:
        case Row(_,owner,view,manager): return (view and owner==v) and manager==0

def internal_hit(r:Lease,v:Nat)->Bool:
    match r:
        case Row(_,owner,view,manager): return (view and owner==v) and manager!=0

def view_count(rows:List[Lease],v:Nat)->Nat:
    match rows:
        case Nil(): return 0
        case Cons(row,rest): return tally(names_view(row,v),view_count(rest,v))

def external_count(rows:List[Lease],v:Nat)->Nat:
    match rows:
        case Nil(): return 0
        case Cons(row,rest): return tally(external_hit(row,v),external_count(rest,v))

def internal_count(rows:List[Lease],v:Nat)->Nat:
    match rows:
        case Nil(): return 0
        case Cons(row,rest): return tally(internal_hit(row,v),internal_count(rest,v))

def external_seen(rows:List[Lease],v:Nat)->Bool:
    match rows:
        case Nil(): return False
        case Cons(row,rest): return external_hit(row,v) or external_seen(rest,v)

def mark_from_roster(rows:List[Lease],v:Nat,before:Bool)->Bool:
    match rows:
        case Nil(): return before
        case Cons(row,rest): return mark_from_roster(rest,v,before or external_hit(row,v))

def reclassify(row:Lease,manager:Nat)->Lease:
    match row:
        case Row(address,owner,view,_): return Row(address,owner,view,manager)

def managed_edge(row:Lease)->Edge:
    match row:
        case Row(_,owner,_,manager): return Ref(manager,owner)

def exports(rows:List[Lease],v:Nat,pending:Nat)->Nat:
    return view_count(rows,v)+pending

def scan_marks(rows:List[Lease],state:Fn[Nat,Bool],
               mark:Fn[Fn[Nat,Bool],Fn[Nat,Fn[Nat,Bool]]])->Fn[Nat,Bool]:
    match rows:
        case Nil(): return state
        case Cons(Row(_,owner,view,manager),rest):
            if view and manager==0:
                return scan_marks(rest,mark(state)(owner),mark)
            return scan_marks(rest,state,mark)

def join_rows(prefix:List[Lease],rest:List[Lease])->List[Lease]:
    match prefix:
        case Nil(): return rest
        case Cons(row,more): return Cons(row,join_rows(more,rest))

def row_address(r:Lease)->Nat:
    match r:
        case Row(address,_,_,_): return address

def first_row(rows:List[Lease],address:Nat)->Maybe[Lease]:
    match rows:
        case Nil(): return Nothing()
        case Cons(row,rest):
            if row_address(row)==address: return Just(row)
            return first_row(rest,address)

def authenticated(rows:List[Lease],address:Nat,returned:Nat)->Bool:
    match first_row(rows,address):
        case Nothing():return False
        case Just(Row(_,owner,view,manager)):
            return (view and owner==returned) and manager==0

# Once unlinked, the intact release still owns Py_buffer.obj. The export
# decrement moves an obligation from before-debit to before-owner-drop;
# it does not relinquish that owner.
def release_owners(before_debit:Nat,before_drop:Nat)->Nat:
    return before_debit+before_drop

# Per-view accounting at source transaction boundaries. An installed
# acquisition has its borrowed frame until the actual Py_buffer owner
# increment completes. Removed rows transfer to the two release stages.
class Ledger(Data): pass
@dataclass(frozen=True)
class Balance(Ledger):
    listed:Nat
    acquiring:Nat
    before_debit:Nat
    before_drop:Nat
    exports_word:Nat
    owner_credits:Nat

class Move(Data): pass
@dataclass(frozen=True)
class Publish(Move): pass
@dataclass(frozen=True)
class AcquireOwner(Move): pass
@dataclass(frozen=True)
class Reclassify(Move): pass
@dataclass(frozen=True)
class Unlink(Move): pass
@dataclass(frozen=True)
class DebitExport(Move): pass
@dataclass(frozen=True)
class DropOwner(Move): pass

def initial_ledger()->Ledger:
    return Balance(0,0,0,0,0,0)

def ledger_step(s:Ledger,event:Move)->Ledger:
    match s:
        case Balance(rows,acquiring,debit,drop,exports_word,credits):
            match event:
                case Publish():
                    return Balance(rows+1,acquiring+1,debit,drop,exports_word+1,credits)
                case AcquireOwner():
                    if acquiring==0: return s
                    return Balance(rows,acquiring-1,debit,drop,exports_word,credits+1)
                case Reclassify():return s
                case Unlink():
                    if acquiring<rows:
                        return Balance(rows-1,acquiring,debit+1,drop,exports_word,credits)
                    return s
                case DebitExport():
                    if debit==0:return s
                    return Balance(rows,acquiring,debit-1,drop+1,monus(exports_word,1),credits)
                case DropOwner():
                    if drop==0:return s
                    return Balance(rows,acquiring,debit,drop-1,exports_word,monus(credits,1))

def ledger_run(s:Ledger,moves:List[Move])->Ledger:
    match moves:
        case Nil():return s
        case Cons(event,rest):return ledger_run(ledger_step(s,event),rest)
