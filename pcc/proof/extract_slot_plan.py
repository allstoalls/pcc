"""Compare the optimizer's check of a promotion with the text that slot_check.py says.

A dictionary with a value for some blocks is a function there, a set of blocks
is one that answers yes or no, and a loop is a function that calls itself. The
loop over what is asked for takes the last item first, which is the head of the
list there. It ends when nothing is left, and ``rounds`` may take any number of
turns, so the proof is about every run that accepts.
"""
from __future__ import annotations

import ast
from pathlib import Path

from pcc.proof.source_shape import Unsupported, body, definition, places

OPTIMIZATION = Path(__file__).resolve().parents[1] / "ir" / "optimization"
TEXT = OPTIMIZATION / "mem2reg.py"
INDEXED = OPTIMIZATION / "indexed_slots.py"

#: ``closed``, with ``none_of`` for the inner loop.
CLOSED = '''
for block, befores in predecessors.items():
    if block not in blocks:
        for before in befores:
            if before in blocks:
                return False
return True
'''

#: ``accessed`` for each block and slot: ``end[block]`` is ``Nothing`` where ``end`` has no such block.
ACCESSES = '''
ends: dict[str, dict] = {}
starts: dict[str, list] = {}
for name in names:
    ends[name] = {}
    starts[name] = []
for block, accesses in events.items():
    for index in sorted(accesses):
        kind, name, value = accesses[index]
        end = ends[name]
        if kind == "load":
            value = replacements[value]
            if block in end:
                if end[block] != value:
                    return None
                continue
            starts[name].append((block, value))
        end[block] = value
return ends, starts
'''

#: ``holds``: ``joined`` with ``asks``, then ``rounds`` with ``enter`` and ``asks``.
HOLDS = '''
entering: dict = {}
for block, value, arriving in joins:
    if block == entry or block in apart or block in entering:
        return False
    entering[block] = value
    for before in predecessors[block]:
        if before in ends:
            if ends[before] != arriving[before]:
                return False
        elif before in reachable:
            starts.append((before, arriving[before]))
while starts:
    block, value = starts.pop()
    if block in entering:
        if entering[block] != value:
            return False
        continue
    if block in apart or block == entry and value != unwritten:
        return False
    entering[block] = value
    for before in predecessors[block]:
        if before in ends:
            if ends[before] != value:
                return False
        elif before in reachable:
            starts.append((before, value))
return True
'''

#: ``resolved``, for the names of the text and for the numbers of operands.
NAMES = '''
for name in replacements:
    value = replacements[name]
    if value.startswith("%") and value[1:] in final:
        value = final[value[1:]]
    if final[name] != value:
        return False
return True
'''
IDS = '''
for name in replacements:
    value = replacements[name]
    if value in final:
        value = final[value]
    if final[name] != value:
        return False
return True
'''

#: What the check is given, and that no plan comes out without it: the last statements of ``plan_slot_values``.
GATE = '''
accesses = _slot_accesses(names, events, replacements)
if accesses is None or not _closed(reachable, predecessors) or not _closed(apart, predecessors):
    return None
ends, starts = accesses
joins: dict[str, list] = {}
for name in names:
    joins[name] = []
for block_name, name, phi_name in phi_sequence:
    value = phi_for[block_name][name] if indexed else "%" + phi_name
    joins[name].append((block_name, value, dict(incoming[phi_name])))
for name in names:
    if not _slot_holds(ends[name], starts[name], joins[name], predecessors, reachable, apart, entry,
                       None if indexed else "undef"):
        return None
return {
    "removals": removals,
    "allocas": names,
    "phi_sequence": phi_sequence,
    "incoming": incoming,
    "replacements": replacements,
}
'''
#: The accesses that it is given: each load and store of each slot that the plan promotes.
EVENTS = '''
events: dict[str, dict] = {}
removals: dict[str, set] = {}
for name in names:
    for block_name, index, result in uses[name]["loads"]:
        _record_event(events, removals, block_name, index, "load", name, result)
    for block_name, index, value in uses[name]["stores"]:
        _record_event(events, removals, block_name, index, "store", name, value)
'''
RECORD = '''
block_events = events.get(block_name)
if block_events is None:
    block_events = {}
    events[block_name] = block_events
block_events[index] = (kind, name, payload)
block_removals = removals.get(block_name)
if block_removals is None:
    block_removals = set()
    removals[block_name] = block_removals
block_removals.add(index)
'''
TEXT_GATE = '''
replacements = _resolve(plan["replacements"])
if not _names_resolved(plan["replacements"], replacements):
    return None
return {
    "removals": plan["removals"],
    "phi_lines": phi_lines,
    "replacements": replacements,
    "allocas": plan["allocas"],
}
'''
INDEXED_GATE = '''
if mapping is None or not _ids_resolved(plan["replacements"], mapping):
    return None
'''
PARAMETERS = {
    "_closed": "blocks, predecessors",
    "_slot_accesses": "names, events, replacements",
    "_slot_holds": "ends, starts, joins, predecessors, reachable, apart, entry, unwritten",
    "_names_resolved": "replacements, final",
    "_record_event": "events, removals, block_name, index, kind, name, payload",
}


def _function(tree, name, text):
    function = definition(tree, name)
    if name in PARAMETERS and ", ".join(argument.arg for argument in function.args.args) != PARAMETERS[name]:
        raise Unsupported(name + " takes " + ast.unparse(function.args))
    places(body(function), text, name)


def _has(nodes, text, what):
    """Whether the statements are there one after the other, in one list of statements and once."""
    wanted = [ast.dump(node) for node in ast.parse(text).body]
    found = 0
    for node in nodes:
        for field in ("body", "orelse"):
            rows = [ast.dump(one) for one in getattr(node, field, None) or []] if not isinstance(node, (ast.Lambda, ast.IfExp)) else []
            found += sum(rows[at:at + len(wanted)] == wanted for at in range(len(rows)))
    if found != 1:
        raise Unsupported(f"{what}: {found} times instead of once")


def validate(text=TEXT, indexed=INDEXED):
    """Refuse an optimizer that checks its plans in another way, or gives one out unchecked."""
    tree = ast.parse(Path(text).read_text("utf-8"))
    for name, known in (("_closed", CLOSED), ("_slot_accesses", ACCESSES), ("_slot_holds", HOLDS), ("_names_resolved", NAMES), ("_record_event", RECORD)):
        _function(tree, name, known)
    plan = definition(tree, "plan_slot_values")
    _has([plan], EVENTS, "the accesses of the promoted slots")
    places(plan.body[-len(ast.parse(GATE).body):], GATE, "the end of plan_slot_values")
    last = definition(tree, "_text_plan")
    places(last.body[-len(ast.parse(TEXT_GATE).body):], TEXT_GATE, "the end of _text_plan")
    other = ast.parse(Path(indexed).read_text("utf-8"))
    _function(other, "_ids_resolved", IDS)
    promote = definition(other, "promote_indexed_slots")
    _has(ast.walk(promote), INDEXED_GATE, "the check of the operand numbers")
    calls = [node for node in ast.walk(promote) if isinstance(node, ast.Call) and ast.unparse(node.func) == "plan_slot_values"]
    if len(calls) != 1 or ast.unparse(calls[0].args[-1]) != "unsafe":
        raise Unsupported("promote_indexed_slots does not say which blocks an exit in the middle of a block leads to")
