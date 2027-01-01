"""The locked field store is an ownership move with unchanged headers.

It occurs between the actual ordinary retain and displaced-owner drop,
so either counted credit is still represented if a stop happens before
or after publication. The physical slot is disjoint from every object
header, and the old value is the one actually read while locked.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Bool
from pcc.proof.prelude import Eq,And,Both,trans
from pcc.proof.memory import Memory,At,Link,Count,same_ptr
from pcc.proof.collection import Ref,Member
from pcc.proof.heap_safety import Heap,Sound,Take,Give,Run,Then,Stop,perform,run_good
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.gc_mutator_field_moves import raise_preserves_positive
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.field_rebind_words_source import published_word


def publish_state(h:Heap,source:Nat,old:Nat,new:Nat)->Heap:
    return perform(perform(h,Take(source,old)),Give(source,new))


def publish_run(h:Heap,source:Nat,old:Nat,new:Nat,source_live:Eq[h.live(source),True],
        old_edge:Member[Ref(source,old),h.edges],new_credit:Eq[1<=h.owners(new),True])->Run[
        h,publish_state(h,source,old,new)]:
    return Then(Take(source,old),old_edge,
        Then(Give(source,new),Both(source_live,raise_preserves_positive(h.owners,old,new,new_credit)),Stop()))


def unchanged_header(h:Heap,m:Memory,source:Nat,b:Nat,o:Nat,old:Nat,new:Nat,
        words:CountWords(h,m),apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[same_ptr(At(q,0),At(b,o)),False]]])->CountWords(
        publish_state(h,source,old,new),published_word(m,b,o,new)):
    return lambda q:lambda live:trans(put_away(m,b,o,Link(At(new,0)),q,0,apart(q)(live)),words(q)(live))


def actual_field_publication(h:Heap,m:Memory,source:Nat,b:Nat,o:Nat,old:Nat,new:Nat,
        words:CountWords(h,m),good:Sound[h],source_live:Eq[h.live(source),True],
        old_edge:Member[Ref(source,old),h.edges],new_credit:Eq[1<=h.owners(new),True],
        old_word:Eq[m.heap(b)(o),Link(At(old,0))],
        apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[same_ptr(At(q,0),At(b,o)),False]]])->And[
        Eq[m.heap(b)(o),Link(At(old,0))],
        And[Eq[published_word(m,b,o,new).heap(b)(o),Link(At(new,0))],
        And[Sound[publish_state(h,source,old,new)],CountWords(publish_state(h,source,old,new),published_word(m,b,o,new))]]]:
    return Both(old_word,Both(put_here(m,b,o,Link(At(new,0))),
        Both(run_good(h,publish_state(h,source,old,new),publish_run(h,source,old,new,source_live,old_edge,new_credit),good),
            unchanged_header(h,m,source,b,o,old,new,words,apart))))
