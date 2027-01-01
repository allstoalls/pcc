"""Carry uniqueness through the actual pre-callback export-filter branch."""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat,Fn
from pcc.proof.prelude import List,Eq
from pcc.proof.memory import Flags
from pcc.proof.materialized_census import View,Materialized,empty,as_batch
from pcc.proof.collector_select import picked
from pcc.proof.collector_settle import Once
from pcc.proof.collector_dispose import Deal
from pcc.proof.gc_materialized_batch_once import fresh_candidate_once
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects,transferred_once
from pcc.proof.gc_candidate_compaction import filtered,filter_preserves_once


def initial_candidates(us:List[Nat],keep:Fn[Nat,Bool],changed:Bool)->List[Nat]:
    return filtered(us,keep) if changed else us


def filter_branch_once(us:List[Nat],keep:Fn[Nat,Bool],changed:Bool,
        before:Once(as_batch(us)))->Once(as_batch(initial_candidates(us,keep,changed))):
    match changed:
        case True:return filter_preserves_once(us,keep,before)
        case False:return before


def filtered_callback_preparation_once(d:Deal,rows:list[Nat],limit:Nat,result:View,
        run:Materialized[empty(),rows,limit,result],test:Fn[Flags,Bool],g:Fn[Nat,Flags],total:Fn[Nat,Nat],
        keep:Fn[Nat,Bool],changed:Bool,records:List[Record],
        captured:Eq[original_objects(records),
            as_batch(initial_candidates(picked(test,g,total,as_batch(result.items)),keep,changed))],
        revalidated:Eq[revalidated_objects(records),d.items])->Once(d.items):
    selected=picked(test,g,total,as_batch(result.items))
    original=initial_candidates(selected,keep,changed)
    return transferred_once(records,as_batch(original),d.items,captured,revalidated,
        filter_branch_once(selected,keep,changed,fresh_candidate_once(rows,limit,result,run,test,g,total)))
