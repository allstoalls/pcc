"""Bind the state-only stores of the actual callback capture/revalidation."""
from pathlib import Path
import sys
from pcc.proof.extract_callback_hold_ownership import SOURCE,translate as check_source

def translate(source=SOURCE):
    check_source(source)
    return '''"""The captured record's state word is at byte eight of a 16-byte row.

The pinned finalizer code writes state=1 for its zero observation; the
pinned revalidation code writes state=2 when a row is dropped. Neither
operation writes the object pointer at byte zero.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.memory import Memory,At,Count,put

def record_state(m:Memory,b:Nat,i:Nat,value:Nat)->Memory:
    return put(m,At(b,i*16+8),0,Count(nonneg(value)))
'''

if __name__=="__main__":
    sys.stdout.write(translate(Path(sys.argv[1])) if len(sys.argv)>1 else translate())
