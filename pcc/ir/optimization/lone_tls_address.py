"""Keep a thread-local variable's address while the process has one thread, on Darwin.

The resolver that finds a thread-local variable in a Mach-O image takes a
call for each lookup (``share_tls_address.py``), and making and freeing one
object asks it about ten times. With one thread each variable has one
address. So the first lookup writes the address to an ordinary word, and the
next ones read it there:

    word = pcc_sole_thread
    if word == 1: address = known; if address != 0: go on
    address = resolver(variable)
    if word == 1: known = address

``pcc_sole_thread`` is 1 only while the process has one thread, it is -1
before another one starts, and then it stays -1 (freestanding_process_threads.py,
pcc/proof/sole_thread.py). So the thread that finds an address in the word
wrote it there itself. pcc/proof/lone_tls.py proves this for the blocks that
this module makes. A later thread sees -1 and asks the resolver as before.

This is the last step of a runtime object, after lookups are shared and slow
paths outlined (runtime_object_step.link_time_ir). An instruction that names a variable as an operand is a lookup too; a phi's
operand is found on its edge and stays. ELF and Windows images add an offset
to the thread pointer, so their modules are left alone.
"""

from __future__ import annotations

from .ir_mutator import BasicBlock, Function, Instruction, MutableModule
from .share_tls_address import (
    LOOKUP,
    is_darwin_module,
    is_lookup,
    replace_global,
    thread_local_names,
    variables_named,
)
from .text_tokens import replace_local_names

WORD = "pcc_sole_thread"
KNOWN = "pcc.tls.known."
# A lookup grows by about 100 bytes. These variables belong to the ways of
# several threads, to the log and to a fatal report, and the inliner has put
# five thousand lookups of them into the runtime: they ask the resolver.
SELDOM = frozenset((
    "pcc_tls_thread_state_py", "pcc_tls_thread_id_py", "pcc_tls_thread_record_py",
    "pcc_tls_graph_wait_node_py", "pcc_tls_parked_epoch_py", "pcc_log_emitting",
    "g_tls_pcc_py_gc_deferred_tripwire_message", "g_tls_pcc_py_gc_deferred_tripwire_file",
    "g_tls_pcc_py_gc_deferred_tripwire_line",
))


def lookup_blocks(p: str, variable: str, result: str) -> list[tuple[str, list[str]]]:
    """The blocks that replace one lookup, by name: the end of the block that
    has it, the read of the known address, the resolver, the write, and the
    beginning of what follows. ``p`` begins their names."""
    known = f"@{KNOWN}{variable}"
    return [
        ("", [
            f"  %{p}word = load i32, ptr @{WORD}, align 4\n",
            f"  %{p}alone = icmp eq i32 %{p}word, 1\n",
            f"  br i1 %{p}alone, label %{p}read, label %{p}find\n",
        ]),
        (p + "read", [
            f"  %{p}known = load ptr, ptr {known}, align 8\n",
            f"  %{p}has = icmp ne ptr %{p}known, null\n",
            f"  br i1 %{p}has, label %{p}done, label %{p}find\n",
        ]),
        (p + "find", [
            f"  %{p}found = call ptr (ptr) @{LOOKUP}(ptr @{variable})\n",
            f"  %{p}again = load i32, ptr @{WORD}, align 4\n",
            f"  %{p}still = icmp eq i32 %{p}again, 1\n",
            f"  br i1 %{p}still, label %{p}keep, label %{p}done\n",
        ]),
        (p + "keep", [
            f"  store ptr %{p}found, ptr {known}, align 8\n",
            f"  br label %{p}done\n",
        ]),
        (p + "done", [
            f"  %{result} = phi ptr [ %{p}known, %{p}read ], [ %{p}found, %{p}find ], [ %{p}found, %{p}keep ]\n",
        ]),
    ]


def _instructions(lines: list[str]) -> list[Instruction]:
    return [Instruction.from_text(line) for line in lines]


def _keep_in_function(fn: Function, variables: list[str], kept: list[str]) -> bool:
    taken = fn.defined_names()
    for block in fn.blocks:
        taken.add(block.name)
    number = 0
    blocks: list[BasicBlock] = []
    cold: list[BasicBlock] = []
    moved: dict[str, str] = {}
    for block in fn.blocks:
        name = block.name
        current = block
        rest = block.instructions
        current.instructions = []
        for inst in rest:
            names = [] if inst.opcode == "phi" else variables_named(inst, variables)
            lookup = bool(names) and is_lookup(inst)
            for variable in names:
                number += 1
                while "tls." + str(number) + ".done" in taken:
                    number += 1
                prefix = "tls." + str(number) + "."
                result = str(inst.result_name) if lookup else prefix + "address"
                if variable not in kept:
                    kept.append(variable)
                made = lookup_blocks(prefix, variable, result)
                current.instructions.extend(_instructions(made[0][1]))
                blocks.append(current)
                blocks.append(BasicBlock(made[1][0], made[1][0] + ":\n", _instructions(made[1][1])))
                cold.append(BasicBlock(made[2][0], made[2][0] + ":\n", _instructions(made[2][1])))
                cold.append(BasicBlock(made[3][0], made[3][0] + ":\n", _instructions(made[3][1])))
                current = BasicBlock(made[4][0], made[4][0] + ":\n", _instructions(made[4][1]))
                if not lookup:
                    inst.text = replace_global(inst.text, variable, "%" + result)
            if not lookup:
                current.instructions.append(inst)
        blocks.append(current)
        if current.name != name:
            moved[name] = "%" + current.name
    if not moved:
        return False
    fn.blocks = blocks + cold
    for block in fn.blocks:
        for inst in block.instructions:
            if inst.opcode == "phi":
                inst.text = replace_local_names(inst.text, moved)
    return True


def lone_tls_address_text(ir_text: str) -> tuple[str, bool]:
    """Read thread-local addresses from memory while there is one thread."""
    if not is_darwin_module(ir_text):
        return ir_text, False
    module = MutableModule.parse(ir_text)
    variables = [name for name in thread_local_names(module) if name not in SELDOM]
    kept: list[str] = []
    for fn in module.functions:
        _keep_in_function(fn, variables, kept)
    if not kept:
        return ir_text, False
    has_word = False
    for line in module.globals_:
        if line.startswith("@" + WORD + " ="):
            has_word = True
    if not has_word:
        module.globals_.append("@" + WORD + " = external global i32\n")
    for variable in kept:
        module.globals_.append("@" + KNOWN + variable + " = internal global ptr null, align 8\n")
    declared = False
    for line in module.declarations:
        if "@" + LOOKUP + "(" in line:
            declared = True
    if not declared:
        module.declarations.append("declare ptr @" + LOOKUP + "(ptr)\n")
    return module.serialize(), True
