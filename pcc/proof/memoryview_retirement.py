"""Local resource accounting through stopped preparation and ordinary slot clear."""
from __future__ import annotations
from pcc.proof.memoryview_retirement_source import base_after_prepare, export_after_prepare, base_after_clear, dealloc_after_clear, retire, next_kept
from pcc.proof.collector_finalization_schedule import every_source_schedule
from pcc.proof.collector_finalization_events import accepted, Begin
from pcc.proof.collector_finalization_schedule_source import schedule
from pcc.proof.runtime import Bool, Nat, Int, linear
from pcc.proof.prelude import Eq, Refl, And, Both


def selected_export_once(base:Nat,other:Nat)->And[
        Eq[base_after_prepare(base),base],
        And[Eq[base_after_clear(base),0],Eq[dealloc_after_clear(export_after_prepare(other+1,True)),other]]]:
    return Both(Refl(),Both(Refl(),linear()))


def no_storage_export(other:Nat)->Eq[
        dealloc_after_clear(export_after_prepare(other,False)),other]:
    return Refl()


def all_selected_exports(views:Nat,other:Nat)->Eq[retire(views,other+views),other]:
    match views:
        case 0:
            return Refl()
        case _:
            return all_selected_exports(views-1,other)


def compact_prefix_safe(kept:Nat,index:Nat,marked:Bool,
        prefix:Eq[kept<=index,True])->Eq[next_kept(kept,marked)<=index+1,True]:
    match marked:
        case True:
            return linear(prefix)
        case False:
            return linear(prefix)


def prepared_in_stopped_schedule(weak:Nat,user:Bool,depth:Int)->Eq[
        accepted(schedule(weak,user,depth),Begin()),True]:
    return every_source_schedule(weak,user,depth)


from pcc.proof.lock_handoff import Inside, cas_take, owner_blocks_cas


def scan_excludes_field_release(reader:Nat,writer:Nat)->Eq[
        cas_take(Inside(reader),writer),Inside(reader)]:
    # Same descriptor identity selects the same stripe in container mode;
    # the actual field store and scanner hold it through the slot access.
    return owner_blocks_cas(reader,writer)


from pcc.proof.memoryview_retirement_source import compact_append
from pcc.proof.lists import append, kept, kept_append, length, length_kept
from pcc.proof.runtime import Fn
from pcc.proof.prelude import sym


def compact_preserves_order(prefix:list[Nat],node:Nat,alive:Fn[Nat,Bool])->Eq[
        compact_append(kept(prefix,alive),node,alive),kept(append(prefix,[node]),alive)]:
    return sym(kept_append(prefix,[node],alive))


def compact_does_not_overrun(prefix:list[Nat],alive:Fn[Nat,Bool])->Eq[
        length(kept(prefix,alive))<=length(prefix),True]:
    return length_kept(prefix,alive)


from pcc.proof.memoryview_retirement_source import lease_count, release_live, release_wins, return_count


def committed_export_excludes_release(exports:Nat)->And[
        Eq[release_live(True,lease_count(True,exports)),True],
        Eq[release_wins(True,lease_count(True,exports)),False]]:
    return Both(linear(),linear())


def closed_admission_refuses_delayed_get()->And[
        Eq[release_live(True,0),False],
        Eq[lease_count(release_live(True,0),0),0]]:
    return Both(Refl(),Refl())


def rejected_get_preserves_count(exports:Nat)->Eq[lease_count(False,exports),exports]:
    return Refl()


def only_one_release_winner()->And[
        Eq[release_wins(True,0),True],
        Eq[release_wins(release_live(True,0),0),False]]:
    return Both(Refl(),Refl())


def return_balances_registration(exports:Nat)->Eq[return_count(lease_count(True,exports)),exports]:
    return linear()


def remaining_export_refuses_release(exports:Nat)->Eq[
        release_live(True,return_count(exports+2)),True]:
    return linear()
