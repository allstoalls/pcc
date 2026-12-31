"""Distinct read-only values and writable actual slots."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.cext_value_edges_source import Observation, EdgeSeen, NoneSeen, SlotSeen, direct_visit, slot_visit, visit_status
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Data, Nat, rewrite


def direct_edge(child: Nat,live: Eq[child!=0,True]) -> Eq[
        direct_visit(True,child,True),EdgeSeen(child)]:
    return rewrite(live,Refl())

def from_slot_edge(address: Nat,child: Nat,own_type: Bool,live: Eq[child!=0,True]) -> Eq[
        slot_visit(True,address,child,True,own_type),direct_visit(True,child,True)]:
    return Refl()

def direct_not_address(child: Nat) -> Eq[direct_visit(False,child,True),NoneSeen()]:
    return Refl()

def writable_actual_slot(address: Nat,child: Nat) -> Eq[
        slot_visit(False,address,child,True,False),SlotSeen(address,1)]:
    return Refl()

def own_type_left_to_deallocation(address: Nat,child: Nat) -> Eq[
        slot_visit(False,address,child,True,True),SlotSeen(address,2)]:
    return Refl()

def invalid_callback_no_edge(child: Nat) -> Eq[direct_visit(True,child,False),NoneSeen()]:
    return Refl()


def status_direct_edge_seen() -> Eq[visit_status(True,True),2]:
    return Refl()

def status_no_direct_seen() -> Eq[visit_status(True,False),1]:
    return Refl()


# Whole synchronous report, not a fabricated writable heap layout. This
# theorem assumes the extension reports each actual counted owner once.
# Whether those reports exhaust its real ownership is an extension contract.
class Report(Data):
    pass


@dataclass(frozen=True)
class AddressReport(Report):
    address: Nat
    child: Nat


@dataclass(frozen=True)
class ValueReport(Report):
    child: Nat


def reported_child(report: Report) -> Nat:
    match report:
        case AddressReport(_,child):
            return child
        case ValueReport(child):
            return child


def actual_readonly_dispatch(report: Report) -> Observation:
    # Use the source-bound adapter definitions for the two physical ABI forms.
    match report:
        case AddressReport(address,child):
            return slot_visit(True,address,child,True,False)
        case ValueReport(child):
            return direct_visit(True,child,True)


def prepend_edge(seen: Observation,rest: list[Nat]) -> list[Nat]:
    match seen:
        case EdgeSeen(child):
            return [child,*rest]
        case _:
            return rest


def emitted_values(reports: list[Report]) -> list[Nat]:
    match reports:
        case []:
            return []
        case [report,*rest]:
            return prepend_edge(actual_readonly_dispatch(report),emitted_values(rest))


def counted_values(reports: list[Report]) -> list[Nat]:
    match reports:
        case []:
            return []
        case [report,*rest]:
            child=reported_child(report)
            return counted_values(rest) if child==0 else [child,*counted_values(rest)]


def one_report_target_preserved(report: Report,rest: list[Nat]) -> Eq[
        prepend_edge(actual_readonly_dispatch(report),rest),
        rest if reported_child(report)==0 else [reported_child(report),*rest]]:
    match report:
        case AddressReport(_,child):
            match child:
                case 0:
                    return Refl()
                case _:
                    return Refl()
        case ValueReport(child):
            match child:
                case 0:
                    return Refl()
                case _:
                    return Refl()


def full_report_values_preserved(reports: list[Report]) -> Eq[emitted_values(reports),counted_values(reports)]:
    match reports:
        case []:
            return Refl()
        case [report,*rest]:
            return rewrite(full_report_values_preserved(rest),one_report_target_preserved(report,counted_values(rest)))
