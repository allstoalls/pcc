"""Ordinary non-identical counted-root publication.

The source separately retains the new ordinary value, writes the private
root word, then drops the displaced value. The middle write transfers the
new temporary counted credit into the slot and the old credit out. It
does not itself alter any header. The shared return-root write has a
borrowed protection interval instead of a counted credit. Valid root
slot registration and its protection remain caller witnesses.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.memory import Memory,At,Link,put

def published_root(m:Memory,b:Nat,o:Nat,new:Nat)->Memory:
    return put(m,At(b,o),0,Link(At(new,0)))
