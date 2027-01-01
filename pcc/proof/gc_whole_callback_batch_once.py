"""Connect fresh census uniqueness through callback revalidation to Prepared."""
from __future__ import annotations

from pcc.proof.runtime import Nat, Fn, Bool
from pcc.proof.prelude import Eq, List
from pcc.proof.memory import Flags
from pcc.proof.materialized_census import Materialized, View, empty, as_batch
from pcc.proof.collector_select import picked
from pcc.proof.collector_dispose import Deal
from pcc.proof.collector_settle import Once
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_materialized_batch_once import fresh_candidate_once
from pcc.proof.gc_revalidated_batch_once import original_objects, revalidated_objects, transferred_once


def callback_preparation_once(d:Deal,rows:list[Nat],limit:Nat,result:View,
        run:Materialized[empty(),rows,limit,result],test:Fn[Flags,Bool],g:Fn[Nat,Flags],total:Fn[Nat,Nat],
        records:List[Record],
        captured:Eq[original_objects(records),as_batch(picked(test,g,total,as_batch(result.items)))],
        revalidated:Eq[revalidated_objects(records),d.items])->Once(d.items):
    return transferred_once(records,as_batch(picked(test,g,total,as_batch(result.items))),d.items,
        captured,revalidated,fresh_candidate_once(rows,limit,result,run,test,g,total))
