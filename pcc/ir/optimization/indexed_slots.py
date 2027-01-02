"""Promote direct-builder memory records before freezing kernel use facts.

All references are operand IDs, including the negative constant references.
Field promotion is all-or-nothing per aggregate. An unsupported use keeps
the original address and all of its accesses. No instruction is rendered.
"""
from __future__ import annotations

from pcc.backend.self_backend_analysis import is_local_value_ref
from pcc.backend.self_backend_ir import (
    PARSED_INSTRUCTION_KIND_ALLOCA,
    PARSED_INSTRUCTION_KIND_BINOP,
    PARSED_INSTRUCTION_KIND_CALL,
    PARSED_INSTRUCTION_KIND_CAST,
    PARSED_INSTRUCTION_KIND_GEP,
    PARSED_INSTRUCTION_KIND_ICMP,
    PARSED_INSTRUCTION_KIND_LOAD,
    PARSED_INSTRUCTION_KIND_LOAD_ATOMIC,
    PARSED_INSTRUCTION_KIND_SELECT,
    PARSED_INSTRUCTION_KIND_STORE,
    PARSED_INSTRUCTION_KIND_STORE_ATOMIC,
    PARSED_INSTRUCTION_KINDS,
)
from pcc.backend.self_backend_kernel import INLINE_ERROR_EDGE_WIDTH, IndexedFunctionSeed
from pcc.backend.self_backend_value_arena import CompilerInt2, CompilerInt4, CompilerIntArena
from pcc.ir.direct_indexed_kernel import DirectIndexedFunctionBuilder
from pcc.ir.optimization.mem2reg import (
    _decision,
    _dominance_frontiers,
    _dominator_children,
    _fresh_name,
    _immediate_dominators,
    _live_in_blocks,
    _reverse_postorder,
    _single_execution_prologue,
    plan_slot_values,
)


def _scalar(ty):
    return ty.is_int or ty.is_fp or ty.is_ptr


def _fields(seed: IndexedFunctionSeed, aggregates, aliases, taken):
    """Group repeated constant GEPs for a field under one scalar SSA name."""
    from pcc.backend.self_backend_literals import const_int_from_value

    names = {}
    for index in range(len(seed.gep_scalars) // 8):
        head: CompilerInt4 = seed.gep_header(index)
        root = head.third
        if root not in aggregates:
            continue
        span: CompilerInt4 = seed.gep_span(index)
        ty = aggregates[root]
        if span.first != 2 or seed.types[head.first] != ty:
            continue
        outer: CompilerInt2 = seed.gep_index(head.fourth)
        inner: CompilerInt2 = seed.gep_index(head.fourth + 1)
        if outer.second >= 0 or inner.second >= 0:
            continue
        if const_int_from_value(seed.texts[-outer.second - 1]) != 0:
            continue
        field = const_int_from_value(seed.texts[-inner.second - 1])
        if field is None or field < 0 or field >= len(ty.fields):
            continue
        key = (root, field)
        if key not in names:
            names[key] = _fresh_name(seed.value_names[root] + ".pcc.sroa." + str(field), taken)
        aliases[span.third] = (root, names[key], ty.fields[field])


def _reject(function, decisions, rejected, root, reason, block, kind, callee):
    if root in rejected:
        return
    rejected.add(root)
    if decisions is not None:
        name = function._direct_indexed_builder.seed.value_names[root]
        row = _decision(function, name, "rejected", "legality", reason)
        row["block"] = block
        row["opcode"] = PARSED_INSTRUCTION_KINDS[kind] if kind >= 0 else "phi"
        if callee:
            row["callee"] = callee
        decisions.append(row)


def _collect(function, builder: DirectIndexedFunctionBuilder, live, ends, once, unsafe, aliases, aggregates):
    """Check every use, including stores of the address and non-instruction edges."""
    seed: IndexedFunctionSeed = builder.seed
    decisions = function.module._direct_indexed_decisions
    rejected = set()
    pinned = set()
    uses = {}
    owners = {}
    definitions = {}
    for i in range(1, len(builder.error_landing_scalars), 2):
        rejected.add(builder.error_landing_scalars.get_unchecked(i))
    for i in range(2, len(builder.error_edge_scalars), INLINE_ERROR_EDGE_WIDTH):
        pinned.add(builder.error_edge_scalars.get_unchecked(i))
    for i in range(0, len(builder.phi_incoming_scalars), 2):
        operand = builder.phi_incoming_scalars.get_unchecked(i)
        if operand in aliases:
            rejected.add(aliases[operand][0])
    for bid in live:
        block = function.blocks[bid]
        name = block.name
        for pos in range(ends[bid] + 1):
            rid = block._instrs[pos]._direct_record_id
            meta: CompilerInt4 = builder.record_metadata.get4_unchecked(rid)
            kind = meta.first
            if kind == PARSED_INSTRUCTION_KIND_ALLOCA:
                if meta.third in aliases:
                    if name not in once or name in unsafe or meta.third in definitions:
                        rejected.add(meta.third)
                    definitions[meta.third] = (bid, pos)
                continue
            span: CompilerInt2 = builder.record_use_spans.get2_unchecked(rid)
            if not span.second:
                continue
            # Cold diagnostic tuples and indirect callee names have separate
            # reference encodings. Keep their defining loads in place.
            fixed = meta.second >= 0
            if kind == PARSED_INSTRUCTION_KIND_CALL:
                header: CompilerInt4 = seed.header(meta.second)
                if header.third & 1:
                    fixed = False
            for i in range(span.first, span.first + span.second):
                operand = builder.record_use_ids.get_unchecked(i)
                if not fixed:
                    pinned.add(operand)
                if operand not in aliases:
                    continue
                root, slot, ty = aliases[operand]
                if root in rejected:
                    continue
                if (kind == PARSED_INSTRUCTION_KIND_GEP and operand == root
                        and root in aggregates and meta.third in aliases
                        and aliases[meta.third][0] == root):
                    definitions[meta.third] = (bid, pos)
                    continue
                if (slot and not meta.fourth and name not in unsafe
                        and kind in (PARSED_INSTRUCTION_KIND_LOAD, PARSED_INSTRUCTION_KIND_STORE)):
                    raw: CompilerInt4 = seed.instruction_record(meta.second)
                    actual = seed.types[raw.first]
                    if actual == ty or (actual.is_ptr and ty.is_ptr):
                        load = kind == PARSED_INSTRUCTION_KIND_LOAD
                        if ((load and raw.third == operand)
                                or (not load and raw.fourth == operand and raw.second != operand)):
                            if slot not in uses:
                                uses[slot] = {"type": raw.first, "loads": [], "stores": []}
                                owners[slot] = root
                            if load:
                                uses[slot]["loads"].append((name, pos, meta.third))
                            else:
                                uses[slot]["stores"].append((name, pos, raw.second))
                            continue
                callee = ""
                if kind == PARSED_INSTRUCTION_KIND_CALL and fixed:
                    callee = seed.texts[header.second]
                reason = "address_passed_to_call" if callee else "unsupported_slot_use"
                _reject(function, decisions, rejected, root, reason, name, kind, callee)
    for slot, values in uses.items():
        root = owners[slot]
        for _, _, result in values["loads"]:
            if result in pinned:
                rejected.add(root)
        if root not in definitions:
            rejected.add(root)
    return uses, owners, definitions, rejected


def _patch_operands(builder: DirectIndexedFunctionBuilder, rid, meta, terminator, replacements):
    """Update the shared use span and the opcode's actual operand fields together."""
    seed: IndexedFunctionSeed = builder.seed
    span: CompilerInt2 = builder.record_use_spans.get2_unchecked(rid)
    count = 0
    changed = False
    for index in range(span.first, span.first + span.second):
        old = builder.record_use_ids.get_unchecked(index)
        new = replacements.get(old, old)
        if old != new:
            changed = True
        if new >= 0:
            if changed:
                builder.record_use_ids.set_unchecked(span.first + count, new)
            count += 1
    if not changed:
        return
    builder.record_use_spans.set_unchecked(rid * 2 + 1, count)
    kind = meta.first
    payload = meta.second
    if terminator:
        _patch_word(builder.terminator_scalars, payload * 8 + 2, replacements)
    elif kind == PARSED_INSTRUCTION_KIND_CALL:
        header: CompilerInt4 = seed.header(payload)
        call: CompilerInt4 = seed.span(payload)
        for arg in range(header.fourth, header.fourth + call.first):
            raw: CompilerInt4 = seed.args.get4_unchecked(arg)
            value = raw.second
            if value < 0 and is_local_value_ref(seed.texts[raw.third]):
                value = seed.value_id(seed.texts[raw.third])
            if value in replacements:
                value = replacements[value]
                seed.args.set2_unchecked(arg * 4 + 1, value if value >= 0 else -1,
                                         -value - 1 if value < 0 else -1)
    elif kind == PARSED_INSTRUCTION_KIND_GEP:
        base: CompilerInt4 = seed.gep_header(payload)
        info: CompilerInt4 = seed.gep_span(payload)
        _patch_word(seed.gep_scalars, payload * 8 + 2, replacements)
        for index in range(base.fourth, base.fourth + info.first):
            _patch_word(seed.gep_index_scalars, index * 2 + 1, replacements)
    else:
        if kind in (PARSED_INSTRUCTION_KIND_LOAD, PARSED_INSTRUCTION_KIND_LOAD_ATOMIC,
                    PARSED_INSTRUCTION_KIND_CAST):
            lanes = (2,)
        elif kind in (PARSED_INSTRUCTION_KIND_STORE, PARSED_INSTRUCTION_KIND_STORE_ATOMIC):
            lanes = (1, 3)
        elif kind in (PARSED_INSTRUCTION_KIND_BINOP, PARSED_INSTRUCTION_KIND_ICMP):
            lanes = (2, 3)
        elif kind == PARSED_INSTRUCTION_KIND_SELECT:
            lanes = (1, 2, 3)
        else:
            raise ValueError("unclassified indexed SSA operand")
        for lane in lanes:
            _patch_word(seed.instruction_record_scalars, payload * 4 + lane, replacements)


def _patch_word(arena: CompilerIntArena, offset, replacements):
    value = arena.get_unchecked(offset)
    if value in replacements:
        arena.set_unchecked(offset, replacements[value])


def _resolve_ids(mapping):
    """Resolve load chains before committing. A cycle invalidates the plan."""
    result = {}
    for source in mapping:
        if source in result:
            continue
        path = []
        value = source
        while value in mapping and value not in result:
            path.append(value)
            if len(path) > len(mapping):
                return None
            value = mapping[value]
        if value is None:
            return None
        value = result.get(value, value)
        for old in path:
            result[old] = value
    return result


def _ids_resolved(replacements: dict, final: dict) -> bool:
    """The check of mem2reg._names_resolved for operand IDs."""
    for name in replacements:
        value = replacements[name]
        if value in final:
            value = final[value]
        if final[name] != value:
            return False
    return True


def _commit(function, builder: DirectIndexedFunctionBuilder, name_to_old, ends, plan, replacements, predecessors,
            uses, aliases, owners, definitions):
    from pcc.ir.ir import InstructionRecord

    seed: IndexedFunctionSeed = builder.seed
    roots = set()
    for slot in plan["allocas"]:
        roots.add(owners[slot])
    removals = plan["removals"]
    for value, location in definitions.items():
        if aliases[value][0] in roots:
            bid, pos = location
            name = function.blocks[bid].name
            if name not in removals:
                removals[name] = set()
            removals[name].add(pos)
            seed.alloca_type_ids[value] = -1
    for offset in range(0, len(builder.phi_incoming_scalars), 2):
        _patch_word(builder.phi_incoming_scalars, offset, replacements)
    inserted = {}
    for block, slot, name in plan["phi_sequence"]:
        value = seed.append_proven_new_value(name)
        ty = uses[slot]["type"]
        seed.publish_value_type_id(value, ty)
        start = len(builder.phi_incoming_scalars) // 2
        incoming = dict(plan["incoming"][name])
        for pred in predecessors[block]:
            ref = incoming[pred]
            builder.phi_incoming_scalars.append2(replacements.get(ref, ref), builder._target_id(pred))
        pid = len(builder.phi_scalars) // 4
        builder.phi_scalars.append4(value, ty, start, len(predecessors[block]))
        rid = builder._append_metadata("phi", pid, value)
        if block not in inserted:
            inserted[block] = []
        inserted[block].append(rid)
    # Rebuild only blocks whose sequence changes. Operand replacements
    # are consumed when publishing the mandatory use facts, including in
    # otherwise untouched blocks and in blocks before a defining load.
    blocks = {}
    changed = set(removals)
    changed.update(inserted)
    for name in changed:
        bid = name_to_old[name]
        source = function.blocks[bid]
        records = []
        for rid in inserted.get(name, ()):
            record = InstructionRecord("", "phi", source)
            record._direct_record_id = rid
            records.append(record)
        removed = removals.get(name, ())
        for position in range(ends[bid] + 1):
            if position not in removed:
                records.append(source._instrs[position])
        ends[bid] = len(records) - 1
        blocks[bid] = records
    function.module._direct_indexed_promotions += len(plan["allocas"])
    return blocks, replacements


def promote_indexed_slots(function, builder: DirectIndexedFunctionBuilder, live, ends, name_to_old, edges):
    """Plan scalar promotion and bounded SROA on the live, pre-layout records."""
    seed: IndexedFunctionSeed = builder.seed
    passes = function.module._direct_indexed_passes
    decisions = function.module._direct_indexed_decisions
    aliases = {}
    aggregates = {}
    for value, type_id in enumerate(seed.alloca_type_ids):
        if type_id < 0:
            continue
        ty = seed.types[type_id]
        if "mem2reg" in passes and _scalar(ty):
            aliases[value] = (value, seed.value_names[value], ty)
        elif ("sroa" in passes and ty.is_struct and not ty.name
              and 2 <= len(ty.fields) <= 4 and all(_scalar(field) for field in ty.fields)):
            aggregates[value] = ty
            aliases[value] = (value, "", ty)
    if not aliases:
        return None
    taken = set(seed.value_names)
    if len(taken) != len(seed.value_names):
        return None
    taken.update(name_to_old)
    if aggregates:
        _fields(seed, aggregates, aliases, taken)
    successors = {}
    predecessors = {}
    for bid in live:
        name = function.blocks[bid].name
        predecessors[name] = []
        successors[name] = []
    for bid in live:
        name = function.blocks[bid].name
        targets = edges[bid]
        # A switch can have thousands of repeated targets. Keep first-edge
        # order and one predecessor per indexed source block.
        seen = set() if len(targets) > 2 else None
        for target in targets:
            if seen is not None:
                if target in seen:
                    continue
                seen.add(target)
            child = function.blocks[target].name
            if seen is None and successors[name] and successors[name][0] == child:
                continue
            successors[name].append(child)
            predecessors[child].append(name)
    # An inline exceptional exit can leave halfway through its source block.
    # It cannot supply the end-of-block SSA value to a handler or its successors.
    unsafe = set()
    pending = []
    for offset in range(3, len(builder.error_edge_scalars), INLINE_ERROR_EDGE_WIDTH):
        pending.append(builder.target_names[builder.error_edge_scalars.get_unchecked(offset)])
    while pending:
        name = pending.pop()
        if name not in unsafe:
            unsafe.add(name)
            pending.extend(successors.get(name, ()))
    entry = function.blocks[0].name
    once = _single_execution_prologue(entry, successors, predecessors)
    uses, owners, definitions, rejected = _collect(
        function, builder, live, ends, once, unsafe, aliases, aggregates,
    )
    order = _reverse_postorder(entry, successors)
    reachable = set(order)
    for slot, accesses in uses.items():
        root = owners[slot]
        if root not in rejected and entry in _live_in_blocks(accesses, predecessors, reachable):
            rejected.add(root)
    eligible = {}
    for slot, accesses in uses.items():
        if owners[slot] not in rejected:
            eligible[slot] = accesses
    if not eligible:
        return None
    idom = _immediate_dominators(order, predecessors, reachable)
    if idom is None:
        return None
    frontiers = _dominance_frontiers(order, predecessors, idom, reachable)
    if frontiers is None:
        return None
    children = _dominator_children(order, idom, entry)
    costs = {} if decisions is not None else None
    plan = plan_slot_values(eligible, successors, predecessors, frontiers, children,
                            entry, reachable, costs, taken, len(seed.value_names), unsafe)
    if plan is not None:
        mapping = _resolve_ids(plan["replacements"])
        selected = set(plan["allocas"])
        roots = set(owners[name] for name in selected)
        for slot in eligible:
            if owners[slot] in roots and slot not in selected:
                return None
        if mapping is None or not _ids_resolved(plan["replacements"], mapping):
            return None
        for block, slot, name in plan["phi_sequence"]:
            incoming = dict(plan["incoming"][name])
            for pred in predecessors[block]:
                if incoming.get(pred) is None:
                    return None
    if decisions is not None:
        for slot, cost in costs.items():
            accesses, operands, budget, over = cost
            if over:
                row = _decision(function, slot, "rejected", "cost", "phi_operand_budget_exceeded")
            elif plan is not None:
                row = _decision(function, slot, "promoted", "applied", "slot_promoted")
            else:
                row = _decision(function, slot, "rejected", "legality", "unproved_rename")
            row.update(accesses=accesses, estimated_phi_operands=operands, budget=budget)
            decisions.append(row)
    if plan is None:
        return None
    return _commit(function, builder, name_to_old, ends, plan, mapping, predecessors,
                   eligible, aliases, owners, definitions)
