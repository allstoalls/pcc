"""Exact module-event CFG rewrites over producer-owned operand provenance.

Event indices, including blanks and directives, intentionally define the old
6000/200000 eligibility guards. This is not a machine-code range optimizer.
"""
from __future__ import annotations

import sys

from pcc.unsafe import int_to_ptr, load_i64

from .self_backend_aarch64_fragments import EMISSION_RECORD_LABEL
from .self_backend_aarch64_typed_pass_context import _HOST_READSPAN_SCALAR
from .self_backend_aarch64_semantics import (
    TOKEN_IMMEDIATE, TOKEN_REGISTER, TOKEN_SYMBOL, OPCODE_NAMES,
    REGISTER_WSP, REGISTER_XZR, REGISTER_WZR,
)


def _prepass_opcode_id(ctx, record_id):
    """Opcode ID (0 for events) of a record below ctx.decoded_limit, or -1.

    Reads the host list or the compiled compiler's native header storage;
    -1 means neither proof is available and callers use their caches.
    """
    if _HOST_READSPAN_SCALAR:
        headers = getattr(ctx, "host_headers", None)
        if headers is not None:
            return headers[record_id * 4]
    if getattr(ctx, "native_headers", False):
        return load_i64(int_to_ptr(ctx.semantics.headers._address), record_id * 32)
    return -1


# The context supplies validated record IDs and transactional typed emission.
# No instruction is rendered or parsed by these passes.
def _branch(ctx, record_id):
    # Cached for records older than the pass (TypedPassContext.decoded_limit).
    if 0 <= record_id < ctx.decoded_limit:
        # Most records cannot be branches; do not retain negative entries.
        code = _prepass_opcode_id(ctx, record_id)
        if code >= 0 and (code >= len(_CFG_BRANCH_OPCODE_TABLE) or not _CFG_BRANCH_OPCODE_TABLE[code]):
            return None
        cache = ctx.branches
        if record_id in cache:
            return cache[record_id]
        decoded = _decode_branch(ctx, record_id)
        cache[record_id] = decoded
        return decoded
    return _decode_branch(ctx, record_id)


def _decode_branch(ctx, record_id):
    opcode = ctx.opcode(record_id)
    # opcode() has validated this record; only branch operands are read.
    if opcode != "b" and not opcode.startswith("b.") and opcode not in ("cbz", "cbnz", "tbz", "tbnz"):
        return None
    tokens = ctx.operands(record_id)
    if opcode == "b" or opcode.startswith("b."):
        if len(tokens) == 1 and tokens[0][0] == TOKEN_SYMBOL and tokens[0][2:] == (0, 0):
            return opcode, tokens[0][1]
    if opcode in ("cbz", "cbnz") and len(tokens) == 2:
        reg, target = tokens
        if (reg[0] == TOKEN_REGISTER and
                (0 <= reg[1] <= 30 or 32 <= reg[1] <= 62 or reg[1] in (REGISTER_WSP, REGISTER_XZR, REGISTER_WZR)) and
                target[0] == TOKEN_SYMBOL and target[2:] == (0, 0)):
            return opcode, target[1]
    if opcode in ("tbz", "tbnz") and len(tokens) == 3:
        reg, bit, target = tokens
        if (reg[0] == TOKEN_REGISTER and (0 <= reg[1] <= 30 or 32 <= reg[1] <= 62)
                and bit[0] == TOKEN_IMMEDIATE
                and target[0] == TOKEN_SYMBOL and target[2:] == (0, 0)):
            return opcode, target[1]
    return None


def _local(ctx, record_id):
    if 0 <= record_id < ctx.decoded_limit:
        # Instructions have nonzero opcode IDs; only events can be labels.
        if _prepass_opcode_id(ctx, record_id) > 0:
            return None
        cache = ctx.local_labels
        if record_id in cache:
            return cache[record_id]
        # The shared context has already validated this immutable record;
        # only the family lane is needed to rule out a label.
        family = ctx.fragments.records.get_unchecked(record_id * 4 + 1)
        decoded = _decode_local(ctx, record_id) if family == EMISSION_RECORD_LABEL else None
        cache[record_id] = decoded
        return decoded
    return _decode_local(ctx, record_id)


def _decode_local(ctx, record_id):
    label = ctx.label(record_id)
    return label if label is not None and ctx.symbol(label).startswith("L_") else None


def _function(ctx, record_id):
    label = ctx.label(record_id)
    if label is None:
        return False
    return not ctx.symbol(label).startswith((" ", ".", "L_"))


def _boundary(ctx, record_id):
    if 0 <= record_id < ctx.decoded_limit:
        if _prepass_opcode_id(ctx, record_id) > 0:
            return False
        cache = ctx.boundaries
        if record_id in cache:
            return cache[record_id]
        decoded = _decode_boundary(ctx, record_id)
        cache[record_id] = decoded
        return decoded
    return _decode_boundary(ctx, record_id)


def _decode_boundary(ctx, record_id):
    return _local(ctx, record_id) is not None or _function(ctx, record_id) or ctx.is_directive(record_id)


def _retarget(ctx, record_id, target, opcode=None):
    tokens = ctx.operands(record_id)
    tokens[-1] = (TOKEN_SYMBOL, target, 0, 0)
    return ctx.emit(ctx.opcode(record_id) if opcode is None else opcode, tokens)


# Every candidate is selected from producer provenance, not decoded
# machine words. Unknown/future direct branches remain in the set via the
# same spelling predicate as _decode_branch.
_CFG_BRANCH_OPCODE_IDS = frozenset(
    index for index, name in enumerate(OPCODE_NAMES)
    if name == "b" or name.startswith("b.") or name in ("cbz", "cbnz", "tbz", "tbnz")
)
# Indexed by opcode ID: one list read per record in the native scan instead
# of a set probe.
_CFG_BRANCH_OPCODE_TABLE = [1 if index in _CFG_BRANCH_OPCODE_IDS else 0
                            for index in range(len(OPCODE_NAMES))]


def _host_cfg_candidates(ctx, records):
    """Ordered event/branch positions for the immutable compact owner.

    The host keeps header lanes in a list; the compiled compiler keeps them
    in native storage. Both read only each live record's opcode word.
    """
    if sys.implementation.name == "cpython":
        from .self_backend_aarch64_host_flat_sequence import flat_cfg_candidates
        flat = flat_cfg_candidates(ctx, records, _CFG_BRANCH_OPCODE_IDS)
        if flat is not None:
            return flat
    headers = ctx.semantics.headers
    if ctx.decoded_limit == 0:
        return None
    from .self_backend_aarch64_fragments import AArch64EmissionFragments
    from .self_backend_aarch64_semantics import AArch64InstructionSemantics
    if (type(ctx.fragments) is not AArch64EmissionFragments
            or type(ctx.semantics) is not AArch64InstructionSemantics):
        return None
    if headers._address != 0:
        return _native_cfg_candidates(headers, records)
    if type(headers._values) is not list:
        return None
    # Non-instruction event headers have opcode zero. This is a superset
    # of local labels; leave the existing label-family/name tests intact.
    events = []
    branches = []
    raw = headers._values
    for index, record_id in enumerate(records):
        opcode = raw[record_id * 4]
        if opcode == 0:
            events.append(index)
        elif opcode in _CFG_BRANCH_OPCODE_IDS:
            branches.append(index)
    return events, branches


def _native_cfg_candidates(headers, records):
    """Event/branch positions from native header storage, or None.

    An ID outside the arena, a closed arena or an unknown opcode denies the
    sparse route; the dense route then validates and raises its own error.
    The raw address does not outlive this scan, which appends nothing.
    """
    if headers._closed:
        return None
    count: int = headers._length // 4
    table = _CFG_BRANCH_OPCODE_TABLE
    limit: int = len(table)
    base = int_to_ptr(headers._address)
    events = []
    branches = []
    total: int = len(records)
    index: int = 0
    while index < total:
        record_id: int = records[index]
        if record_id < 0 or record_id >= count:
            return None
        opcode: int = load_i64(base, record_id * 32)
        if opcode == 0:
            events.append(index)
        elif opcode < 0 or opcode >= limit:
            return None
        elif table[opcode]:
            branches.append(index)
        index += 1
    return events, branches


def _host_static_metadata(metadata_labels) -> bool:
    # Public proof iterables can execute caller code during iteration or
    # hashing. Only the producer's integer metadata inventory (or the
    # empty default tuple) can skip those dense record visits.
    if type(metadata_labels) is not set and type(metadata_labels) is not tuple:
        return False
    for label in metadata_labels:
        if type(label) is not int:
            return False
    return True


def resolve_trampolines(targets):
    """Resolve each forwarding edge once, preserving the first repeated label.

    A cycle has no common exit. Each member resolves to itself, while a
    prefix feeding the cycle resolves to the member it actually enters.
    Distance and fallthrough proofs remain specific to each branch site.
    """
    resolved = {}
    path = []
    for source, target in targets.items():
        if source in resolved:
            continue
        if target not in targets:
            resolved[source] = target
            continue
        current = source
        while current in targets and current not in resolved:
            resolved[current] = None
            path.append(current)
            current = targets[current]
        if current in resolved:
            destination = resolved[current]
            if destination is None:
                while path:
                    member = path.pop()
                    resolved[member] = member
                    if member == current:
                        break
            else:
                current = destination
        while path:
            resolved[path.pop()] = current
    return resolved


def thread_trampoline_branches_records(ctx, records, metadata_labels=()):
    trampolines = {}
    label_index = {}
    for index, record_id in enumerate(records):
        label = _local(ctx, record_id)
        if label is None:
            continue
        label_index[label] = index
        if ctx.symbol(label).startswith("L_pcc_smap"):
            continue
        body = []
        following = index + 1
        while following < len(records) and not _boundary(ctx, records[following]):
            if not ctx.is_empty(records[following]):
                body.append(records[following])
                # Only a single nonempty instruction can be a trampoline.
                if len(body) > 1:
                    break
            following += 1
        if len(body) == 1:
            branch = _branch(ctx, body[0])
            if branch is not None and branch[0] == "b" and branch[1] != label:
                trampolines[label] = branch[1]
    if not trampolines:
        return records
    destinations = resolve_trampolines(trampolines)
    rewritten = []
    for index, record_id in enumerate(records):
        branch = _branch(ctx, record_id)
        if branch is None:
            rewritten.append(record_id)
            continue
        opcode, target = branch
        resolved = destinations.get(target, target)
        limit = 6000 if opcode in ("cbz", "cbnz", "tbz", "tbnz") else (200000 if opcode.startswith("b.") else 0)
        if (resolved == target or (limit and
                (resolved not in label_index or abs(label_index[resolved] - index) > limit))):
            rewritten.append(record_id)
        else:
            rewritten.append(_retarget(ctx, record_id, resolved))
    referenced = set(metadata_labels)
    for record_id in rewritten:
        branch = _branch(ctx, record_id)
        if branch is not None:
            referenced.add(branch[1])
    out = []
    index = 0
    while index < len(rewritten):
        label = _local(ctx, rewritten[index])
        if label is not None and label in trampolines and label not in referenced:
            # Match the text owner's short circuit: only a removable trampoline
            # needs fallthrough proof, not every retained empty event.
            previous = len(out) - 1
            while previous >= 0 and ctx.is_empty(out[previous]):
                previous -= 1
            falls_through = previous < 0 or not (
                ctx.opcode(out[previous]) in ("b", "br") or ctx.opcode(out[previous]).startswith("ret")
            )
            if not falls_through:
                index += 1
                while index < len(rewritten) and not _boundary(ctx, rewritten[index]):
                    index += 1
                continue
        out.append(rewritten[index])
        index += 1
    return out


def _thread_trampoline_branches_host(ctx, records, metadata_labels, candidates):
    trampolines = {}
    label_index = {}
    repeated_label = False
    event_positions, branch_positions = candidates
    for index in event_positions:
        record_id = records[index]
        label = _local(ctx, record_id)
        if label is None:
            continue
        if label in label_index:
            repeated_label = True
        label_index[label] = index
        if ctx.symbol(label).startswith("L_pcc_smap"):
            continue
        # The only eligible body is one unconditional branch. A label,
        # directive or barrier is never a branch, even at the first event.
        following = index + 1
        while following < len(records) and ctx.is_empty(records[following]):
            following += 1
        if following == len(records):
            continue
        branch = _branch(ctx, records[following])
        if branch is None or branch[0] != "b" or branch[1] == label:
            continue
        following += 1
        while following < len(records) and ctx.is_empty(records[following]):
            following += 1
        if following == len(records) or _boundary(ctx, records[following]):
            trampolines[label] = branch[1]
    if not trampolines:
        return records
    # The dense contract retains every occurrence of a repeated label
    # while using its last position for distance proofs.
    if repeated_label:
        return thread_trampoline_branches_records(ctx, records, metadata_labels)
    destinations = resolve_trampolines(trampolines)
    rewritten = list(records)
    referenced = set(metadata_labels)
    for index in branch_positions:
        record_id = records[index]
        branch = _branch(ctx, record_id)
        if branch is None:
            continue
        opcode, target = branch
        resolved = destinations.get(target)
        if resolved is None:
            referenced.add(target)
            continue
        limit = 6000 if opcode in ("cbz", "cbnz", "tbz", "tbnz") else (200000 if opcode.startswith("b.") else 0)
        if not (resolved == target or (limit and
                (resolved not in label_index or abs(label_index[resolved] - index) > limit))):
            rewritten[index] = _retarget(ctx, record_id, resolved)
            target = resolved
        referenced.add(target)
    out = []
    cursor = 0
    # Insertion order is the original event order. A retained label can
    # never be inside a removed body because labels are boundaries.
    for label in trampolines:
        index = label_index[label]
        if index >= cursor and label not in referenced:
            # Copy the preceding run at the next removable candidate, not
            # every retained event individually. Skipped bodies retain the
            # original boundary and fallthrough proofs.
            out.extend(rewritten[cursor:index])
            cursor = index
            previous = len(out) - 1
            while previous >= 0 and ctx.is_empty(out[previous]):
                previous -= 1
            falls_through = previous < 0 or not (
                ctx.opcode(out[previous]) in ("b", "br") or ctx.opcode(out[previous]).startswith("ret")
            )
            if not falls_through:
                cursor = index + 1
                while cursor < len(rewritten) and not _boundary(ctx, rewritten[cursor]):
                    cursor += 1
    out.extend(rewritten[cursor:])
    return out


_INVERSE = {
    "eq": "ne", "ne": "eq", "lt": "ge", "le": "gt", "gt": "le", "ge": "lt",
    "lo": "hs", "ls": "hi", "hi": "ls", "hs": "lo", "mi": "pl", "pl": "mi",
    "vs": "vc", "vc": "vs",
}


def fold_cond_branch_to_fallthrough_records(
    ctx, records, eligible_edges, *, source_edge_index=None,
):
    label_index = {}
    for index, record_id in enumerate(records):
        label = _local(ctx, record_id)
        if label is not None:
            label_index[label] = index
    out = []
    index = 0
    error = None
    success = None
    while index < len(records):
        record_id = records[index]
        label = _local(ctx, record_id)
        if label is not None:
            if not ctx.symbol(label).startswith("L_pcc_smap"):
                if source_edge_index is not None:
                    error, success = source_edge_index.get(label, (None, None))
                else:
                    error = None
                    success = None
                    # Caller-owned iterables can have observable callbacks;
                    # retain their original search order. Only the producer-
                    # owned integer proof table uses the indexed path.
                    for source, error_target, success_target in eligible_edges:
                        if label == source:
                            error, success = error_target, success_target
                            break
        elif _function(ctx, record_id):
            error = None
            success = None
        if success is not None and index + 1 < len(records):
            branch = _branch(ctx, record_id)
            alternative = _branch(ctx, records[index + 1])
            if branch is not None and alternative is not None and alternative[0] == "b":
                opcode, target = branch
                inverse = ""
                if opcode in ("cbz", "cbnz"):
                    inverse = "cbnz" if opcode == "cbz" else "cbz"
                elif opcode in ("tbz", "tbnz"):
                    inverse = "tbnz" if opcode == "tbz" else "tbz"
                elif opcode.startswith("b.") and opcode[2:] in _INVERSE:
                    inverse = "b." + _INVERSE[opcode[2:]]
                following = index + 2
                while following < len(records) and ctx.is_empty(records[following]):
                    following += 1
                other = alternative[1]
                if (inverse and ctx.symbol(target).startswith("L_") and ctx.symbol(other).startswith("L_")
                        and target == success and other == error and other in label_index
                        and abs(label_index[other] - index) <= 200000 and following < len(records)
                        and _local(ctx, records[following]) == target):
                    out.append(_retarget(ctx, record_id, other, inverse))
                    index += 2
                    continue
        out.append(record_id)
        index += 1
    return out


def _fold_cond_branch_to_fallthrough_host(ctx, records, source_edge_index, candidates):
    # Only label/directive and direct-branch events can affect the source
    # proof or rewrite. Keep physical event indices for distance checks.
    events, branches = candidates
    label_index = {}
    for index in events:
        label = _local(ctx, records[index])
        if label is not None:
            label_index[label] = index
    out = []
    cursor = 0
    error = None
    success = None
    for index in sorted(events + branches):
        if index < cursor:
            continue
        record_id = records[index]
        label = _local(ctx, record_id)
        if label is not None:
            if not ctx.symbol(label).startswith("L_pcc_smap"):
                error, success = source_edge_index.get(label, (None, None))
        elif _function(ctx, record_id):
            error = None
            success = None
        if success is not None and index + 1 < len(records):
            branch = _branch(ctx, record_id)
            alternative = _branch(ctx, records[index + 1])
            if branch is not None and alternative is not None and alternative[0] == "b":
                opcode, target = branch
                inverse = ""
                if opcode in ("cbz", "cbnz"):
                    inverse = "cbnz" if opcode == "cbz" else "cbz"
                elif opcode in ("tbz", "tbnz"):
                    inverse = "tbnz" if opcode == "tbz" else "tbz"
                elif opcode.startswith("b.") and opcode[2:] in _INVERSE:
                    inverse = "b." + _INVERSE[opcode[2:]]
                following = index + 2
                while following < len(records) and ctx.is_empty(records[following]):
                    following += 1
                other = alternative[1]
                if (inverse and ctx.symbol(target).startswith("L_") and ctx.symbol(other).startswith("L_")
                        and target == success and other == error and other in label_index
                        and abs(label_index[other] - index) <= 200000 and following < len(records)
                        and _local(ctx, records[following]) == target):
                    out.extend(records[cursor:index])
                    out.append(_retarget(ctx, record_id, other, inverse))
                    cursor = index + 2
    out.extend(records[cursor:])
    return out


def drop_fallthrough_uncond_branches_records(ctx, records):
    # Empty events and plain local labels emit no code; stack-map labels,
    # function labels, directives and instructions end the search.
    out = []
    for index, record_id in enumerate(records):
        branch = _branch(ctx, record_id)
        if branch is not None and branch[0] == "b" and ctx.symbol(branch[1]).startswith("L_"):
            following = index + 1
            found = False
            scanning = True
            while scanning and following < len(records):
                if ctx.is_empty(records[following]):
                    following += 1
                    continue
                label = _local(ctx, records[following])
                if label == branch[1]:
                    found = True
                    scanning = False
                elif label is None or ctx.symbol(label).startswith("L_pcc_smap"):
                    scanning = False
                else:
                    following += 1
            if found:
                continue
        out.append(record_id)
    return out


def _is_call(opcode):
    return opcode == "bl" or opcode == "blr" or opcode.startswith("blra")


def drop_loop_separator_nops_records(ctx, records):
    """Typed ``_drop_loop_separator_nops``: the loop record's ``nop`` goes
    when an ordinary non-call instruction precedes it."""
    out = []
    previous_is_instruction = False
    for index, record_id in enumerate(records):
        if ctx.is_empty(record_id):
            out.append(record_id)
            continue
        label = ctx.label(record_id)
        opcode = "" if label is not None or ctx.is_directive(record_id) else ctx.opcode(record_id)
        if opcode == "nop" and previous_is_instruction:
            following = index + 1
            while following < len(records) and ctx.is_empty(records[following]):
                following += 1
            if following < len(records):
                next_label = ctx.label(records[following])
                if next_label is not None:
                    name = ctx.symbol(next_label)
                    if name.startswith("L_pcc_smap_") and not name.startswith("L_pcc_smap_end_"):
                        continue
        out.append(record_id)
        previous_is_instruction = opcode != "" and not _is_call(opcode)
    return out


def drop_unreferenced_empty_local_labels_records(ctx, records, metadata_labels=()):
    referenced = set(metadata_labels)
    for record_id in records:
        branch = _branch(ctx, record_id)
        if branch is not None:
            referenced.add(branch[1])
    out = []
    for index, record_id in enumerate(records):
        label = _local(ctx, record_id)
        if label is not None and label not in referenced and not ctx.symbol(label).startswith("L_pcc_smap"):
            following = index + 1
            while following < len(records) and ctx.is_empty(records[following]):
                following += 1
            if following < len(records) and (_local(ctx, records[following]) is not None or _function(ctx, records[following])):
                continue
        out.append(record_id)
    return out


def _drop_unreferenced_empty_local_labels_host(ctx, records, metadata_labels, candidates):
    events, branches = candidates
    referenced = set(metadata_labels)
    for index in branches:
        branch = _branch(ctx, records[index])
        if branch is not None:
            referenced.add(branch[1])
    out = []
    cursor = 0
    for index in events:
        label = _local(ctx, records[index])
        if label is not None and label not in referenced and not ctx.symbol(label).startswith("L_pcc_smap"):
            following = index + 1
            while following < len(records) and ctx.is_empty(records[following]):
                following += 1
            if following < len(records) and (_local(ctx, records[following]) is not None or _function(ctx, records[following])):
                out.extend(records[cursor:index])
                cursor = index + 1
    out.extend(records[cursor:])
    return out


def thread_trampoline_branches(fragments, semantics, span, metadata_labels=()):
    from .self_backend_aarch64_typed_pass_context import TypedPassContext
    ctx = TypedPassContext(fragments, semantics)
    # Public proof and owner callbacks can mutate the original span's nodes
    # without changing its root identity. Rebuild from the captured output IDs.
    records = ctx.read_span(span)
    candidates = _host_cfg_candidates(ctx, records)
    if candidates is None or not _host_static_metadata(metadata_labels):
        return ctx.write_span(thread_trampoline_branches_records(ctx, records, metadata_labels))
    return ctx.write_span(_thread_trampoline_branches_host(ctx, records, metadata_labels, candidates))


def fold_cond_branch_to_fallthrough(
    fragments, semantics, span, eligible_edges, *, source_edge_index=None,
):
    from .self_backend_aarch64_typed_pass_context import TypedPassContext
    ctx = TypedPassContext(fragments, semantics)
    # Public proof and owner callbacks can mutate the original span's nodes
    # without changing its root identity. Rebuild from the captured output IDs.
    records = ctx.read_span(span)
    # The indexed proof is producer-owned. A public iterable may run
    # callbacks and must retain the original dense search order.
    if type(source_edge_index) is dict:
        candidates = _host_cfg_candidates(ctx, records)
        if candidates is not None:
            return ctx.write_span(_fold_cond_branch_to_fallthrough_host(
                ctx, records, source_edge_index, candidates,
            ))
    return ctx.write_span(fold_cond_branch_to_fallthrough_records(
        ctx, records, eligible_edges, source_edge_index=source_edge_index,
    ))


def drop_fallthrough_uncond_branches(fragments, semantics, span):
    from .self_backend_aarch64_typed_pass_context import TypedPassContext
    ctx = TypedPassContext(fragments, semantics)
    ctx.validate_span(span)
    return fragments.drop_fallthrough_branches(span)


_NOP_WORD = 0xD503201F


def drop_loop_separator_nops(fragments, semantics, span):
    """``drop_loop_separator_nops_records`` over the raw module records.

    Every record is one event; only a NOP word asks for the previous
    instruction's opcode, so the scan costs one record read per event
    instead of a validated opcode and label lookup for each.
    """
    from .self_backend_aarch64_typed_pass_context import TypedPassContext
    from .self_backend_aarch64_fragments import EMISSION_RECORD_EMPTY, EMISSION_RECORD_LABEL
    ctx = TypedPassContext(fragments, semantics)
    records = ctx.read_span(span)
    if sys.implementation.name == "cpython":
        from .self_backend_aarch64_host_flat_sequence import try_flat_nops
        flat = try_flat_nops(ctx, records)
        if flat is not None:
            return ctx.write_span(flat)
    raw = fragments.records
    if raw._address != 0 and not raw._closed:
        # read_span validated every ID; this pass appends no records.
        return ctx.write_span(_drop_loop_separator_nops_native(ctx, records, int_to_ptr(raw._address)))
    names = fragments.symbol_names
    out = []
    previous = -1
    count = len(records)
    index = 0
    while index < count:
        record_id = records[index]
        code = raw.get4_unchecked(record_id)
        if code.second == EMISSION_RECORD_EMPTY:
            out.append(record_id)
            index += 1
            continue
        if code.second >= 0 and code.first == _NOP_WORD and previous >= 0:
            prior = raw.get4_unchecked(previous)
            if prior.second >= 0 and not _is_call(ctx.opcode(previous)):
                following = index + 1
                scanning = following < count
                while scanning:
                    # A lane is read from a named record, never from the call.
                    following_code = raw.get4_unchecked(records[following])
                    if following_code.second == EMISSION_RECORD_EMPTY:
                        following += 1
                        scanning = following < count
                    else:
                        scanning = False
                if following < count:
                    after = raw.get4_unchecked(records[following])
                    if after.second == EMISSION_RECORD_LABEL:
                        name = names[after.first]
                        if name.startswith("L_pcc_smap_") and not name.startswith("L_pcc_smap_end_"):
                            # The previous instruction stays the previous one.
                            index += 1
                            continue
        out.append(record_id)
        previous = record_id
        index += 1
    return ctx.write_span(out)


def _drop_loop_separator_nops_native(ctx, records, base):
    """The loop above over native record storage: scalar lane reads.

    Lane 0 is the instruction word or label symbol and lane 1 the family,
    as in CompilerIntArena.get4_unchecked; no record value is constructed.
    """
    from .self_backend_aarch64_fragments import EMISSION_RECORD_EMPTY
    names = ctx.fragments.symbol_names
    out = []
    previous: int = -1
    count: int = len(records)
    index: int = 0
    while index < count:
        record_id: int = records[index]
        offset: int = record_id * 32
        family: int = load_i64(base, offset + 8)
        if family == EMISSION_RECORD_EMPTY:
            out.append(record_id)
            index += 1
            continue
        if family >= 0 and load_i64(base, offset) == _NOP_WORD and previous >= 0:
            if load_i64(base, previous * 32 + 8) >= 0 and not _is_call(ctx.opcode(previous)):
                following: int = index + 1
                scanning = following < count
                while scanning:
                    if load_i64(base, records[following] * 32 + 8) == EMISSION_RECORD_EMPTY:
                        following += 1
                        scanning = following < count
                    else:
                        scanning = False
                if following < count:
                    after: int = records[following] * 32
                    if load_i64(base, after + 8) == EMISSION_RECORD_LABEL:
                        name = names[load_i64(base, after)]
                        if name.startswith("L_pcc_smap_") and not name.startswith("L_pcc_smap_end_"):
                            # The previous instruction stays the previous one.
                            index += 1
                            continue
        out.append(record_id)
        previous = record_id
        index += 1
    return out


def drop_unreferenced_empty_local_labels(fragments, semantics, span, metadata_labels=()):
    from .self_backend_aarch64_typed_pass_context import TypedPassContext
    ctx = TypedPassContext(fragments, semantics)
    # Public proof and owner callbacks can mutate the original span's nodes
    # without changing its root identity. Rebuild from the captured output IDs.
    records = ctx.read_span(span)
    candidates = _host_cfg_candidates(ctx, records)
    if candidates is None or not _host_static_metadata(metadata_labels):
        return ctx.write_span(drop_unreferenced_empty_local_labels_records(ctx, records, metadata_labels))
    return ctx.write_span(_drop_unreferenced_empty_local_labels_host(
        ctx, records, metadata_labels, candidates,
    ))


def run_aarch64_typed_cfg_passes(
    fragments, semantics, span, metadata_labels, cold_fallthrough_edges,
    *, phase_timing=None, _midpoint_retirement=None, _window_mask=None,
):
    """Final six passes in the original order, over the whole module, then
    the loop-separator ``nop`` cleanup, which needs the final instructions.

    Proof inputs retain their established module-union ownership and ordering.
    Missing names cannot match emitted labels; do not mutate the symbol table
    merely to record unused proof inputs.
    """
    from .self_backend_aarch64_typed_tlv import elide_dead_tlv_resolver_saves
    from .self_backend_aarch64_typed_pair import pair_adjacent_aarch64_64bit_memory_ops
    from .self_backend_aarch64_typed_peepholes import (
        _observe_peephole_boundary_permission, _retire_owned_peephole_span,
        _observe_window_mask, _snapshot_unchanged_window_span,
    )
    from .self_backend_aarch64_window_mask import TLV_CALL
    _window_mask = _observe_window_mask(_window_mask, phase_timing)
    # Custom proof iterables can call arbitrary code. Only the private
    # producer's exact containers and semantic owner retain a live summary.
    if _window_mask is not None and (type(metadata_labels) is not set
            or type(cold_fallthrough_edges) is not list
            or semantics is not fragments.semantics or semantics.verify_each):
        _window_mask.revoke()
        _window_mask = None
    try:
        if phase_timing is not None:
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_cfg_proofs")
            _window_mask = _observe_window_mask(_window_mask, phase_timing)
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
        metadata_ids = set()
        for name in metadata_labels:
            if name in fragments.symbol_ids:
                metadata_ids.add(fragments.symbol_ids[name])
        source_edge_index = {}
        for source, error, success in cold_fallthrough_edges:
            source_id = fragments.symbol_ids[source] if source in fragments.symbol_ids else -1
            error_id = fragments.symbol_ids[error] if error in fragments.symbol_ids else -1
            success_id = fragments.symbol_ids[success] if success in fragments.symbol_ids else -1
            # The previous ordered search chose the first matching source, even
            # when its target was missing. Preserve that proof exactly, rather
            # than substituting a later and possibly different proof.
            if source_id not in source_edge_index:
                source_edge_index[source_id] = (error_id, success_id)
        if phase_timing is not None:
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
            phase_timing.complete_backend_finalize("typed_cfg_proofs", started)
            _window_mask = _observe_window_mask(_window_mask, phase_timing)
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
        if phase_timing is not None:
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_thread_trampoline_branches")
            _window_mask = _observe_window_mask(_window_mask, phase_timing)
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
        result = thread_trampoline_branches(fragments, semantics, span, metadata_ids)
        if phase_timing is not None:
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
            phase_timing.complete_backend_finalize("typed_thread_trampoline_branches", started)
            _window_mask = _observe_window_mask(_window_mask, phase_timing)
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
        if phase_timing is not None:
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_fold_cond_branch_to_fallthrough")
            _window_mask = _observe_window_mask(_window_mask, phase_timing)
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
        if _window_mask is not None and not source_edge_index:
            # Only the private, fully validated stream can take this path.
            # With no cold-edge proof the fold cannot change any branch.
            semantics.require_complete(fragments.records, len(fragments.symbol_names))
            result = _snapshot_unchanged_window_span(fragments, result)
        else:
            result = fold_cond_branch_to_fallthrough(
                fragments, semantics, result, (), source_edge_index=source_edge_index,
            )
        if phase_timing is not None:
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
            phase_timing.complete_backend_finalize("typed_fold_cond_branch_to_fallthrough", started)
            _window_mask = _observe_window_mask(_window_mask, phase_timing)
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
        if phase_timing is not None:
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_drop_fallthrough_uncond_branches")
            _window_mask = _observe_window_mask(_window_mask, phase_timing)
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
        result = drop_fallthrough_uncond_branches(fragments, semantics, result)
        if phase_timing is not None:
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
            phase_timing.complete_backend_finalize("typed_drop_fallthrough_uncond_branches", started)
            _window_mask = _observe_window_mask(_window_mask, phase_timing)
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
        if phase_timing is not None:
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_drop_unreferenced_empty_local_labels")
            _window_mask = _observe_window_mask(_window_mask, phase_timing)
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
        result = drop_unreferenced_empty_local_labels(fragments, semantics, result, metadata_ids)
        if phase_timing is not None:
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
            phase_timing.complete_backend_finalize("typed_drop_unreferenced_empty_local_labels", started)
            _window_mask = _observe_window_mask(_window_mask, phase_timing)
            if _midpoint_retirement is not None:
                _observe_peephole_boundary_permission(_midpoint_retirement, phase_timing)
        if _midpoint_retirement is not None:
            result = _retire_owned_peephole_span(
                fragments, result, _midpoint_retirement, phase_timing, -2,
            )
    finally:
        if _midpoint_retirement is not None:
            _midpoint_retirement.revoke()
    if phase_timing is not None:
        started = phase_timing.begin_backend_finalize("typed_elide_dead_tlv_resolver_saves")
        _window_mask = _observe_window_mask(_window_mask, phase_timing)
    # The preceding CFG passes cannot introduce the required adjacent TLV
    # prefix: retarget keeps opcode; conditional folding leaves a branch;
    # trampoline deletion ends at a retained boundary (or end of stream);
    # fallthrough deletion retains its label/empty events; unused local
    # label deletion retains the following local/function label. Thus no
    # new four-instruction adjacency is formed by canonical CFG output.
    if _window_mask is not None and _window_mask.absent(TLV_CALL):
        semantics.require_complete(fragments.records, len(fragments.symbol_names))
        result = _snapshot_unchanged_window_span(fragments, result)
    else:
        result = elide_dead_tlv_resolver_saves(fragments, semantics, result)
    if _window_mask is not None:
        _window_mask.revoke()
    if phase_timing is not None:
        phase_timing.complete_backend_finalize("typed_elide_dead_tlv_resolver_saves", started)
        _window_mask = _observe_window_mask(_window_mask, phase_timing)
    if phase_timing is not None:
        started = phase_timing.begin_backend_finalize("typed_pair_adjacent_aarch64_64bit_memory_ops")
        _window_mask = _observe_window_mask(_window_mask, phase_timing)
    result = pair_adjacent_aarch64_64bit_memory_ops(fragments, semantics, result, enabled=True)
    if phase_timing is not None:
        phase_timing.complete_backend_finalize("typed_pair_adjacent_aarch64_64bit_memory_ops", started)
        _window_mask = _observe_window_mask(_window_mask, phase_timing)
    if phase_timing is not None:
        started = phase_timing.begin_backend_finalize("typed_drop_loop_separator_nops")
        _window_mask = _observe_window_mask(_window_mask, phase_timing)
    result = drop_loop_separator_nops(fragments, semantics, result)
    if phase_timing is not None:
        phase_timing.complete_backend_finalize("typed_drop_loop_separator_nops", started)
        _window_mask = _observe_window_mask(_window_mask, phase_timing)
    return result


if sys.implementation.name == "cpython":
    from .self_backend_aarch64_host_flat_sequence import register_flat_methods
    register_flat_methods(sys.modules[__name__], (
        "thread_trampoline_branches", "fold_cond_branch_to_fallthrough",
        "drop_fallthrough_uncond_branches", "drop_unreferenced_empty_local_labels",
        "drop_loop_separator_nops", "_host_cfg_candidates", "run_aarch64_typed_cfg_passes",
    ))
