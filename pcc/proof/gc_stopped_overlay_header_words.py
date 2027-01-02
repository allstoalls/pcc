"""Physical count overlay through stopped source debits of surviving objects.

A forced-free object's own header is intentionally zero before actual
deallocation. The invariant therefore ranges only over final surviving
allocation identities. Early rows already contribute to the initial
Ready count. Ordinary debits decrement logical and physical counts;
deferred debits decrement logical count and append one late FIFO owner.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,Type,nonneg,rewrite,linear,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Tt,trans,sym,cong,monus,Inl,Inr,subst
from pcc.proof.memory import Memory,World,At,Link,Null,Count,Done,put,release,same_ptr,Ptr
from pcc.proof.heap_safety import lowered
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl,band_left,band_right,monus_back
from pcc.proof.collector_refinement import look,and_false,one_if
from pcc.proof.collector_batch import at
from pcc.proof.collector_clear import refs_to,releases,slot_goes,lets_live,lets_dead,spends,spends_live,spends_dead
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.callback_hold_ownership import append
from pcc.proof.gc_deferred_owner_transfer_exact import conserved
from pcc.proof.gc_refcount_word_agreement import flipped_false
from pcc.proof.gc_deferred_clear_transfer import cleared_word,owner_append_one,nonempty_append_outside
from pcc.proof.gc_deferred_queue_empty_frame import empty_append_outside
from pcc.proof.gc_deferred_queue_append_empty import appended_empty
from pcc.proof.gc_deferred_queue_append_nonempty import appended_nonempty
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,owner_rows
from pcc.proof.gc_deferred_queue_link_tail import last_cell,append_row
from pcc.proof.collector_disposal_source import pcc_gc_cycle_clear_slot,pcc_gc_cycle_is_unreachable
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.gc_stopped_reserved_debit_budget import ReservePays,reserved_head,reserved_last_from_word
from pcc.proof.collector_dispose import Deal,Ready,remains
from pcc.proof.gc_instance_class_deferred_source import class_then_pay
from pcc.proof.gc_instance_class_deferred_route import actual_class_nonterminal


def physical_count(f:Fn[Nat,Nat],late:List[QueueRow],q:Nat)->Nat:
    return f(q)+refs_to(q,owner_rows(late))


def HeaderOverlay(m:Memory,keep:Fn[Nat,Bool],f:Fn[Nat,Nat],late:List[QueueRow])->Type:
    return Pi[Nat,lambda q:Fn[Eq[keep(q),True],Eq[m.heap(q)(0),Count(nonneg(physical_count(f,late,q)))]]]


def survivor_keep(d:Deal,q:Nat)->Bool:
    return remains(d.j.s.thing,d.j.freed,q)


def zero_overlay(f:Fn[Nat,Nat],q:Nat)->Eq[f(q),physical_count(f,Nil(),q)]:
    return linear()


def ready_surviving_headers(d:Deal,r:Ready[d])->HeaderOverlay(d.m,lambda q:survivor_keep(d,q),d.counts,Nil()):
    return lambda q:lambda kept:trans(r.kept.counted(q)(band_left(d.j.s.thing(q),not d.j.freed(q),kept)),
        cong(lambda n:Count(nonneg(n)),zero_overlay(d.counts,q)))


def admitted_header_frame(m:Memory,after:Memory,keep:Fn[Nat,Bool],f:Fn[Nat,Nat],late:List[QueueRow],
        old:HeaderOverlay(m,keep,f,late),frame:Pi[Nat,lambda q:Fn[Eq[keep(q),True],Eq[after.heap(q)(0),m.heap(q)(0)]]])->HeaderOverlay(after,keep,f,late):
    return lambda q:lambda live:trans(frame(q)(live),old(q)(live))


def link_not_header(m:Memory,keep:Fn[Nat,Bool],f:Fn[Nat,Nat],late:List[QueueRow],b:Nat,o:Nat,p:Ptr,
        word:Eq[m.heap(b)(o),Link(p)],old:HeaderOverlay(m,keep,f,late),q:Nat,live:Eq[keep(q),True])->Eq[same_ptr(At(q,0),At(b,o)),False]:
    match look(same_ptr(At(q,0),At(b,o))):
        case Inr(no):return no
        case Inl(yes):
            match nat_eq_true(q,b,band_right(0==o,q==b,yes)),nat_eq_true(0,o,band_left(0==o,q==b,yes)):
                case Refl(),Refl():
                    clash:Eq[Count(nonneg(physical_count(f,late,q))),Link(p)]=trans(sym(old(q)(live)),word)
                    return impossible(clash)


def clear_link_headers(m:Memory,keep:Fn[Nat,Bool],f:Fn[Nat,Nat],late:List[QueueRow],b:Nat,o:Nat,p:Ptr,
        word:Eq[m.heap(b)(o),Link(p)],old:HeaderOverlay(m,keep,f,late))->HeaderOverlay(cleared_word(m,b,o),keep,f,late):
    return admitted_header_frame(m,cleared_word(m,b,o),keep,f,late,old,
        lambda q:lambda live:put_away(m,b,o,Link(Null()),q,0,link_not_header(m,keep,f,late,b,o,p,word,old,q,live)))


def clear_header_frame(m:Memory,keep:Fn[Nat,Bool],f:Fn[Nat,Nat],late:List[QueueRow],b:Nat,o:Nat,v:Nat,
        word:Eq[m.heap(b)(o),Link(At(v,0))],old:HeaderOverlay(m,keep,f,late))->HeaderOverlay(cleared_word(m,b,o),keep,f,late):
    return clear_link_headers(m,keep,f,late,b,o,At(v,0),word,old)


def raw_link_apart(m:Memory,keep:Fn[Nat,Bool],f:Fn[Nat,Nat],late:List[QueueRow],block:Nat,p:Ptr,
        word:Eq[m.heap(block)(0),Link(p)],old:HeaderOverlay(m,keep,f,late),q:Nat,live:Eq[keep(q),True])->Eq[q==block,False]:
    match look(q==block):
        case Inr(no):return no
        case Inl(yes):
            match nat_eq_true(q,block,yes):
                case Refl():
                    clash:Eq[Count(nonneg(physical_count(f,late,block))),Link(p)]=trans(sym(old(block)(live)),word)
                    return impossible(clash)


def debit_count(f:Fn[Nat,Nat],v:Nat)->Fn[Nat,Nat]:
    return at(v,monus(f(v),1),f)


def debit_same(f:Fn[Nat,Nat],v:Nat,q:Nat)->Eq[debit_count(f,v)(q),lowered(f,v)(q)]:
    match look(q==v):
        case Inr(no):return rewrite(no,rewrite(flipped_false(q,v,no),Refl()))
        case Inl(yes):
            match nat_eq_true(q,v,yes):
                case Refl():return rewrite(nat_eq_refl(v),Refl())


def debited(m:Memory,f:Fn[Nat,Nat],late:List[QueueRow],v:Nat)->Memory:
    return put(m,At(v,0),0,Count(nonneg(monus(physical_count(f,late,v),1))))


def after_one(n:Nat,extra:Nat,positive:Eq[1<=n,True])->Eq[monus(n+extra,1),monus(n,1)+extra]:
    return linear(monus_back(n,1,positive),monus_back(n+extra,1,linear(positive)))


def normal_overlay_at(m:Memory,keep:Fn[Nat,Bool],f:Fn[Nat,Nat],late:List[QueueRow],v:Nat,ordinary:Eq[1<=f(v),True],
        old:HeaderOverlay(m,keep,f,late),q:Nat,live:Eq[keep(q),True])->Eq[debited(m,f,late,v).heap(q)(0),Count(nonneg(physical_count(debit_count(f,v),late,q)))]: 
    match look(q==v):
        case Inr(no):
            return trans(put_away(m,v,0,Count(nonneg(monus(physical_count(f,late,v),1))),q,0,rewrite(no,Refl())),
                trans(old(q)(live),rewrite(no,Refl())))
        case Inl(yes):
            match nat_eq_true(q,v,yes):
                case Refl():
                    same:Eq[monus(physical_count(f,late,v),1),physical_count(debit_count(f,v),late,v)]=rewrite(nat_eq_refl(v),after_one(f(v),refs_to(v,owner_rows(late)),ordinary))
                    return trans(put_here(m,v,0,Count(nonneg(monus(physical_count(f,late,v),1)))),cong(lambda n:Count(nonneg(n)),same))


def normal_overlay(m:Memory,keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],late:List[QueueRow],v:Nat,kids:List[Nat],
        pays:ReservePays(skip,reserved,f,Cons(v,kids)),debit:Eq[skip(v),False],
        old:HeaderOverlay(m,keep,f,late))->HeaderOverlay(debited(m,f,late,v),keep,spends(skip,f,v),late):
    paid:Eq[1<=f(v),True]=linear(reserved_head(skip,reserved,f,v,kids,pays,debit))
    return subst(lambda counts:HeaderOverlay(debited(m,f,late,v),keep,counts,late),sym(spends_live(skip,f,v,debit)),
        lambda q:lambda live:normal_overlay_at(m,keep,f,late,v,paid,old,q,live))


def deferred_overlay_count(f:Fn[Nat,Nat],late:List[QueueRow],cell:Nat,v:Nat,q:Nat,ordinary:Eq[1<=f(v),True])->Eq[
        physical_count(debit_count(f,v),append_row(late,cell,v),q),physical_count(f,late,q)]:
    actual=cong(lambda owners:debit_count(f,v)(q)+refs_to(q,owners),owner_append_one(late,cell,v))
    moved=cong(lambda n:n+refs_to(q,append(owner_rows(late),Cons(v,Nil()))),debit_same(f,v,q))
    return trans(actual,trans(moved,conserved(f,owner_rows(late),v,q,ordinary)))


def transferred_headers(m:Memory,after:Memory,keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],late:List[QueueRow],cell:Nat,v:Nat,kids:List[Nat],
        pays:ReservePays(skip,reserved,f,Cons(v,kids)),debit:Eq[skip(v),False],
        old:HeaderOverlay(m,keep,f,late),frame:Pi[Nat,lambda q:Fn[Eq[keep(q),True],Eq[after.heap(q)(0),m.heap(q)(0)]]])->HeaderOverlay(
            after,keep,spends(skip,f,v),append_row(late,cell,v)):
    paid:Eq[1<=f(v),True]=linear(reserved_head(skip,reserved,f,v,kids,pays,debit))
    return subst(lambda counts:HeaderOverlay(after,keep,counts,append_row(late,cell,v)),sym(spends_live(skip,f,v,debit)),
        lambda q:lambda live:trans(frame(q)(live),trans(old(q)(live),cong(lambda n:Count(nonneg(n)),sym(deferred_overlay_count(f,late,cell,v,q,paid))))))


def late_empty_clear_headers(m:Memory,keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],
        b:Nat,o:Nat,p:Nat,v:Nat,kids:List[Nat],pays:ReservePays(skip,reserved,f,Cons(v,kids)),debit:Eq[skip(v),False],
        old:HeaderOverlay(m,keep,f,Nil()),word:Eq[m.heap(b)(o),Link(At(v,0))],
        fresh:Pi[Nat,lambda q:Fn[Eq[keep(q),True],Eq[q==m.next,False]]],pair:Eq[m.heap(p)(0),Link(Null())])->HeaderOverlay(
            appended_empty(cleared_word(m,b,o),p,v),keep,spends(skip,f,v),Cons(Row(m.next,v),Nil())):
    return transferred_headers(cleared_word(m,b,o),appended_empty(cleared_word(m,b,o),p,v),keep,skip,reserved,f,Nil(),m.next,v,kids,pays,debit,
        clear_header_frame(m,keep,f,Nil(),b,o,v,word,old),lambda q:lambda live:
            empty_append_outside(cleared_word(m,b,o),p,v,q,0,Both(fresh(q)(live),raw_link_apart(m,keep,f,Nil(),p,Null(),pair,old,q,live))))


def late_nonempty_clear_headers(m:Memory,keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],late:List[QueueRow],
        b:Nat,o:Nat,p:Nat,c:Nat,rest:List[QueueRow],v:Nat,kids:List[Nat],pays:ReservePays(skip,reserved,f,Cons(v,kids)),debit:Eq[skip(v),False],
        old:HeaderOverlay(m,keep,f,late),word:Eq[m.heap(b)(o),Link(At(v,0))],
        fresh:Pi[Nat,lambda q:Fn[Eq[keep(q),True],Eq[q==m.next,False]]],
        pair:Eq[m.heap(p)(0),Link(At(c,0))],tail:Eq[m.heap(last_cell(c,rest))(0),Link(Null())])->HeaderOverlay(
            appended_nonempty(cleared_word(m,b,o),p,c,rest,v),keep,spends(skip,f,v),append_row(late,m.next,v)):
    return transferred_headers(cleared_word(m,b,o),appended_nonempty(cleared_word(m,b,o),p,c,rest,v),keep,skip,reserved,f,late,m.next,v,kids,pays,debit,
        clear_header_frame(m,keep,f,late,b,o,v,word,old),lambda q:lambda live:
            nonempty_append_outside(cleared_word(m,b,o),p,c,rest,v,q,0,Both(fresh(q)(live),
                Both(raw_link_apart(m,keep,f,late,p,At(c,0),pair,old,q,live),
                    raw_link_apart(m,keep,f,late,last_cell(c,rest),Null(),tail,old,q,live)))))


def ordinary_clear_source(w:World,m:Memory,keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],late:List[QueueRow],
        b:Nat,o:Nat,v:Nat,kids:List[Nat],pays:ReservePays(skip,reserved,f,Cons(v,kids)),debit:Eq[skip(v),False],
        old:HeaderOverlay(m,keep,f,late),word:Eq[m.heap(b)(o),Link(At(v,0))],live:Eq[keep(v),True],
        nonterminal:Eq[2<=physical_count(f,late,v),True],dead:Bool,tag:Int,
        query:Eq[pcc_gc_cycle_is_unreachable(w,cleared_word(m,b,o),At(v,0)),Done(cleared_word(m,b,o),one_if(dead))],
        tagword:Eq[cleared_word(m,b,o).heap(v)(8),Count(tag)],bypass:Eq[dead and not deferred_kind(tag),False])->And[
            Eq[pcc_gc_cycle_clear_slot(w,m,At(b,o),nonneg(1),Null()),Done(debited(cleared_word(m,b,o),f,late,v),Tt())],
            HeaderOverlay(debited(cleared_word(m,b,o),f,late,v),keep,spends(skip,f,v),late)]:
    cleared=cleared_word(m,b,o)
    frame=clear_header_frame(m,keep,f,late,b,o,v,word,old)
    actual=slot_goes(w,m,b,o,nonneg(1),At(v,0),debited(cleared,f,late,v),Refl(),word,
        lets_live(w,cleared,v,physical_count(f,late,v),dead,tag,query,tagword,bypass,frame(v)(live),linear(nonterminal)))
    return Both(actual,normal_overlay(cleared,keep,skip,reserved,f,late,v,kids,pays,debit,frame))


def forced_clear_source(w:World,m:Memory,keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],f:Fn[Nat,Nat],late:List[QueueRow],b:Nat,o:Nat,v:Nat,
        old:HeaderOverlay(m,keep,f,late),word:Eq[m.heap(b)(o),Link(At(v,0))],dead:Bool,tag:Int,skipped:Eq[skip(v),True],
        query:Eq[pcc_gc_cycle_is_unreachable(w,cleared_word(m,b,o),At(v,0)),Done(cleared_word(m,b,o),one_if(dead))],
        tagword:Eq[cleared_word(m,b,o).heap(v)(8),Count(tag)],bypass:Eq[dead and not deferred_kind(tag),True])->And[
            Eq[pcc_gc_cycle_clear_slot(w,m,At(b,o),nonneg(1),Null()),Done(cleared_word(m,b,o),Tt())],
            HeaderOverlay(cleared_word(m,b,o),keep,spends(skip,f,v),late)]:
    actual=slot_goes(w,m,b,o,nonneg(1),At(v,0),cleared_word(m,b,o),Refl(),word,
        lets_dead(w,cleared_word(m,b,o),v,dead,tag,query,tagword,bypass))
    return Both(actual,subst(lambda counts:HeaderOverlay(cleared_word(m,b,o),keep,counts,late),sym(spends_dead(skip,f,v,skipped)),
        clear_header_frame(m,keep,f,late,b,o,v,word,old)))


def actual_class_normal_source(m:Memory,owner:Nat,keep:Fn[Nat,Bool],skip:Fn[Nat,Bool],reserved:Fn[Nat,Nat],f:Fn[Nat,Nat],late:List[QueueRow],
        v:Nat,kids:List[Nat],pays:ReservePays(skip,reserved,f,Cons(v,kids)),debit:Eq[skip(v),False],
        old:HeaderOverlay(m,keep,f,late),word:Eq[m.heap(owner)(16),Link(At(v,0))],live:Eq[keep(v),True],
        nonterminal:Eq[2<=physical_count(f,late,v),True])->And[
            Eq[class_then_pay(m,owner),Done(debited(cleared_word(m,owner,16),f,late,v),Tt())],
            HeaderOverlay(debited(cleared_word(m,owner,16),f,late,v),keep,spends(skip,f,v),late)]:
    frame=clear_header_frame(m,keep,f,late,owner,16,v,word,old)
    return Both(actual_class_nonterminal(m,owner,v,physical_count(f,late,v),word,old(v)(live),nonterminal),
        normal_overlay(cleared_word(m,owner,16),keep,skip,reserved,f,late,v,kids,pays,debit,frame))
