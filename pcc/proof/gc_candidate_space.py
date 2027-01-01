"""Fresh admitted census bounds candidate-array space without word wrap."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,suc,linear
from pcc.proof.prelude import Eq,Refl,cong
from pcc.proof.collector_batch import length
from pcc.proof.lists import length as list_length
from pcc.proof.materialized_census import View,Materialized,Complete,Duplicate,Added,insert_new,empty,as_batch,step_codes
from pcc.proof.materialized_census_source import added_count
from pcc.proof.gc_candidate_before_mark import fresh_materialized_capacity


def added_bounded(results:list[Bool],start:Nat)->Eq[added_count(results,start)<=start+list_length(results),True]:
    match results:
        case []:return linear()
        case [True,*rest]:return linear(added_bounded(rest,suc(start)))
        case [False,*rest]:return linear(added_bounded(rest,start))


def one_code_per_census_row(v:View,rows:list[Nat],limit:Nat,result:View,
        run:Materialized[v,rows,limit,result])->Eq[list_length(step_codes(v,rows,limit,result,run)),list_length(rows)]:
    match rows,run:
        case [],Complete():return Refl()
        case [obj,*rest],Duplicate(_,more):
            return cong(lambda n:suc(n),one_code_per_census_row(v,rest,limit,result,more))
        case [obj,*rest],Added(node,_,_,_,_,_,_,_,_,more):
            return cong(lambda n:suc(n),one_code_per_census_row(insert_new(v,obj,node),rest,limit,result,more))


def fresh_candidates_bounded_by_input(rows:list[Nat],limit:Nat,result:View,
        run:Materialized[empty(),rows,limit,result])->Eq[length(as_batch(result.items))<=list_length(rows),True]:
    return linear(fresh_materialized_capacity(rows,limit,result,run),
        added_bounded(step_codes(empty(),rows,limit,result,run),0),
        one_code_per_census_row(empty(),rows,limit,result,run))


def fresh_candidate_byte_count_fits_signed_word(rows:list[Nat],limit:Nat,result:View,
        run:Materialized[empty(),rows,limit,result],
        admitted:Eq[list_length(rows)<=1152921504606846975,True])->Eq[
        8*length(as_batch(result.items))<=9223372036854775807,True]:
    return linear(fresh_candidates_bounded_by_input(rows,limit,result,run),admitted)
