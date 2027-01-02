"""Exact actual successful track/materialize node initialization words.

On a completed successful new index publication under the source lease,
_track_shared and _materialize_one write object@0, scratch count@8=0,
and all node flags@16=0, even for recycled raw storage. The later query
is admitted after this complete publication, not between index insert
and owner/flag initialization. Untrack removes the old index before
recycling; whole incarnation history/lease admission is separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.prelude import Unit
from pcc.proof.memory import Memory,At,Link,Count,State,Bits,Flags,Out,bind,store,put


def fresh_flags()->Flags:return Bits(False,False,False,False,False,False,False)


def initialize_track_words(m:Memory,n:Nat,v:Nat)->Out[Unit]:
    return bind(store(m,At(n,0),0,Link(At(v,0))),lambda image:lambda _:
        bind(store(image,At(n,0),8,Count(nonneg(0))),lambda after:lambda _:
            store(after,At(n,0),16,State(fresh_flags()))))


def initialized_track(m:Memory,n:Nat,v:Nat)->Memory:
    return put(put(put(m,At(n,0),0,Link(At(v,0))),At(n,0),8,Count(nonneg(0))),At(n,0),16,State(fresh_flags()))
