"""One actual survivor-row count cut, before its possible callback.

All pending rows represent ordinary counted owners after collector held
bits have been cleared. The next owner is derived from the unique
array's credit budget, then the actual pointer read and checked count
write consume it. Pending array words survive the header update, and
budget and count agreement are available at the exact cut before any
terminal work. The callback's later effects are *not* folded into this
one decrement.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Bool,nonneg,suc,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Cons,And,Both,Tt,monus,trans,sym,cong
from pcc.proof.arithmetic import zero_add
from pcc.proof.memory import Memory,At,Count,Done,bind,load_ptr,release,same_ptr
from pcc.proof.collection import into
from pcc.proof.collector_yard import every
from pcc.proof.collector_clear import Pays,can_pay,releases
from pcc.proof.collector_free import Named,NamedNext
from pcc.proof.collector_refinement import reads_ptr,step,and_false
from pcc.proof.heap_safety import Heap,Sound,Release,perform
from pcc.proof.candidate_revalidation import counted
from pcc.proof.checked_count_words_source import checked_drop
from pcc.proof.gc_checked_count_word_agreement import actual_checked_drop
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_drop_owner_rows import owner_budget_next
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_private_tail_named_frame import suffix_frame


def header_positive(c:Nat,o:Nat,internal:Nat,held:Bool,owned:Eq[1<=o,True],exact:Eq[c,counted(o,internal,held)])->Eq[1<=c,True]:
    match held:
        case False:return linear(owned,exact)
        case True:return linear(owned,exact)


def next_count_cut(h:Heap,m:Memory,b:Nat,i:Nat,u:Nat,rest:List[Nat],
        named:Named[m,b,0,i,Cons(u,rest)],apart:Eq[b==u,False],
        good:Sound[h],words:CountWords(h,m),budget:Pays(lambda v:every(v),h.owners,Cons(u,rest)))->And[
        Eq[bind(load_ptr(m,At(b,i*8),0),lambda image:lambda p:release(image,p)),Done(checked_drop(m,u,h.counts(u)),Tt())],
        And[Sound[perform(h,Release(u))],And[CountWords(perform(h,Release(u)),checked_drop(m,u,h.counts(u))),
            And[Pays(lambda v:every(v),perform(h,Release(u)).owners,rest),
                Named[checked_drop(m,u,h.counts(u)),b,0,suc(i),rest]]]]]:
    owned:Eq[1<=h.owners(u),True]=linear(can_pay(lambda v:every(v),h.owners,u,rest,budget,Refl()))
    positive=header_positive(h.counts(u),h.owners(u),into(h.edges,u),h.held(u),owned,good.exact(u))
    done=actual_checked_drop(h,m,u,words,good,owned,positive)
    match named:
        case NamedNext(word,more):
            memory=checked_drop(m,u,h.counts(u))
            at_word=trans(cong(lambda o:m.heap(b)(o),sym(zero_add(i*8))),word)
            exact=trans(cong(lambda result:bind(result,lambda image:lambda p:release(image,p)),reads_ptr(m,At(b,i*8),0,At(u,0),at_word)),
                releases(m,u,h.counts(u),words(u)(good.owned(u)(owned)),linear(positive)))
            tail=suffix_frame(m,memory,b,0,suc(i),rest,more,lambda o:put_away(m,u,0,Count(nonneg(monus(h.counts(u),1))),b,o,
                rewrite(apart,and_false(o==0))))
            return Both(exact,Both(done.left,Both(done.right,Both(owner_budget_next(h,u,rest,budget),tail))))
