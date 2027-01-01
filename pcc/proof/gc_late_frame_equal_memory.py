"""Transport the witnessed late source run as a whole between equal images.

Avoid repeatedly normalizing the recursive weak-target scan in a
higher-order memory congruence. The already checked late frame supplies
its ending equation and every preserved node word at its own input.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi
from pcc.proof.prelude import Eq,Unit,Tt,trans,sym,cong
from pcc.proof.memory import Memory,Cell,Out,Done
from pcc.proof.collector_refinement import Layout
from pcc.proof.late_weakref import Late,LateDone,WeakCells,late_program,late_frame
from pcc.proof.late_weakref_source import late_scan


def word_back(actual:Memory,witnessed:Memory,same:Eq[actual,witnessed],b:Nat,o:Nat)->Eq[witnessed.heap(b)(o),actual.heap(b)(o)]:
    motive:Fn[Memory,Cell]=lambda m:m.heap(b)(o)
    return cong(motive,sym(same))


def late_equal_memory(k:Layout,actual:Memory,witnessed:Memory,after:Memory,same:Eq[actual,witnessed],
        rows:list[Nat],hit:Fn[Nat,Bool],weak:WeakCells[k,rows],aux:Fn[Memory,Out[Unit]],
        ends:Eq[aux(late_scan(witnessed,rows,hit)),Done(after,Tt())],
        nodes:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[k.is_node(b),True],Eq[after.heap(b)(o),late_scan(witnessed,rows,hit).heap(b)(o)]]]])->Late[k,actual,late_program(actual,rows,hit,aux)]:
    previous=late_frame(k,witnessed,rows,hit,weak,aux,after,ends,nodes)
    return LateDone(after,trans(cong(lambda m:late_program(m,rows,hit,aux),same),previous.ended),
        lambda b:lambda o:lambda live:trans(previous.nodes(b)(o)(live),word_back(actual,witnessed,same,b,o)))


def output_image(fallback:Memory,out:Out[Unit])->Memory:
    match out:
        case Done(m,_):return m
        case _:return fallback


def same_ending_image(fallback:Memory,a:Memory,b:Memory,out:Out[Unit],first:Eq[out,Done(a,Tt())],second:Eq[out,Done(b,Tt())])->Eq[a,b]:
    return cong(lambda result:output_image(fallback,result),trans(sym(first),second))
