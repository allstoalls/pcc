"""Empty FIFO publication writes only the new raw record and stack pair."""
from __future__ import annotations
from pcc.proof.runtime import Nat,rewrite
from pcc.proof.prelude import Eq,Refl,And,trans
from pcc.proof.memory import Memory,At,Null,Link,put
from pcc.proof.collector_refinement import and_false
from pcc.proof.managed_registry_heap import born_memory
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_deferred_queue_append_empty import appended_empty,cell_words


def empty_append_outside(m:Memory,p:Nat,u:Nat,q:Nat,o:Nat,apart:And[Eq[q==m.next,False],Eq[q==p,False]])->Eq[
        appended_empty(m,p,u).heap(q)(o),m.heap(q)(o)]:
    c=m.next
    raw=born_memory(m,16)
    one=put(raw,At(c,0),0,Link(Null()))
    two=cell_words(raw,c,u)
    three=put(two,At(p,0),0,Link(At(c,0)))
    return trans(put_away(three,p,8,Link(At(c,0)),q,o,rewrite(apart.right,and_false(o==8))),
        trans(put_away(two,p,0,Link(At(c,0)),q,o,rewrite(apart.right,and_false(o==0))),
            trans(put_away(one,c,8,Link(At(u,0)),q,o,rewrite(apart.left,and_false(o==8))),
                trans(put_away(raw,c,0,Link(Null()),q,o,rewrite(apart.left,and_false(o==0))),rewrite(apart.left,Refl())))))
