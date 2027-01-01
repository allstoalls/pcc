"""Physical ordinal width, not retained-edge count, bounds ordinary scans.

The same managed layout variants used for the physical slot geometry
determine their ordinal width. Holes may reduce the number of returned
slots but not the source positions examined. Summing completed stable
scans then gives the previous source-bound 128-position call bound.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Nothing,Just,Inl,Inr
from pcc.proof.memory import Slot
from pcc.proof.collector_refinement import look
from pcc.proof.core_slot_slices_source import trace,tuple_slot,set_slot,dict_slot,instance_slot,weak_slot,channel_core_slot,channel_endpoint_slot,list_slot
from pcc.proof.class_slot_roles_source import class_total,class_slot
from pcc.proof.described_repeated_slots_source import described_total,described_visit
from pcc.proof.gc_counted_descriptor_owned_addresses import total,counted_slot
from pcc.proof.gc_remaining_inline_geometry import total as family_total,slot as family_slot
from pcc.proof.gc_actual_core_footprints import Layout,ListLayout,TupleLayout,SetLayout,DictLayout,SharedDictLayout,slots
from pcc.proof.gc_owned_trace_footprint import normalized_list_visit
from pcc.proof.gc_dict_table_footprint import combined_dict_slot
from pcc.proof.dict_tables_source import shared_used
from pcc.proof.gc_managed_layout_footprints import Managed,Core,Instance,Weak,Channel,Endpoint,Class,Counted,Described,Remaining,Continuation,Leaf,managed_slots
from pcc.proof.gc_stable_scan_batch_cost import calls,batch_call_bound
from pcc.proof.lists import total as widths_total,length


def core_width(layout:Layout)->Nat:
    match layout:
        case ListLayout(_,n):return n
        case TupleLayout(_,n):return n
        case SetLayout(_,_,_,_,n):return n
        case DictLayout(_,_,_,_,_,n,_):return n
        case SharedDictLayout(_):return 2*shared_used()


def physical_width(layout:Managed)->Nat:
    match layout:
        case Core(core):return core_width(core)
        case Instance(_,n):return n
        case Weak(_,n):return n
        case Channel(_,n):return n
        case Endpoint(_):return 1
        case Class(_,_,_,_,_,_,_,nb,nm,nf):return class_total(nb,nm,nf)
        case Counted(_,shape,_,elements):return total(shape,elements)
        case Described(_,_,_,_,_,fixed,each,repeats,_):return described_total(fixed,each,repeats)
        case Remaining(_,family):return family_total(family)
        case Continuation(_,_,n):return n
        case Leaf(_):return 0


def slot_size(xs:List[Slot])->Nat:
    match xs:
        case Nil():return 0
        case Cons(_,rest):return 1+slot_size(rest)


def trace_width(inspect:Fn[Nat,Maybe[Slot]],start:Nat,n:Nat)->Eq[slot_size(trace(inspect,start,n))<=n,True]:
    match n:
        case 0:return Refl()
        case _:
            match inspect(start):
                case Nothing():return linear(trace_width(inspect,start+1,n-1))
                case Just(_):return linear(trace_width(inspect,start+1,n-1))


def described_width(read:Fn[Nat,Nat],owner:Nat,prefix:Nat,stride:Nat,fixed:Nat,each:Nat,repeats:Nat,
        cursor:Nat,budget:Nat)->Eq[
        slot_size(described_visit(read,owner,prefix,stride,fixed,each,repeats,cursor,budget))<=budget,True]:
    match budget:
        case 0:return Refl()
        case _:
            match look(cursor<described_total(fixed,each,repeats)):
                case Inl(yes):return rewrite(yes,linear(described_width(read,owner,prefix,stride,fixed,each,repeats,cursor+1,budget-1)))
                case Inr(no):return rewrite(no,Refl())


def core_width_bound(layout:Layout)->Eq[slot_size(slots(layout))<=core_width(layout),True]:
    match layout:
        case ListLayout(s,n):return trace_width(lambda i:normalized_list_visit(s,i),0,n)
        case TupleLayout(owner,n):return trace_width(lambda i:tuple_slot(owner,i),0,n)
        case SetLayout(_,entries,mapped,occupied,n):return trace_width(lambda i:set_slot(entries,mapped,occupied,i),0,n)
        case DictLayout(_,backing,capacity,mapped,occupied,n,_):return trace_width(lambda i:combined_dict_slot(backing,capacity,mapped,occupied,i),0,n)
        case SharedDictLayout(_):return Refl()


def actual_managed_width_bound(layout:Managed)->Eq[slot_size(managed_slots(layout))<=physical_width(layout),True]:
    match layout:
        case Core(core):return core_width_bound(core)
        case Instance(owner,n):return trace_width(lambda i:instance_slot(owner,i),0,n)
        case Weak(owner,n):return trace_width(lambda i:weak_slot(owner,i),0,n)
        case Channel(owner,n):return trace_width(lambda i:channel_core_slot(owner,i),0,n)
        case Endpoint(owner):return trace_width(lambda i:channel_endpoint_slot(owner,i),0,1)
        case Class(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf):return trace_width(
            lambda i:class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,i),0,class_total(nb,nm,nf))
        case Counted(owner,shape,real,elements):return trace_width(lambda i:counted_slot(shape,owner,real,i),0,total(shape,elements))
        case Described(owner,read,_,prefix,stride,fixed,each,repeats,_):return described_width(read,owner,prefix,stride,fixed,each,repeats,0,described_total(fixed,each,repeats))
        case Remaining(owner,family):return trace_width(lambda i:family_slot(family,owner,i),0,family_total(family))
        case Continuation(_,buffer,n):return trace_width(lambda i:list_slot(buffer,True,i),0,n)
        case Leaf(_):return Refl()


def widths(layouts:List[Managed])->list[Nat]:
    match layouts:
        case Nil():return []
        case Cons(layout,rest):return [physical_width(layout),*widths(rest)]


def managed_batch_scan_bound(layouts:List[Managed])->Eq[
        128*calls(widths(layouts))<=widths_total(widths(layouts))+128*length(widths(layouts)),True]:
    return batch_call_bound(widths(layouts))
