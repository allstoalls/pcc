"""Arbitrary finite legal buffer acquisition/release histories.

Counted credits include Py_buffer.obj counts represented by managed edges
or by external references. Pending-acquisition rows still have their
registered root, not a fabricated count; pending-release rows retain
their actual counted owner until the separate object debit. Disabled
model moves are outside the legitimate source acquisition contract.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data,Nat,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Inl,Inr
from pcc.proof.collection import look
from pcc.proof.buffer_lease_roster_source import (
    Ledger,Balance,Move,Publish,AcquireOwner,Reclassify,Unlink,DebitExport,DropOwner,
    initial_ledger,ledger_step,ledger_run,
)

class Invariant[s:Ledger](Data): pass

@dataclass(frozen=True)
class Balanced[rows:Nat,acquiring:Nat,debit:Nat,drop:Nat,exports_word:Nat,credits:Nat](
        Invariant[Balance(rows,acquiring,debit,drop,exports_word,credits)]):
    exports_exact:Eq[exports_word,rows+debit]
    owners_exact:Eq[credits+acquiring,rows+debit+drop]
    valid_pending:Eq[acquiring<=rows,True]

def initial_exact()->Invariant[initial_ledger()]:
    return Balanced(Refl(),Refl(),Refl())

def step_keeps_ledger(s:Ledger,event:Move,inv:Invariant[s])->Invariant[ledger_step(s,event)]:
    match s,inv:
        case Balance(rows,acquiring,debit,drop,exports_word,credits),Balanced(exports_exact,owners_exact,valid):
            match event:
                case Publish():
                    return Balanced(linear(exports_exact),linear(owners_exact),linear(valid))
                case AcquireOwner():
                    match look(acquiring==0):
                        case Inl(zero):return rewrite(zero,inv)
                        case Inr(nonzero):
                            return rewrite(nonzero,Balanced(exports_exact,linear(owners_exact,nonzero),linear(valid)))
                case Reclassify():
                    return inv
                case Unlink():
                    match look(acquiring<rows):
                        case Inl(room):
                            return rewrite(room,Balanced(linear(exports_exact,room),linear(owners_exact,room),linear(room)))
                        case Inr(full):return rewrite(full,inv)
                case DebitExport():
                    match look(debit==0):
                        case Inl(zero):return rewrite(zero,inv)
                        case Inr(nonzero):
                            return rewrite(nonzero,Balanced(linear(exports_exact,nonzero),linear(owners_exact,nonzero),valid))
                case DropOwner():
                    match look(drop==0):
                        case Inl(zero):return rewrite(zero,inv)
                        case Inr(nonzero):
                            return rewrite(nonzero,Balanced(exports_exact,linear(owners_exact,valid,nonzero),valid))

def all_moves_exact(s:Ledger,moves:List[Move],inv:Invariant[s])->Invariant[ledger_run(s,moves)]:
    match moves:
        case Nil():return inv
        case Cons(event,rest):return all_moves_exact(ledger_step(s,event),rest,step_keeps_ledger(s,event,inv))

def every_legal_history_balances(moves:List[Move])->Invariant[ledger_run(initial_ledger(),moves)]:
    return all_moves_exact(initial_ledger(),moves,initial_exact())

def listed_count_never_above_export(rows:Nat,acquiring:Nat,debit:Nat,drop:Nat,exports_word:Nat,credits:Nat,
        inv:Invariant[Balance(rows,acquiring,debit,drop,exports_word,credits)])->Eq[rows<=exports_word,True]:
    match inv:
        case Balanced(exports_exact,_,_):return linear(exports_exact)

def owner_credits_cover_unlinked(rows:Nat,acquiring:Nat,debit:Nat,drop:Nat,exports_word:Nat,credits:Nat,
        inv:Invariant[Balance(rows,acquiring,debit,drop,exports_word,credits)])->Eq[debit+drop<=credits,True]:
    match inv:
        case Balanced(_,owners_exact,valid):return linear(owners_exact,valid)
