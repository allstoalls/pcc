"""Find a thread-local variable's address once per function on Darwin.

A Mach-O image reaches a thread-local variable through its descriptor's
resolver, a call that costs about 4 ns. ELF and Windows images add an offset
to the thread pointer, so their modules are left alone. LLVM shares the
address the same way (TLSVariableHoist).

Inlining gives a runtime helper one lookup per inlined body:
``pcc_gc_store_field_ptr`` took and dropped a container lock with four
lookups of one thread state word. An instruction that names the variable as
an operand looks it up as well. Here a lookup that another lookup of the
same variable dominates is dropped and its uses read the first address. The
address cannot change in between: one native frame runs on one thread, and a
virtual thread that parks returns from its native frame first.

Lookups on paths that do not dominate each other all stay. Hoisting one
would charge a path that needs none.
"""

from __future__ import annotations

from .ir_mutator import Function, Instruction, MutableModule
from .mem2reg import _build_cfg, _immediate_dominators, _reverse_postorder
from .text_tokens import global_name_counts, replace_local_names

LOOKUP = "llvm.threadlocal.address.p0"


def thread_local_names(module: MutableModule) -> list[str]:
    names: list[str] = []
    for line in module.globals_:
        name, separator, rest = line.partition(" = ")
        if separator and " thread_local" in " " + rest.split("global", 1)[0]:
            names.append(name.strip()[1:])
    return names


def variables_named(inst: Instruction, variables: list[str]) -> list[str]:
    """The thread-local variables ``inst`` names, in ``variables`` order."""
    if "@" not in inst.text:
        return []
    counts = global_name_counts(inst.text)
    return [name for name in variables if name in counts]


def is_lookup(inst: Instruction) -> bool:
    return (inst.opcode == "call" and inst.result_name is not None
            and "@" + LOOKUP + "(" in inst.text)


def replace_global(text: str, name: str, replacement: str) -> str:
    """``text`` with each complete ``@name`` replaced."""
    token = "@" + name
    pieces: list[str] = []
    literal = 0
    at = text.find(token)
    while at >= 0:
        end = at + len(token)
        if end >= len(text) or not (text[end].isalnum() or text[end] in "_.$-"):
            pieces.append(text[literal:at])
            pieces.append(replacement)
            literal = end
        at = text.find(token, end)
    pieces.append(text[literal:])
    return "".join(pieces)


def _share_in_function(fn: Function, variables: list[str]) -> bool:
    # A phi's operand is evaluated on its edge: it stays as written.
    counts: dict[str, int] = {}
    for block in fn.blocks:
        for inst in block.instructions:
            if inst.opcode != "phi":
                for name in variables_named(inst, variables):
                    counts[name] = counts.get(name, 0) + 1
    repeated = [name for name in variables if counts.get(name, 0) > 1]
    if not repeated:
        return False
    graph = _build_cfg(fn)
    if graph is None:
        return False
    successors, predecessors = graph
    entry = fn.blocks[0].name
    order = _reverse_postorder(entry, successors)
    idom = _immediate_dominators(order, predecessors, set(order))
    if idom is None:
        return False
    by_name = {}
    for block in fn.blocks:
        by_name[block.name] = block
    taken = fn.defined_names()
    fresh = 0
    # The addresses each block leaves for the blocks it dominates.
    found: dict[str, dict[str, str]] = {}
    replacements: dict[str, str] = {}
    changed = False
    for block_name in order:
        known: dict[str, str] = {}
        if block_name != entry:
            known.update(found[idom[block_name]])
        kept: list[Instruction] = []
        block = by_name[block_name]
        for inst in block.instructions:
            names = [] if inst.opcode == "phi" else variables_named(inst, repeated)
            if names and is_lookup(inst):
                address = known.get(names[0])
                if address is None:
                    known[names[0]] = "%" + str(inst.result_name)
                    kept.append(inst)
                else:
                    replacements[str(inst.result_name)] = address
                    changed = True
                continue
            for name in names:
                address = known.get(name)
                if address is None:
                    fresh += 1
                    while "tls.address." + str(fresh) in taken:
                        fresh += 1
                    result = "%tls.address." + str(fresh)
                    kept.append(Instruction.from_text(
                        "  " + result + " = call ptr (ptr) @" + LOOKUP + "(ptr @" + name + ")\n"))
                    known[name] = result
                    address = result
                inst.text = replace_global(inst.text, name, address)
                changed = True
            kept.append(inst)
        block.instructions = kept
        found[block_name] = known
    if replacements:
        for block in fn.blocks:
            for inst in block.instructions:
                inst.text = replace_local_names(inst.text, replacements)
    return changed


def is_darwin_module(ir_text: str) -> bool:
    """Whether ``ir_text`` is for Darwin and has thread-local variables."""
    if " thread_local" not in ir_text:
        return False
    triple = ir_text.find("target triple = ")
    return triple >= 0 and "apple" in ir_text[triple:ir_text.find("\n", triple)]


def share_tls_address_text(ir_text: str) -> tuple[str, bool]:
    """Drop thread-local lookups that an equal lookup dominates."""
    if not is_darwin_module(ir_text):
        return ir_text, False
    module = MutableModule.parse(ir_text)
    variables = thread_local_names(module)
    changed = False
    for fn in module.functions:
        if _share_in_function(fn, variables):
            changed = True
    if not changed:
        return ir_text, False
    declared = False
    for line in module.declarations:
        if "@" + LOOKUP + "(" in line:
            declared = True
    if not declared:
        module.declarations.append("declare ptr @" + LOOKUP + "(ptr)\n")
    return module.serialize(), True
