"""The actual append/free output names the combined release owners.

The normal prefix is emitted by the physical disposal loop. A record
whose current node failed revalidation contributes its original
object exactly once; accepted records never appear in this suffix.
The physical append run therefore produces the exact Named witness
required by the source release loop, rather than assuming it.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,rewrite,suc
from pcc.proof.prelude import Eq,Refl,List,Maybe,Nil,Cons,Just,Nothing,And,Both,Inl,Inr,cong,subst,trans
from pcc.proof.memory import Memory,At,Done,is_gone
from pcc.proof.collector_batch import length
from pcc.proof.collector_free import Named
from pcc.proof.collector_refinement import look
from pcc.proof.collector_settle import left_of
from pcc.proof.collector_finish import size_of
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured,valid,outcomes
from pcc.proof.callback_hold_ownership import append,dropped,survivors,releases
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects
from pcc.proof.gc_callback_release_suffix import ActualVerdicts,real_survivors
from pcc.proof.gc_callback_append_run import Run,complete_append,copied
from pcc.proof.managed_registry_heap import retired_memory
from pcc.proof.callback_append_release_source import append_records


def dropped_items(records:List[Record])->List[Maybe[Nat]]:
    match records:
        case Nil():return Nil()
        case Cons(EmptyRecord(),rest):return Cons(Nothing(),dropped_items(rest))
        case Cons(Captured(q,saved,current,owner,held,retire),rest):
            return Cons(Nothing() if valid(Captured(q,saved,current,owner,held,retire)) else Just(q),dropped_items(rest))


def exact_dropped(records:List[Record])->Eq[copied(dropped_items(records)),dropped(outcomes(records))]:
    match records:
        case Nil():return Refl()
        case Cons(EmptyRecord(),rest):return exact_dropped(rest)
        case Cons(Captured(q,saved,current,owner,held,retire),rest):
            match look(valid(Captured(q,saved,current,owner,held,retire))):
                case Inr(no):return rewrite(no,cong(lambda xs:Cons(q,xs),exact_dropped(rest)))
                case Inl(yes):
                    match retire:
                        case True:return rewrite(yes,exact_dropped(rest))
                        case False:return rewrite(yes,exact_dropped(rest))


def captured_row_count(records:List[Record])->Eq[length(dropped_items(records)),length(original_objects(records))]:
    match records:
        case Nil():return Refl()
        case Cons(EmptyRecord(),rest):return cong(suc,captured_row_count(rest))
        case Cons(Captured(q,saved,current,owner,held,retire),rest):
            return cong(suc,captured_row_count(rest))


def actual_combined_array(m:Memory,b:Nat,count:Nat,bag:Nat,index:Nat,records:List[Record],end:Memory,final:Nat,
        freed:Fn[Nat,Bool],verdicts:ActualVerdicts[freed,records],
        run:Run[m,b,count,0,bag,index,dropped_items(records),end,final],
        prefix:Named[m,bag,0,0,left_of(freed,revalidated_objects(records))],
        size:Eq[size_of(left_of(freed,revalidated_objects(records))),index],apart:Eq[bag==b,False],
        record_live:Eq[is_gone(end.heap(b)(0)),False])->And[
            Eq[append_records(length(dropped_items(records)),m,At(b,0),count,bag,index),Done(retired_memory(end,b),final)],
            Named[retired_memory(end,b),bag,0,0,releases(outcomes(records))]]:
    front=left_of(freed,revalidated_objects(records))
    actual=complete_append(m,b,count,bag,index,dropped_items(records),end,final,run,front,prefix,size,apart,record_live)
    combined=trans(cong(lambda xs:append(xs,copied(dropped_items(records))),real_survivors(freed,records,verdicts)),
        cong(lambda xs:append(survivors(outcomes(records)),xs),exact_dropped(records)))
    return Both(actual.left,subst(lambda xs:Named[retired_memory(end,b),bag,0,0,xs],combined,actual.right))
