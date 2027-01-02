"""Promote memory to register (mem2reg) over pcc's own IR model.

Upstream reference:

- ``/tmp/llvm-src/llvm-20.1.8.src/lib/Transforms/Utils/Mem2Reg.cpp`` selects
  the candidates: it scans **only the entry block** for ``alloca``
  instructions, because an ``alloca`` reached more than once yields a fresh
  slot per execution and a single SSA name cannot stand for it.
- ``/tmp/llvm-src/llvm-20.1.8.src/lib/Transforms/Utils/PromoteMemoryToRegister.cpp``
  implements ``llvm::PromoteMemToReg`` itself.
- Cytron, Ferrante, Rosen, Wegman and Zadeck, "Efficiently Computing Static
  Single Assignment Form and the Control Dependence Graph", TOPLAS 13(4),
  1991: place phi nodes at the iterated dominance frontier of the blocks
  that define the variable, then rename uses on a dominator-tree walk.
- Cooper, Harvey and Kennedy, "A Simple, Fast Dominance Algorithm", 2001:
  the iterative immediate-dominator loop and the dominance-frontier loop
  used below.

Why a third implementation exists, and why this is the one that survives.
pcc had two already and neither can be the production path:

- ``pcc/ir_passes/mem2reg.py`` is the faithful port, but it reads the
  function through ``llvmlite.binding``.  A self-hosted ``pcc1`` has no
  llvmlite, so that pass can never run in the compiler pcc ships, and it
  cannot be on the path to a runtime with no llvmlite anywhere.
- ``pcc/frontends/python/compiled_default_passes.py`` is llvmlite-free but only
  implements a textual subset: single-block slots, plus one entry-block
  store that precedes every load.  It needs no dominance information and so
  cannot promote anything that requires a phi.

This module is the full algorithm over ``native_ir.ir_mutator``'s
standard-library-only IR model, with no llvmlite and no ``pcc.ir_passes``
import.  Measured on the 186 runtime-archive modules, which hold 17870
allocas, 74991 loads and 36493 stores:

    owned textual subset       24.5% of the memory operations removed
    ported llvmlite pass       68.9%
    LLVM's own mem2reg + sroa  75.1%

Entry-block allocas were 17483 of those 17870 (97.8%) in that runtime sample.
Ordinary Python functions also have an activation check before their original
entry block. Include scalar slots in a proven single-execution prologue: each
admitted block has only one predecessor block, itself already admitted from
the predecessor-free function entry. A loop backedge prevents admission. This
does not move allocations or checks, and does not admit arbitrary loop slots.

Everything here fails closed.  A terminator this module cannot read, an
alloca whose address reaches anything but a matching load or store, a
non-scalar slot, a volatile or atomic access, or a stored value that is not
a simple operand all leave the function exactly as it was.
"""

from __future__ import annotations

from .ir_mutator import Instruction, MutableModule
from .text_tokens import replace_local_names


_NAME_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.$-"

_SCALAR_TYPES = frozenset(
    {"half", "bfloat", "float", "double", "fp128", "x86_fp80", "ptr"}
)

# ``ret``/``unreachable``/``resume`` end a path; the exception-handling
# terminators are deliberately absent, so a function containing one is left
# alone rather than analysed with an incomplete CFG.
_TERMINATORS_WITHOUT_SUCCESSORS = frozenset({"ret", "unreachable", "resume"})

# A promoted slot trades its loads and stores for phi operands, and every
# operand is an edge copy in machine code.  The frontend's i1 ``.owned`` flags
# are read once at a function's shared error exit; Stage1's largest function
# has 2178 error edges into that exit, so promoting its 240 flags added 522k
# phi operands (25.7 MB of a 33.6 MB module) to remove about 20 accesses each.
# Promote a slot only while its phi operands stay within this budget.
_PHI_OPERANDS_PER_ACCESS = 4
_PHI_OPERAND_SLACK = 64
_TERMINATORS_WITH_LABELS = frozenset(
    {"br", "switch", "indirectbr", "invoke", "callbr"}
)

# Instruction decoding is hand-rolled rather than regex-based, matching the
# textual tier in ``py_frontend/compiled_default_passes``.  `re` is not
# natively lowered in the no-libpython closure, so importing it here costs
# CPython fallback calls in a module pcc1 runs on every compile: measured at
# 20 for this module alone.  These three parsers are the same finite subsets
# the textual tier proves, and they fail closed by returning None.


def _split_assignment(line: str):
    """``%name = rhs`` -> ``(name, rhs)``, or None."""
    stripped = line.strip()
    if not stripped.startswith("%"):
        return None
    marker = stripped.find(" = ")
    if marker < 0:
        return None
    name = stripped[1:marker]
    if not name or not _is_simple_name(name):
        return None
    return name, stripped[marker + 3 :].strip()


def _split_top_level(text: str, delimiter: str) -> list[str]:
    """Split on *delimiter* outside brackets; [] on unbalanced input."""
    out: list[str] = []
    round_depth = 0
    square_depth = 0
    brace_depth = 0
    angle_depth = 0
    start = 0
    index = 0
    while index < len(text):
        char = text[index]
        if char == "(":
            round_depth = round_depth + 1
        elif char == ")":
            round_depth = round_depth - 1
        elif char == "[":
            square_depth = square_depth + 1
        elif char == "]":
            square_depth = square_depth - 1
        elif char == "{":
            brace_depth = brace_depth + 1
        elif char == "}":
            brace_depth = brace_depth - 1
        elif char == "<":
            angle_depth = angle_depth + 1
        elif char == ">":
            angle_depth = angle_depth - 1
        elif char == delimiter and (
            round_depth == 0
            and square_depth == 0
            and brace_depth == 0
            and angle_depth == 0
        ):
            out.append(text[start:index])
            start = index + 1
        if round_depth < 0 or square_depth < 0 or brace_depth < 0 or angle_depth < 0:
            return []
        index = index + 1
    if round_depth != 0 or square_depth != 0 or brace_depth != 0 or angle_depth != 0:
        return []
    out.append(text[start:])
    return out


def _pointer_operand_name(text: str):
    """``ptr %name`` -> ``name``, or None."""
    stripped = str(text).strip()
    if not stripped.startswith("ptr "):
        return None
    operand = stripped[len("ptr ") :].strip()
    if not operand.startswith("%"):
        return None
    pieces = operand[1:].split()
    if not pieces:
        return None
    name = pieces[0]
    if not _is_simple_name(name):
        return None
    return name


def _parse_alloca(text: str):
    """``%name = alloca ty[, ...]`` -> ``(name, ty)``, or None."""
    if "alloca " not in text:
        return None
    assignment = _split_assignment(text)
    if assignment is None:
        return None
    name, rhs = assignment
    if not rhs.startswith("alloca "):
        return None
    pieces = _split_top_level(rhs[len("alloca ") :], ",")
    if not pieces:
        return None
    slot_type = pieces[0].strip()
    if not slot_type:
        return None
    return name, slot_type


def _parse_store(text: str):
    """``store ty value, ptr %p[, ...]`` -> ``(ty, value, p)``, or None.

    ``store atomic`` and ``store volatile`` fall out on their own: the type
    token becomes ``atomic``/``volatile``, which is not a scalar type.
    """
    if "store " not in text:
        return None
    stripped = text.strip()
    if not stripped.startswith("store "):
        return None
    pieces = _split_top_level(stripped[len("store ") :], ",")
    if len(pieces) < 2:
        return None
    first = pieces[0].strip()
    split_at = first.find(" ")
    if split_at <= 0:
        return None
    store_type = first[:split_at].strip()
    value = first[split_at + 1 :].strip()
    pointer = _pointer_operand_name(pieces[1])
    if pointer is None:
        return None
    return store_type, value, pointer


def _parse_load(text: str):
    """``%r = load ty, ptr %p[, ...]`` -> ``(r, ty, p)``, or None."""
    if "load " not in text:
        return None
    assignment = _split_assignment(text)
    if assignment is None:
        return None
    result, rhs = assignment
    if not rhs.startswith("load "):
        return None
    pieces = _split_top_level(rhs[len("load ") :], ",")
    if len(pieces) < 2:
        return None
    load_type = pieces[0].strip()
    pointer = _pointer_operand_name(pieces[1])
    if pointer is None:
        return None
    return result, load_type, pointer


def _is_simple_name(name: str) -> bool:
    if not name:
        return False
    for char in name:
        if char not in _NAME_CHARS:
            return False
    return True


# A dominance-frontier runner walks up idom links, which is bounded by the
# depth of the dominator tree.  The bound exists so that malformed dominance
# information degrades into "leave this function alone" instead of hanging a
# build.
_IDOM_WALK_LIMIT = 1 << 20


def mem2reg_text(ir_text: str) -> tuple[str, bool]:
    """Promote what this module can prove, returning ``(text, changed)``."""

    return mem2reg_with_decisions(ir_text, None)


def mem2reg_with_decisions(ir_text: str, decisions) -> tuple[str, bool]:
    """Append CFG decisions when requested and return (text, changed)."""

    text = str(ir_text)
    if " = alloca " not in text:
        return text, False
    module = MutableModule.parse(text)
    changed = False
    for function in module.functions:
        if _promote_function(function, decisions):
            changed = True
    if not changed:
        return text, False
    return module.serialize(), True


def _decision(function, candidate, decision, category, reason):
    return {
        "schema": "pcc.optimization_decision.v1",
        "event": "decision",
        "pass": "mem2reg",
        "phase": "cfg",
        "function": function.name,
        "candidate": candidate,
        "decision": decision,
        "category": category,
        "reason": reason,
    }


def _promote_function(function, decisions=None) -> bool:
    blocks = function.blocks
    if len(blocks) == 0:
        return False
    cfg = _build_cfg(function)
    if cfg is None:
        if decisions is not None:
            decisions.append(_decision(function, None, "skipped", "legality", "unproved_cfg"))
        return False
    successors, predecessors = cfg
    entry = blocks[0].name
    once = _single_execution_prologue(entry, successors, predecessors)
    candidates = _entry_block_candidates(function, once)
    if not candidates:
        return False
    order = _reverse_postorder(entry, successors)
    reachable = set(order)
    idom = _immediate_dominators(order, predecessors, reachable)
    if idom is None:
        if decisions is not None:
            decisions.append(_decision(function, None, "skipped", "legality", "unproved_dominators"))
        return False
    frontiers = _dominance_frontiers(order, predecessors, idom, reachable)
    if frontiers is None:
        if decisions is not None:
            decisions.append(_decision(function, None, "skipped", "legality", "unproved_frontiers"))
        return False
    uses = _collect_uses(function, candidates, reachable, decisions)
    if not uses:
        return False
    children = _dominator_children(order, idom, entry)
    costs = {} if decisions is not None else None
    plan = _rename(
        function,
        uses,
        successors,
        predecessors,
        idom,
        frontiers,
        children,
        entry,
        reachable,
        costs,
    )
    applied = plan is not None and _apply(function, plan)
    if decisions is not None:
        # The cost check only admits a slot to renaming. The whole function
        # must also pass the final removed-reference check before we credit it.
        for name in costs:
            accesses, operands, budget, over_budget = costs[name]
            if over_budget:
                row = _decision(function, name, "rejected", "cost", "phi_operand_budget_exceeded")
            elif applied:
                row = _decision(function, name, "promoted", "applied", "slot_promoted")
            else:
                reason = "unproved_rename" if plan is None else "removed_reference_remains"
                row = _decision(function, name, "rejected", "legality", reason)
            row["accesses"] = accesses
            row["estimated_phi_operands"] = operands
            row["budget"] = budget
            decisions.append(row)
    return applied


def _single_execution_prologue(entry: str, successors: dict, predecessors: dict) -> set:
    """A conservative prefix whose blocks cannot be reached a second time.

    Duplicate branch/switch edges from one predecessor still choose one edge
    per execution. Joins and backedges with another predecessor stop the walk.
    """
    once = set()
    if predecessors.get(entry):
        return once
    once.add(entry)
    pending = [entry]
    while pending:
        parent = pending.pop()
        for child in successors[parent]:
            if child in once:
                continue
            single = True
            for predecessor in predecessors[child]:
                if predecessor != parent:
                    single = False
                    break
            if single:
                once.add(child)
                pending.append(child)
    return once


def _entry_block_candidates(function, once: set) -> dict[str, str]:
    """Scalar slots in the one-execution entry/prologue region.

    All other escape, access-type, atomic/volatile and reachability checks
    remain in the shared use classifier before any promotion is planned.
    """
    out: dict[str, str] = {}
    for block in function.blocks:
        if block.name not in once:
            continue
        for instruction in block.instructions:
            parsed = _parse_alloca(instruction.text)
            if parsed is None:
                continue
            alloca_name, slot_type = parsed
            if not _is_scalar_type(slot_type):
                continue
            out[alloca_name] = slot_type
    return out


def _rejected_use(function, name, block, instruction):
    """Explain a conservative use rejection without changing eligibility."""
    row = _decision(function, name, "rejected", "legality", "unsupported_slot_use")
    row["opcode"] = instruction.opcode
    row["block"] = block.name
    # Raw tokens also occur in comments and strings. Only attribute a direct
    # call with a complete, unquoted pointer argument to a named callee.
    text = instruction.text.strip()
    if instruction.opcode != "call" or '"' in text or ";" in text or not text.endswith(")"):
        return row
    at = text.find("@")
    opening = text.find("(", at)
    if at < 0 or opening < 0:
        return row
    callee = text[at + 1:opening].strip()
    if _is_simple_name(callee):
        for argument in _split_top_level(text[opening + 1:-1], ","):
            if argument.strip() == "ptr %" + name:
                row["reason"] = "address_passed_to_call"
                row["callee"] = callee
                break
    return row


def _collect_uses(function, candidates: dict[str, str], reachable: set, decisions=None):
    """Classify every mention of a candidate, dropping the ones that escape.

    Returns ``{alloca: {"type", "loads", "stores"}}`` where ``loads`` and
    ``stores`` are ``(block, index, payload)``.  An alloca survives only
    when every instruction naming it is its own definition, a matching store
    into it, or a matching load out of it.
    """
    surviving = dict(candidates)
    loads: dict[str, list] = {}
    stores: dict[str, list] = {}
    for name in surviving:
        loads[name] = []
        stores[name] = []
    for block in function.blocks:
        block_reachable = block.name in reachable
        for index, instruction in enumerate(block.instructions):
            text = instruction.text
            if "%" not in text:
                continue
            names = _local_names(text)
            if not names:
                continue
            mentioned = []
            for name in names:
                if name in surviving:
                    mentioned.append(name)
            if not mentioned:
                continue
            alloca_parsed = _parse_alloca(text)
            store_parsed = _parse_store(text)
            load_parsed = _parse_load(text)
            for name in mentioned:
                if name not in surviving:
                    continue
                if alloca_parsed is not None and alloca_parsed[0] == name:
                    continue
                # A slot whose load or store sits in a block the entry cannot
                # reach has no place in the dominator-tree walk below, and
                # deleting the instruction would leave that block referring to
                # a value that no longer exists.
                if not block_reachable:
                    if decisions is not None:
                        decisions.append(_decision(function, name, "rejected", "legality", "unreachable_use"))
                    _drop(surviving, loads, stores, name)
                    continue
                if (
                    store_parsed is not None
                    and store_parsed[2] == name
                    and store_parsed[0] == surviving[name]
                ):
                    value = store_parsed[1]
                    if not _is_simple_operand(value) or value == "%" + name:
                        if decisions is not None:
                            decisions.append(_decision(
                                function, name, "rejected", "legality", "unsupported_store_value"
                            ))
                        _drop(surviving, loads, stores, name)
                        continue
                    stores[name].append((block.name, index, value))
                    continue
                if (
                    load_parsed is not None
                    and load_parsed[2] == name
                    and load_parsed[1] == surviving[name]
                ):
                    loads[name].append((block.name, index, load_parsed[0]))
                    continue
                if decisions is not None:
                    decisions.append(_rejected_use(function, name, block, instruction))
                _drop(surviving, loads, stores, name)
    out: dict[str, dict] = {}
    for name in surviving:
        if not loads[name] and not stores[name]:
            if decisions is not None:
                decisions.append(_decision(function, name, "skipped", "eligibility", "no_accesses"))
            continue
        out[name] = {
            "type": surviving[name],
            "loads": loads[name],
            "stores": stores[name],
        }
    return out


def _drop(surviving: dict, loads: dict, stores: dict, name: str) -> None:
    surviving.pop(name, None)
    loads.pop(name, None)
    stores.pop(name, None)


def _build_cfg(function):
    """Successors and predecessors per block, or ``None`` when unreadable.

    Predecessor lists keep duplicate edges: ``br i1 %c, label %x, label %x``
    contributes two entries and a phi in ``%x`` must carry two.
    """
    names = set()
    for block in function.blocks:
        if block.name in names:
            return None
        names.add(block.name)
    successors: dict[str, list] = {}
    predecessors: dict[str, list] = {}
    for block in function.blocks:
        successors[block.name] = []
        predecessors[block.name] = []
    for block in function.blocks:
        terminator = _terminator_text(block)
        if terminator is None:
            return None
        opcode, terminator_text = terminator
        if opcode in _TERMINATORS_WITHOUT_SUCCESSORS:
            continue
        targets = _label_operands(terminator_text)
        if not targets:
            return None
        for target in targets:
            if target not in successors:
                return None
            successors[block.name].append(target)
            predecessors[target].append(block.name)
    return successors, predecessors


def _terminator_text(block):
    """The block's terminator opcode plus its full text, or ``None``.

    A terminator may span lines, and the owned IR model stores one line per
    ``Instruction``:

        switch i64 %k, label %other [
          i64 1, label %one
        ]

    leaves ``]`` as the block's last instruction, so reading only that line
    reports no recognizable terminator and the whole function is skipped.
    Scan back to the last recognized terminator opcode instead and take
    everything from there to the end of the block as its text.
    """
    instructions = block.instructions
    index = len(instructions) - 1
    while index >= 0:
        opcode = instructions[index].opcode
        if opcode in _TERMINATORS_WITHOUT_SUCCESSORS or opcode in _TERMINATORS_WITH_LABELS:
            pieces = []
            cursor = index
            while cursor < len(instructions):
                pieces.append(instructions[cursor].text)
                cursor = cursor + 1
            return opcode, "".join(pieces)
        index = index - 1
    return None


def _label_operands(text: str) -> list[str]:
    """Every ``label %name`` operand, in order.

    The token must be a maximal ``label``; a value named ``%label`` is not a
    branch target and must not be read as one.
    """
    out: list[str] = []
    index = 0
    limit = len(text)
    while index < limit:
        found = text.find("label", index)
        if found < 0:
            index = limit
            continue
        after = found + 5
        preceded_by_name = found > 0 and text[found - 1] in _NAME_CHARS
        index = after
        if preceded_by_name or after >= limit:
            continue
        cursor = after
        while cursor < limit and (text[cursor] == " " or text[cursor] == "\t"):
            cursor = cursor + 1
        if cursor >= limit or text[cursor] != "%":
            continue
        end = cursor + 1
        while end < limit and text[end] in _NAME_CHARS:
            end = end + 1
        name = text[cursor + 1 : end]
        index = end
        if name:
            out.append(name)
    return out


def _reverse_postorder(entry: str, successors: dict) -> list[str]:
    """Blocks reachable from *entry*, in reverse postorder.

    The traversal is an explicit stack rather than recursion: real emitted
    modules reach tens of thousands of blocks in one function.
    """
    order: list[str] = []
    visited = set()
    visited.add(entry)
    stack = [[entry, 0]]
    while stack:
        frame = stack[-1]
        node = frame[0]
        children = successors.get(node, [])
        if frame[1] < len(children):
            child = children[frame[1]]
            frame[1] = frame[1] + 1
            if child not in visited:
                visited.add(child)
                stack.append([child, 0])
            continue
        stack.pop()
        order.append(node)
    order.reverse()
    return order


def _immediate_dominators(order: list, predecessors: dict, reachable: set):
    """Cooper/Harvey/Kennedy iterative immediate dominators."""
    if not order:
        return None
    number: dict[str, int] = {}
    for index, block in enumerate(order):
        number[block] = index
    # The latest predecessor first: the walks of a join with many of them then
    # climb the tree once in all, and not once for each. An error exit that a
    # long function jumps to from everywhere is such a join.
    incoming: dict[str, list] = {}
    for block in order:
        numbered = []
        for predecessor in predecessors.get(block, []):
            if predecessor in reachable and predecessor in number:
                numbered.append((number[predecessor], predecessor))
        numbered.sort(reverse=True)
        incoming[block] = [predecessor for _number, predecessor in numbered]
    entry = order[0]
    idom: dict[str, str] = {entry: entry}
    changed = True
    rounds = 0
    while changed:
        changed = False
        rounds = rounds + 1
        if rounds > len(order) + 2:
            return None
        for block in order[1:]:
            new_idom = ""
            for predecessor in incoming[block]:
                if predecessor not in idom:
                    continue
                if new_idom == "":
                    new_idom = predecessor
                    continue
                joined = _intersect(predecessor, new_idom, idom, number)
                if joined is None:
                    return None
                new_idom = joined
            if new_idom != "" and idom.get(block) != new_idom:
                idom[block] = new_idom
                changed = True
    for block in order:
        if block not in idom:
            return None
    return idom


def _intersect(left: str, right: str, idom: dict, number: dict):
    finger1 = left
    finger2 = right
    steps = 0
    while finger1 != finger2:
        steps = steps + 1
        if steps > _IDOM_WALK_LIMIT:
            return None
        while number[finger1] > number[finger2]:
            finger1 = idom.get(finger1, "")
            if finger1 == "":
                return None
        while number[finger2] > number[finger1]:
            finger2 = idom.get(finger2, "")
            if finger2 == "":
                return None
    return finger1


def _dominance_frontiers(order: list, predecessors: dict, idom: dict, reachable: set):
    """Cooper/Harvey/Kennedy dominance frontiers, section 5."""
    frontiers: dict[str, list] = {}
    members: dict[str, set] = {}
    for block in order:
        frontiers[block] = []
        members[block] = set()
    # Only ordinary string graphs can skip repeated lookups without changing
    # custom container/coercion behavior.  Keep the original walk otherwise.
    cacheable = (type(order) is list and type(predecessors) is dict
                 and type(idom) is dict and type(reachable) is set
                 and type(_IDOM_WALK_LIMIT) is int)
    if cacheable:
        for block in order:
            if type(block) is not str:
                cacheable = False
                break
    if cacheable:
        for block in reachable:
            if type(block) is not str:
                cacheable = False
                break
    if cacheable:
        for block, parent in idom.items():
            if type(block) is not str or type(parent) is not str:
                cacheable = False
                break
    if cacheable:
        for block, incoming in predecessors.items():
            if type(block) is not str or type(incoming) is not list:
                cacheable = False
                break
            for predecessor in incoming:
                if type(predecessor) is not str:
                    cacheable = False
                    break
            if not cacheable:
                break
    for block in order:
        joining = []
        for predecessor in predecessors.get(block, []):
            if predecessor in reachable:
                joining.append(predecessor)
        if len(joining) < 2:
            continue
        stop = idom[block]
        # Completed suffix lengths belong to this join only.  Membership
        # alone cannot justify stopping: a longer prefix may exceed the cap.
        completed: dict[str, int] = {}
        for predecessor in joining:
            runner = predecessor
            steps = 0
            path: list[str] = []
            while runner != stop:
                steps = steps + 1
                if steps > _IDOM_WALK_LIMIT:
                    return None
                if cacheable and runner in completed:
                    steps = steps + completed[runner] - 1
                    if steps > _IDOM_WALK_LIMIT:
                        return None
                    break
                if block not in members[runner]:
                    members[runner].add(block)
                    frontiers[runner].append(block)
                if cacheable:
                    path.append(runner)
                next_runner = idom.get(runner, "")
                if next_runner == "" or next_runner == runner:
                    runner = stop
                    continue
                runner = next_runner
            # Publish only after the entire predecessor walk has succeeded.
            # A cycle or over-limit prefix never makes a partial cache entry.
            if cacheable:
                for index, visited in enumerate(path):
                    completed[visited] = steps - index
    return frontiers


def _dominator_children(order: list, idom: dict, entry: str) -> dict[str, list]:
    children: dict[str, list] = {}
    for block in order:
        children[block] = []
    for block in order:
        if block == entry:
            continue
        parent = idom[block]
        if parent != block:
            children[parent].append(block)
    return children


def _live_in_blocks(slot_uses: dict, predecessors: dict, reachable: set) -> set:
    """Find incoming values that can reach a load before a replacement store.

    Like PromoteMemoryToRegister's live-in filter, walk backward from upward
    exposed loads, stopping at definitions. A block with both operations
    needs its incoming value only when a load precedes its first store.
    """
    first_store: dict[str, int] = {}
    for block, index, _value in slot_uses["stores"]:
        if block not in first_store or index < first_store[block]:
            first_store[block] = index
    work = []
    for block, index, _result in slot_uses["loads"]:
        if block not in first_store or index < first_store[block]:
            work.append(block)
    live_in = set()
    while work:
        block = work.pop()
        if block not in reachable or block in live_in:
            continue
        live_in.add(block)
        for predecessor in predecessors.get(block, []):
            if predecessor not in first_store and predecessor not in live_in:
                work.append(predecessor)
    return live_in


def _phi_blocks(store_blocks: list, frontiers: dict, reachable: set, live_in: set) -> list:
    """Pruned iterated dominance frontier of the defining blocks."""
    if not live_in:
        return []
    defining = set()
    work = []
    for block in store_blocks:
        if block in reachable and block not in defining:
            defining.add(block)
            work.append(block)
    placed: list[str] = []
    placed_set = set()
    queued = set(work)
    while work:
        block = work.pop()
        queued.discard(block)
        for target in frontiers.get(block, []):
            if target not in live_in or target in placed_set:
                continue
            placed_set.add(target)
            placed.append(target)
            if target not in defining and target not in queued:
                queued.add(target)
                work.append(target)
    return placed


def _rename(
    function,
    uses: dict,
    successors: dict,
    predecessors: dict,
    idom: dict,
    frontiers: dict,
    children: dict,
    entry: str,
    reachable: set,
    costs=None,
):
    """Place phis, then rename on a dominator-tree walk.

    Returns the plan the caller applies: which instructions to delete, which
    phi lines to insert, and what each removed load result becomes.
    """
    plan = plan_slot_values(
        uses, successors, predecessors, frontiers, children, entry, reachable,
        costs, function.defined_names(), -1, set(),
    )
    if plan is None:
        return None
    return _text_plan(plan, uses, predecessors)


# The check of the plan. pcc/proof/slot_plan.py proves that a promotion which
# passes it reads the same values on every way through the function.


def _closed(blocks: set, predecessors: dict) -> bool:
    """Whether no block of these leads to another one."""
    for block, befores in predecessors.items():
        if block not in blocks:
            for before in befores:
                if before in blocks:
                    return False
    return True


def _slot_accesses(names: list, events: dict, replacements: dict):
    """What each block leaves in a slot, and what its loads expect on entry.

    None if a load does not get what the last access before it left.
    """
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


def _slot_holds(ends: dict, starts: list, joins: list, predecessors: dict, reachable: set, apart: set, entry, unwritten) -> bool:
    """Whether a slot has on entry to a block what a load or a new PHI there expects.

    It asks backwards: a block without an access has to get the same value
    from every block before it.
    """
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


def _names_resolved(replacements: dict, final: dict) -> bool:
    """Whether each removed load becomes what the value that it read becomes."""
    for name in replacements:
        value = replacements[name]
        if value.startswith("%") and value[1:] in final:
            value = final[value[1:]]
        if final[name] != value:
            return False
    return True


def plan_slot_values(uses, successors, predecessors, frontiers, children,
                     entry, reachable, costs, taken, first_phi_id, apart):
    """Share pruned placement, budget and renaming across the two IRs.

    Indexed clients pass numeric operands and reserve contiguous IDs for
    new PHIs. They can inspect the plan before publishing any mutations.
    ``apart`` has the blocks that an exceptional exit in the middle of a block
    can lead to. They are not to ask for a slot.
    """
    indexed = first_phi_id >= 0

    # phi_for[block][alloca] = phi ssa name
    phi_for: dict[str, dict] = {}
    phi_sequence: list = []
    names = []
    placements: dict[str, list] = {}
    for name in sorted(uses.keys()):
        store_blocks = []
        for block_name, _index, _value in uses[name]["stores"]:
            store_blocks.append(block_name)
        live_in = _live_in_blocks(uses[name], predecessors, reachable)
        blocks_for_name = _phi_blocks(store_blocks, frontiers, reachable, live_in)
        operands = 0
        for block_name in blocks_for_name:
            operands = operands + len(predecessors.get(block_name, []))
        accesses = len(uses[name]["loads"]) + len(uses[name]["stores"])
        budget = _PHI_OPERANDS_PER_ACCESS * accesses + _PHI_OPERAND_SLACK
        over_budget = operands > budget
        if costs is not None:
            costs[name] = (accesses, operands, budget, over_budget)
        if over_budget:
            # Left exactly as it was: its alloca, loads and stores stay.
            continue
        names.append(name)
        placements[name] = blocks_for_name
    if not names:
        return None
    for name in names:
        # The occupied set only grows. A slot's next PHI cannot use a
        # suffix already tested for an earlier placement of that slot.
        base = name + ".phi"
        suffix = 0
        for block_name in placements[name]:
            slot = phi_for.get(block_name)
            if slot is None:
                slot = {}
                phi_for[block_name] = slot
            if name in slot:
                continue
            phi_name, suffix = _next_name(base, taken, suffix)
            slot[name] = first_phi_id + len(phi_sequence) if indexed else phi_name
            phi_sequence.append((block_name, name, phi_name))

    # Per-block, per-alloca load and store events, addressed by instruction
    # index so the walk can read them in program order.
    events: dict[str, dict] = {}
    removals: dict[str, set] = {}
    for name in names:
        for block_name, index, result in uses[name]["loads"]:
            _record_event(events, removals, block_name, index, "load", name, result)
        for block_name, index, value in uses[name]["stores"]:
            _record_event(events, removals, block_name, index, "store", name, value)

    replacements: dict[str, str] = {}
    incoming: dict[str, list] = {}
    for block_name, name, phi_name in phi_sequence:
        incoming[phi_name] = []

    current: dict[str, str] = {}
    for name in names:
        current[name] = None if indexed else "undef"

    # Explicit stack: [block, child cursor, values from before this block's
    # first writes]. Untouched slots already have the parent frame's value.
    stack = [[entry, 0, None]]
    steps = 0
    limit = len(reachable) + 2
    while stack:
        frame = stack[-1]
        block_name = frame[0]
        if frame[2] is None:
            steps = steps + 1
            if steps > limit:
                return None
            saved: dict[str, str] = {}
            frame[2] = saved
            slot = phi_for.get(block_name)
            if slot is not None:
                for name in sorted(slot.keys()):
                    saved[name] = current[name]
                    current[name] = slot[name] if indexed else "%" + slot[name]
            block_events = events.get(block_name)
            if block_events is not None:
                for index in sorted(block_events.keys()):
                    kind, name, payload = block_events[index]
                    if kind == "store":
                        if name not in saved:
                            saved[name] = current[name]
                        current[name] = payload
                    else:
                        replacements[payload] = current[name]
            for successor in successors.get(block_name, []):
                successor_slot = phi_for.get(successor)
                if successor_slot is None:
                    continue
                for name in sorted(successor_slot.keys()):
                    ref = successor_slot[name]
                    key = phi_sequence[ref - first_phi_id][2] if indexed else ref
                    incoming[key].append(
                        (block_name, current[name])
                    )
        child_list = children.get(block_name, [])
        if frame[1] < len(child_list):
            child = child_list[frame[1]]
            frame[1] = frame[1] + 1
            stack.append([child, 0, None])
            continue
        restore = frame[2]
        for name in restore:
            current[name] = restore[name]
        stack.pop()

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


def _text_plan(plan, uses, predecessors):
    incoming = plan["incoming"]
    # Every phi must name each predecessor edge exactly once.  An edge from a
    # block the entry cannot reach never executes, so ``undef`` is the honest
    # incoming value; leaving the edge out would be invalid IR.
    phi_lines: dict[str, list] = {}
    for block_name, name, phi_name in plan["phi_sequence"]:
        seen: dict[str, str] = {}
        for pred, value in incoming[phi_name]:
            seen[pred] = value
        pieces = []
        for pred in predecessors.get(block_name, []):
            value = seen.get(pred, "undef")
            pieces.append("[ " + value + ", %" + pred + " ]")
        if not pieces:
            return None
        line = (
            "  %"
            + phi_name
            + " = phi "
            + uses[name]["type"]
            + " "
            + ", ".join(pieces)
            + "\n"
        )
        lines = phi_lines.get(block_name)
        if lines is None:
            lines = []
            phi_lines[block_name] = lines
        lines.append(line)

    replacements = _resolve(plan["replacements"])
    if not _names_resolved(plan["replacements"], replacements):
        return None
    return {
        "removals": plan["removals"],
        "phi_lines": phi_lines,
        "replacements": replacements,
        "allocas": plan["allocas"],
    }


def _record_event(
    events: dict,
    removals: dict,
    block_name: str,
    index: int,
    kind: str,
    name: str,
    payload: object,  # a value name, or its id when the plan is indexed
) -> None:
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


def _apply(function, plan: dict) -> bool:
    removals = plan["removals"]
    phi_lines = plan["phi_lines"]
    replacements = plan["replacements"]
    allocas = set(plan["allocas"])

    # Stage the new instruction lists. In a mixed module a different function
    # can force serialization even when this function fails its final check.
    pending_blocks = []
    for block in function.blocks:
        drop = removals.get(block.name, set())
        instructions = []
        for index, instruction in enumerate(block.instructions):
            if index in drop:
                continue
            if instruction.opcode == "alloca":
                parsed = _parse_alloca(instruction.text)
                if parsed is not None and parsed[0] in allocas:
                    continue
            instructions.append(instruction)
        inserted = phi_lines.get(block.name)
        if inserted:
            # Phis must precede every non-phi instruction, and must follow the
            # phis the frontend already emitted.
            at = 0
            while at < len(instructions) and instructions[at].opcode == "phi":
                at = at + 1
            new_instructions = list(instructions[:at])
            for line in inserted:
                new_instructions.append(Instruction.from_text(line))
            new_instructions.extend(instructions[at:])
            instructions = new_instructions
        pending_blocks.append(instructions)

    # Kept instructions still belong to the original blocks. Stage just the
    # changed spellings until all references, including new phis, are valid.
    removed = allocas
    for name in replacements:
        removed.add(name)
    changed_instructions = []
    changed_texts = []
    for instructions in pending_blocks:
        for instruction in instructions:
            text = instruction.text
            if replacements:
                text = replace_local_names(text, replacements)
            if "%" in text:
                for name in _local_names(text):
                    if name in removed:
                        return False
            if text != instruction.text:
                changed_instructions.append(instruction)
                changed_texts.append(text)
    for index, instruction in enumerate(changed_instructions):
        instruction.text = changed_texts[index]
    for index, block in enumerate(function.blocks):
        block.instructions = pending_blocks[index]
    return True


def _resolve(replacements: dict) -> dict:
    """Collapse chains: a load replaced by another removed load's result."""
    out = dict(replacements)
    limit = len(out) + 1
    rounds = 0
    changed = True
    while changed and rounds < limit:
        changed = False
        rounds = rounds + 1
        for name in list(out.keys()):
            value = out[name]
            if not value.startswith("%"):
                continue
            target = out.get(value[1:])
            if target is not None and target != value:
                out[name] = target
                changed = True
    return out


def _local_names(text: str) -> list[str]:
    """Every maximal ``%name`` token, in order, without duplicates."""
    names: list[str] = []
    seen = set()
    index = 0
    limit = len(text)
    while index < limit:
        index = text.find("%", index)
        if index < 0:
            break
        end = index + 1
        while end < limit and text[end] in _NAME_CHARS:
            end = end + 1
        name = text[index + 1 : end]
        if name != "" and name not in seen:
            seen.add(name)
            names.append(name)
        index = end
    return names


def _is_scalar_type(slot_type: str) -> bool:
    text = str(slot_type).strip()
    if text in _SCALAR_TYPES:
        return True
    if text.startswith("i") and text[1:].isdigit():
        return int(text[1:]) > 0
    return False


def _is_simple_operand(value: str) -> bool:
    text = str(value).strip()
    if not text or " " in text or "," in text or "(" in text:
        return False
    return True


def _fresh_name(base: str, taken: set) -> str:
    return _next_name(base, taken, 0)[0]


def _next_name(base: str, taken: set, suffix: int) -> tuple:
    name = base if suffix == 0 else base + "." + str(suffix)
    while name in taken:
        suffix += 1
        name = base + "." + str(suffix)
    taken.add(name)
    return name, suffix + 1
