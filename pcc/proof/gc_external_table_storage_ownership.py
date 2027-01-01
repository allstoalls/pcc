"""Managed dict/set raw-table ownership publication and replacement.

A private allocated table, including a previously kept copy, is not
yet a second published backing. Its successful adoption is a map
publication; replacement additionally retires the former raw backing.
The generic allocation map transition proves all other live owners
unchanged. Actual allocator freshness and source locking are explicit.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,rewrite
from pcc.proof.prelude import Eq,Refl,Maybe,Just,Nothing
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.gc_list_storage_identity import Storage,External,list_owner,Backing,ExternalBacking,publish,preserve_other
from pcc.proof.gc_list_storage_retarget import retarget,retargeted_owner,retired_external,other_after_retarget


class TablePublished[thing:Fn[Nat,Bool],owners:Fn[Nat,Maybe[Nat]],owner:Nat,new:Nat](Data):
    pass


@dataclass(frozen=True)
class Published[thing:Fn[Nat,Bool],owners:Fn[Nat,Maybe[Nat]],owner:Nat,new:Nat](TablePublished[thing,owners,owner,new]):
    backing:Backing[thing,publish(owners,owner,new),External(owner,new)]
    previous:Pi[Storage,lambda s:Fn[Backing[thing,owners,s],Backing[thing,publish(owners,owner,new),s]]]


def publish_table(thing:Fn[Nat,Bool],owners:Fn[Nat,Maybe[Nat]],owner:Nat,new:Nat,live:Eq[thing(owner),True],
        raw:Eq[thing(new),False],private:Eq[owners(new),Nothing()])->TablePublished[thing,owners,owner,new]:
    return Published(ExternalBacking(live,raw,rewrite(nat_eq_refl(new),Refl())),
        lambda s:lambda other:preserve_other(thing,owners,s,other,owner,new,private))


class TableReplaced[thing:Fn[Nat,Bool],owners:Fn[Nat,Maybe[Nat]],owner:Nat,old:Nat,new:Nat](Data):
    pass


@dataclass(frozen=True)
class Replaced[thing:Fn[Nat,Bool],owners:Fn[Nat,Maybe[Nat]],owner:Nat,old:Nat,new:Nat](TableReplaced[thing,owners,owner,old,new]):
    backing:Backing[thing,retarget(owners,External(owner,old),new),External(owner,new)]
    retired:Eq[retarget(owners,External(owner,old),new)(old),Nothing[Nat]()]
    previous:Pi[Storage,lambda s:Fn[Backing[thing,owners,s],Eq[list_owner(s)==owner,False],
        Backing[thing,retarget(owners,External(owner,old),new),s]]]


def replace_table(thing:Fn[Nat,Bool],owners:Fn[Nat,Maybe[Nat]],owner:Nat,old:Nat,new:Nat,
        backing:Backing[thing,owners,External(owner,old)],raw:Eq[thing(new),False],
        private:Eq[owners(new),Nothing()])->TableReplaced[thing,owners,owner,old,new]:
    return Replaced(retargeted_owner(thing,owners,External(owner,old),backing,new,raw,private),
        retired_external(owners,owner,old,new),
        lambda s:lambda other:lambda different:other_after_retarget(thing,owners,External(owner,old),s,backing,other,different,new,private))
