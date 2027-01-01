"""The caller-owned buffer branch does not take an exporter/lease owner."""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.prelude import Eq,Refl,And,Both,Nothing,Just,trans
from pcc.proof.memory import Memory,At,Link,Null,put
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.heap_safety import Heap,Sound,Good
from pcc.proof.capi_borrowed_views_source import caller_record,caller_base,Error,Expired,Promoted,status,output


def copied_record_has_no_owner(m:Memory,b:Nat)->And[
        Eq[caller_record(m,b).heap(b)(8),Link(Null())],
        Eq[caller_record(m,b).heap(b)(72),Link(Null())]]:
    first=put(m,At(b,8),0,Link(Null()))
    return Both(trans(put_away(first,b,72,Link(Null()),b,8,Refl()),put_here(m,b,8,Link(Null()))),
        put_here(first,b,72,Link(Null())))


def copied_base_has_no_exporter(m:Memory,b:Nat)->Eq[caller_base(m,b).heap(b)(16),Link(Null())]:
    return put_here(m,b,16,Link(Null()))


def weak_error_is_empty()->And[Eq[status(Error()),nonneg(0)-nonneg(1)],Eq[output(Error()),Nothing()]]:
    return Both(Refl(),Refl())


def weak_expired_is_empty()->And[Eq[status(Expired()),nonneg(0)],Eq[output(Expired()),Nothing()]]:
    return Both(Refl(),Refl())


def promoted_output_is_live(h:Heap,v:Nat,good:Sound[h],credit:Eq[1<=h.owners(v),True])->And[
        Eq[status(Promoted(v)),nonneg(1)],And[Eq[output(Promoted(v)),Just(v)],Eq[h.live(v),True]]]:
    match good:
        case Good(_,_,_,owned,_,_):return Both(Refl(),Both(Refl(),owned(v)(credit)))
