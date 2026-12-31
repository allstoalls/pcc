"""Connect the actual scalar source call to the verified physical write frame."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Fn,nonneg,rewrite,linear
from pcc.proof.prelude import Eq,Refl,Tt,Unit,trans,sym
from pcc.proof.memory import World,Memory,Ptr,At,Tagged,Null,Link,Count,is_null,Done,Out,put
from pcc.proof.collector_refinement import Layout,reads_count,reads_ptr,stores_count,poked_other
from pcc.proof.positive_export_admission import exports_zero
from pcc.proof.view_prepare_frame_source import PrepRow,NoBase,PlainView,StorageView,prepare_one
from pcc.proof.view_prepare_frame import PreparedRow,EmptyBase,PlainPrepared,StoragePrepared,row_executes,store_start
from pcc.proof.view_prepare_scalar_source import export_storage,pcc_memoryview_gc_prepare_clear

def direct_bytearray(w:World,m:Memory,b:Nat,payload:Fn[Memory,Ptr,Out[Ptr]],
        kind:Eq[m.heap(b)(8),Count(nonneg(18))])->Eq[
        export_storage(w,m,At(b,0),payload),Done(m,At(b,0))]:
    return rewrite(reads_count(m,At(b,0),8,nonneg(18),kind),Refl())

def plain_bytes(w:World,m:Memory,b:Nat,payload:Fn[Memory,Ptr,Out[Ptr]],
        kind:Eq[m.heap(b)(8),Count(nonneg(17))])->Eq[
        export_storage(w,m,At(b,0),payload),Done(m,Null())]:
    return rewrite(reads_count(m,At(b,0),8,nonneg(17),kind),Refl())

def null_base(w:World,m:Memory,payload:Fn[Memory,Ptr,Out[Ptr]])->Eq[
        export_storage(w,m,Null(),payload),Done(m,Null())]:
    return Refl()

def tagged_base(w:World,m:Memory,payload:Fn[Memory,Ptr,Out[Ptr]],v:Nat,
        returned:Eq[payload(m)(Tagged(v)),Done(m,Null())])->Eq[
        export_storage(w,m,Tagged(v),payload),Done(m,Null())]:
    return rewrite(returned,Refl())

def other_base(w:World,m:Memory,b:Nat,payload:Fn[Memory,Ptr,Out[Ptr]],kind:Int,storage:Ptr,
        word:Eq[m.heap(b)(8),Count(kind)],not_bytearray:Eq[kind==nonneg(18),False],
        not_bytes:Eq[kind==nonneg(17),False],not_invalid:Eq[kind==(nonneg(0)-nonneg(1)),False],
        returned:Eq[payload(m)(At(b,0)),Done(m,storage)])->Eq[
        export_storage(w,m,At(b,0),payload),Done(m,storage)]:
    return rewrite(reads_count(m,At(b,0),8,kind,word),
        rewrite(not_bytearray,rewrite(not_bytes,rewrite(not_invalid,rewrite(returned,Refl())))))

def scalar_view(row:PrepRow)->Nat:
    match row:
        case NoBase(v):return v
        case PlainView(v):return v
        case StorageView(v,_,_):return v

def storage_of(row:PrepRow)->Ptr:
    match row:
        case NoBase(_):return Null()
        case PlainView(_):return Null()
        case StorageView(_,storage,_):return At(storage,0)

def actual_base(k:Layout,m:Memory,row:PrepRow,after:Memory,witness:PreparedRow[k,m,row,after])->Ptr:
    match row,witness:
        case NoBase(_),EmptyBase(_,_):return Null()
        case PlainView(_),PlainPrepared(base,_,_,_,_,_,_):return base
        case StorageView(_,_,_),StoragePrepared(base,_,_,_,_,_,_,_,_,_):return base

def actual_scalar_runs(k:Layout,w:World,m:Memory,row:PrepRow,after:Memory,witness:PreparedRow[k,m,row,after],
        epoch:Int,held:Eq[epoch<nonneg(0),False],payload:Fn[Memory,Ptr,Out[Ptr]],
        resolved:Eq[export_storage(w,m,actual_base(k,m,row,after,witness),payload),Done(m,storage_of(row))])->Eq[
        pcc_memoryview_gc_prepare_clear(w,m,At(scalar_view(row),0),epoch,payload),Done(after,Tt())]:
    match row,witness:
        case NoBase(view),EmptyBase(base,no_exports):
            return rewrite(held,rewrite(exports_zero(w,m,view,no_exports),
                rewrite(reads_ptr(m,At(view,16),0,Null(),base),Refl())))
        case PlainView(view),PlainPrepared(base,old_start,base_word,nonnull,start_word,no_exports,_):
            return rewrite(held,rewrite(exports_zero(w,m,view,no_exports),
                rewrite(reads_ptr(m,At(view,16),0,base,base_word),
                rewrite(resolved,rewrite(nonnull,rewrite(store_start(m,view,old_start,start_word),Refl()))))))
        case StorageView(view,storage,prior),StoragePrepared(base,old_start,base_word,nonnull,start_word,no_exports,export_word,_,_,apart):
            after_export=put(m,At(storage,0),40,Count(nonneg(prior)))
            start_after=trans(poked_other(m,storage,40,Count(nonneg(prior)),view,32,apart),start_word)
            count_after:Eq[nonneg(prior+1)-nonneg(1),nonneg(prior)]=linear()
            return rewrite(held,rewrite(exports_zero(w,m,view,no_exports),
                rewrite(reads_ptr(m,At(view,16),0,base,base_word),rewrite(resolved,rewrite(nonnull,
                rewrite(reads_count(m,At(storage,0),40,nonneg(prior+1),export_word),rewrite(count_after,
                rewrite(stores_count(m,At(storage,0),40,nonneg(prior+1),nonneg(prior),export_word),
                rewrite(store_start(after_export,view,old_start,start_after),Refl())))))))))

def scalar_call_equivalent(k:Layout,w:World,m:Memory,row:PrepRow,after:Memory,witness:PreparedRow[k,m,row,after],
        epoch:Int,held:Eq[epoch<nonneg(0),False],payload:Fn[Memory,Ptr,Out[Ptr]],
        resolved:Eq[export_storage(w,m,actual_base(k,m,row,after,witness),payload),Done(m,storage_of(row))])->Eq[
        pcc_memoryview_gc_prepare_clear(w,m,At(scalar_view(row),0),epoch,payload),prepare_one(m,row)]:
    return trans(actual_scalar_runs(k,w,m,row,after,witness,epoch,held,payload,resolved),sym(row_executes(k,m,row,after,witness)))
