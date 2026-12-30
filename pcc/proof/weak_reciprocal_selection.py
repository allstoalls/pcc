"""Connect admitted reciprocal-chain traversal to terminal queue selection."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite
from pcc.proof.prelude import Eq,And,Both,List,cong,trans
from pcc.proof.collection import Member
from pcc.proof.collector_rings import Chain
from pcc.proof.lists import append,kept,length
from pcc.proof.weak_reciprocal_links_source import linearize,chain_size,walk
from pcc.proof.weak_reciprocal_links import walk_observes_chain
from pcc.proof.weak_directory_selection_source import select
from pcc.proof.weak_directory_selection import directory_or_fallback
from pcc.proof.terminal_weakref_custody import all_detached
from pcc.proof.terminal_weakref_custody_source import prepare,detach_all,fields,queues,holds

def physical_selection(
        main_map:Fn[Nat,Nat],late_map:Fn[Nat,Nat],bucket_map:Fn[Nat,Nat],
        m:Nat,l:Nat,b:Nat,main:List[Nat],late:List[Nat],bucket:List[Nat],
        main_chain:Chain[main_map,m,main,0],late_chain:Chain[late_map,l,late,0],
        bucket_chain:Chain[bucket_map,b,bucket,0],
        main_live:Pi[Nat,lambda q:Fn[Member[q,main],Eq[q==0,False]]],
        late_live:Pi[Nat,lambda q:Fn[Member[q,late],Eq[q==0,False]]],
        bucket_live:Pi[Nat,lambda q:Fn[Member[q,bucket],Eq[q==0,False]]],
        enabled:Bool,eligible:Fn[Nat,Bool],
        projection:Eq[kept(linearize(bucket),eligible),kept(linearize(main),eligible)])->Eq[
        select(walk(main_map,m,chain_size(main)),walk(late_map,l,chain_size(late)),
            walk(bucket_map,b,chain_size(bucket)),enabled,eligible),
        kept(append(linearize(late),linearize(main)),eligible)]:
    match walk_observes_chain(main_map,m,main,main_chain,main_live):
        case Both(main_rows,_):
            match walk_observes_chain(late_map,l,late,late_chain,late_live):
                case Both(late_rows,_):
                    match walk_observes_chain(bucket_map,b,bucket,bucket_chain,bucket_live):
                        case Both(bucket_rows,_):
                            return rewrite(main_rows,rewrite(late_rows,rewrite(bucket_rows,
                                directory_or_fallback(linearize(main),linearize(late),
                                    linearize(bucket),enabled,eligible,projection))))

def selected_stream_custody(observed:list[Nat],exact:list[Nat],same:Eq[observed,exact])->And[
        Eq[fields(detach_all(prepare(length(observed)))),0],
        And[Eq[queues(detach_all(prepare(length(observed)))),length(exact)],
            Eq[holds(detach_all(prepare(length(observed)))),length(exact)]]]:
    match all_detached(length(observed)):
        case Both(a,Both(b,c)):
            n=cong(lambda rows:length(rows),same)
            return Both(a,Both(trans(b,n),trans(c,n)))

from pcc.proof.weak_directory_selection_source import count
from pcc.proof.weak_directory_selection import count_filter
from pcc.proof.runtime import linear

def selected_stream_has_no_duplicate(observed:list[Nat],main:List[Nat],late:List[Nat],
        eligible:Fn[Nat,Bool],row:Nat,
        same:Eq[observed,kept(append(linearize(late),linearize(main)),eligible)],
        unique:Eq[count(append(linearize(late),linearize(main)),row)<=1,True])->Eq[count(observed,row)<=1,True]:
    subset=count_filter(append(linearize(late),linearize(main)),row,eligible)
    return linear(cong(lambda rows:count(rows,row),same),subset,unique)

from pcc.proof.weak_chain_unique import actual_pair_no_duplicate,backward_head
from pcc.proof.prelude import Empty

def physical_queue_no_duplicate(
        main_map:Fn[Nat,Nat],late_map:Fn[Nat,Nat],bucket_map:Fn[Nat,Nat],prev:Fn[Nat,Nat],
        m:Nat,l:Nat,b:Nat,main:List[Nat],late:List[Nat],bucket:List[Nat],row:Nat,
        main_chain:Chain[main_map,m,main,0],late_chain:Chain[late_map,l,late,0],
        bucket_chain:Chain[bucket_map,b,bucket,0],
        main_live:Pi[Nat,lambda q:Fn[Member[q,main],Eq[q==0,False]]],
        late_live:Pi[Nat,lambda q:Fn[Member[q,late],Eq[q==0,False]]],
        bucket_live:Pi[Nat,lambda q:Fn[Member[q,bucket],Eq[q==0,False]]],
        a:List[Nat],c:List[Nat],
        a_chain:Fn[Member[row,main],Chain[prev,row,a,0]],
        c_chain:Fn[Member[row,late],Chain[prev,row,c,0]],
        a_live:Pi[Nat,lambda q:Fn[Member[q,a],Eq[q==0,False]]],
        c_live:Pi[Nat,lambda q:Fn[Member[q,c],Eq[q==0,False]]],
        a_head:Eq[backward_head(row,a),main_map(m)],
        c_head:Eq[backward_head(row,c),late_map(l)],
        different:Eq[main_map(m)==late_map(l),False],
        enabled:Bool,eligible:Fn[Nat,Bool],
        projection:Eq[kept(linearize(bucket),eligible),kept(linearize(main),eligible)])->Eq[
        count(select(walk(main_map,m,chain_size(main)),walk(late_map,l,chain_size(late)),
            walk(bucket_map,b,chain_size(bucket)),enabled,eligible),row)<=1,True]:
    same=physical_selection(main_map,late_map,bucket_map,m,l,b,main,late,bucket,main_chain,late_chain,bucket_chain,
        main_live,late_live,bucket_live,enabled,eligible,projection)
    unique=actual_pair_no_duplicate(main_map,late_map,prev,m,l,main,late,row,main_chain,late_chain,
        main_live,late_live,a,c,a_chain,c_chain,a_live,c_live,a_head,c_head,different)
    return selected_stream_has_no_duplicate(select(walk(main_map,m,chain_size(main)),walk(late_map,l,chain_size(late)),
        walk(bucket_map,b,chain_size(bucket)),enabled,eligible),main,late,eligible,row,same,unique)
