"""Graph-locked class-cache publication outcomes.

The private constructor leaves a mortal, unlisted, untracked candidate.
The winner's successful list allocation is followed by immortality and
release publication while the graph lock excludes list readers. A loser
or allocation failure releases its still-counted frame owner.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Data
from dataclasses import dataclass

class Outcome(Data):pass

@dataclass(frozen=True)
class End(Outcome):
    listed:Bool
    tracked:Bool
    immortal:Bool
    winner_owner:Nat
    released_owner:Nat

def private_listed()->Bool:return False

def private_tracked()->Bool:return False

def private_immortal()->Bool:return False

def commit(bound:Bool,allocated:Bool)->Outcome:
    return End(True,False,True,1,0) if not bound and allocated else End(False,False,False,0,1)

def visible(listed:Bool,tracked:Bool)->Bool:
    return listed or tracked
