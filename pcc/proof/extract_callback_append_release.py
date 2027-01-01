"""Source-bind the final append-dropped-holds loop and record free."""
from pathlib import Path
import sys

from pcc.proof.extract_callback_hold_ownership import SOURCE, translate as check_source


def translate(source=SOURCE):
    check_source(source)
    return '''"""Successful source projection: append dropped holds, then free records.

The count, nonwrapping record/array geometry and available survivor
slots are checked by the corresponding proof. The normal survivor
prefix is not copied again.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Int, nonneg, suc
from pcc.proof.memory import Memory, Ptr, Out, Done, Fault, Unfinished, At, Null, Link, bind, load_i64, load_ptr, store, free


def append_state(m:Memory,records:Nat,i:Nat,bag:Nat,index:Nat,state:Int)->Out[Nat]:
    if state==nonneg(2):
        return bind(load_ptr(m,At(records,i*16),0),lambda m:lambda obj:
            bind(store(m,At(bag,index*8),0,Link(obj)),lambda m:lambda _:Done(m,suc(index))))
    return Done(m,index)


def append_one(m:Memory,records:Nat,i:Nat,bag:Nat,index:Nat)->Out[Nat]:
    return bind(load_i64(m,At(records,i*16),8),lambda m:lambda state:
        append_state(m,records,i,bag,index,state))


def append_loop(fuel:Nat,m:Memory,records:Nat,count:Nat,i:Nat,bag:Nat,index:Nat)->Out[Nat]:
    match fuel:
        case 0:return Unfinished() if i<count else Done(m,index)
        case _:
            if i<count:
                return bind(append_one(m,records,i,bag,index),lambda m:lambda next:
                    append_loop(fuel-1,m,records,count,suc(i),bag,next))
            return Done(m,index)


def append_records(fuel:Nat,m:Memory,records:Ptr,count:Nat,bag:Nat,index:Nat)->Out[Nat]:
    match records:
        case Null():return Done(m,index)
        case At(b,0):
            return bind(append_loop(fuel,m,b,count,0,bag,index),lambda m:lambda next:
                bind(free(m,At(b,0)),lambda m:lambda _:Done(m,next)))
        case _:return Fault()
'''


if __name__ == "__main__":
    sys.stdout.write(translate(Path(sys.argv[1])) if len(sys.argv)>1 else translate())
