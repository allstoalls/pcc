"""Compare how the inliner names and splices a body with what inline_names.py says of it.

``New``: ``_names_are_its_own`` refuses a body that gives a name twice or reads
one that it does not give, and the names of a clone are taken only when the
function has none of them yet. A clone puts one prefix before every name that the
body gives, so two names stay two. For a body of one block the prefix itself
stands nowhere in the function.

``body_names``: first the names that the body gives are replaced, then the
parameters by what the call passes. ``joined``: each return becomes a branch to
the continuation with an entry of its PHI, which has the name of the result; the
PHIs behind the call name the continuation. ``with_result``: for a body of one
block the returned value is put wherever the result was.

What is read and not proved: that a name is replaced wherever it stands and
nowhere else (``replace_local_names``), that the result of a call that is read
as another word is the same one (``joins_word``, ``add 0``), and which calls
agree with the definition (``_call_signature_matches``).
"""
from __future__ import annotations

import ast
from pathlib import Path

from pcc.proof.source_shape import Unsupported, body, definition, places

OPTIMIZATION = Path(__file__).resolve().parents[1] / "ir" / "optimization"
INLINE = OPTIMIZATION / "inline.py"
MUTATOR = OPTIMIZATION / "ir_mutator.py"

ITS_OWN = '''
own = set(parameters)
count = len(parameters)
for block in blocks:
    own.add(block.name)
    count += 1
    for inst in block.instructions:
        if inst.result_name:
            own.add(inst.result_name)
            count += 1
if len(own) != count:
    return False
for block in blocks:
    for inst in block.instructions:
        for name in inst.operand_names():
            if name not in own:
                return False
return True
'''

GIVEN = '''
names = []
for block in blocks:
    names.append(block.name)
    for inst in block.instructions:
        if inst.result_name:
            names.append(inst.result_name)
return names
'''

CLONE = '''
block_renames: dict[str, str] = {b.name: f"{prefix}.{b.name}" for b in blocks}
value_renames: dict[str, str] = {}
for b in blocks:
    for inst in b.instructions:
        if inst.result_name:
            value_renames[inst.result_name] = f"{prefix}.{inst.result_name}"

replacements = {old: "%" + new for old, new in value_renames.items()}
for old, new in block_renames.items():
    replacements[old] = "%" + new
cloned: list[BasicBlock] = []
for b in blocks:
    new_insts: list[Instruction] = []
    for inst in b.instructions:
        new_text = replace_local_names(inst.text, replacements)
        new_inst = Instruction(
            text=new_text,
            result_name=(
                value_renames.get(inst.result_name)
                if inst.result_name else None
            ),
            opcode=inst.opcode,
        )
        new_insts.append(new_inst)
    new_label = f"{block_renames[b.name]}:\\n"
    cloned.append(BasicBlock(
        name=block_renames[b.name],
        label_line=new_label,
        instructions=new_insts,
    ))
return cloned
'''

#: A body of several blocks goes in, from the choice of its names on.
SPLICE = '''
call_index, call, info, call_info, callee = selected
while True:
    counter += 1
    prefix = "inl.cfg." + str(counter)
    cloned = module.clone_blocks(fn, callee.blocks, prefix)
    new_names = _given_names(cloned)
    if occupied.isdisjoint(new_names):
        break
occupied.update(new_names)
continuation_name = _fresh_inline_name(prefix + ".continuation", prefix, occupied)
remap = {arg: actual for arg, actual in zip(info["args"], call_info["actuals"], strict=True)}
incoming = []
word = ""
if info["joins_word"] and call_info["kind"] == "used":
    word = _fresh_inline_name(prefix + ".word", prefix, occupied)
for clone in cloned:
    clone.instructions = [
        llvm_line(_apply_remap(cloned.text, remap)) for cloned in clone.instructions
    ]
    term = clone.terminator
    if term.opcode == "ret":
        clone.instructions.pop()
        if info["return_type"] != "void":
            value = term.text.strip().split(None, 2)[2]
            if word:
                if value == "null":
                    value = "0"
                else:
                    exit_word = _fresh_inline_name(prefix + ".word", prefix, occupied)
                    clone.instructions.append(llvm_line("  %" + exit_word + " = ptrtoint ptr " + value + " to i64\\n"))
                    value = "%" + exit_word
            incoming.append("[ " + value + ", %" + clone.name + " ]")
        clone.instructions.append(llvm_line("  br label %" + continuation_name + "\\n"))
tail = list(block.instructions[call_index + 1:])
if word:
    tail.insert(0, llvm_line("  %" + call.result_name + " = inttoptr i64 %" + word + " to ptr\\n"))
    tail.insert(0, llvm_line("  %" + word + " = phi i64 " + ", ".join(incoming) + "\\n"))
elif call_info["kind"] == "used":
    tail.insert(0, llvm_line("  %" + call.result_name + " = phi "
        + info["return_type"] + " " + ", ".join(incoming) + "\\n"))
continuation = BasicBlock(continuation_name, continuation_name + ":\\n", tail)
affected_phis = phi_users.pop(block.name, [])
for inst in affected_phis:
    inst.text = replace_local_names(
        inst.text, {block.name: "%" + continuation_name}
    )
if affected_phis:
    phi_users[continuation_name] = affected_phis
block.instructions = list(block.instructions[:call_index]) + [
    llvm_line("  br label %" + cloned[0].name + "\\n")
]
fn.blocks[block_index + 1:block_index + 1] = cloned + [continuation]
block_index += len(cloned) + 1
changed = True
'''

#: A body of one block, from the choice of its names on. ``remap`` is ``body_names``.
ALONE = '''
counter += 1
prefix = f"inl{counter}"
while "%" + prefix + "." in fn_text:
    counter += 1
    prefix = f"inl{counter}"
indent = m.group("indent")
remap: dict[str, str] = {
    arg_name: val for arg_name, val in zip(info["args"], actuals)
}
for body_line in info["body"]:
    defn = re.match(r"^%([\\w.$-]+)\\s*=", body_line)
    if defn:
        remap[defn.group(1)] = f"%{prefix}.{defn.group(1)}"

emitted: list[str] = []
for body_line in info["body"]:
    new_line = _apply_remap(body_line, remap)
    emitted.append(f"{indent}{new_line}\\n")

if not is_void_call and not is_bare_call:
    ret_val = info["ret_val"].strip()
    ret_rewritten = _apply_remap_token(ret_val, remap)
    type_m = _CALL_RETURN_TYPE_RE.search(stripped)
    if not type_m:
        continue
    ret_ty = type_m.group("ret").strip()
    if ret_ty in _PASSTHROUGH_RET_TYPES:
        value_replacements[m.group("res")] = ret_rewritten
    else:
        emitted.append(
            f"{indent}%{m.group('res')} = "
            f"add {ret_ty} 0, {ret_rewritten}\\n"
        )
out.extend(emitted)
inlined_any = True
break
'''

RESOLVED = '''
final: dict[str, str] = {}
for name in replacements:
    value = "%" + name
    steps = 0
    while value[:1] == "%" and value[1:] in replacements:
        value = replacements[value[1:]]
        steps += 1
        if steps > len(replacements):
            value = "undef"
    final[name] = value
return final
'''

#: Every line of the function is read through what stands for the results.
REPLACED = '''
return _apply_value_replacements("".join(out), _resolved(value_replacements)), counter
'''

#: No body comes in without its names having been looked at.
ASKED = '''
if not ok_args or not _names_are_its_own(blocks, arg_names):
    continue
'''


def _holds(nodes, text, what):
    """The statements are there one after the other, once, in one list of statements."""
    wanted = [ast.dump(node) for node in ast.parse(text).body]
    found = 0
    for node in nodes:
        for field in ("body", "orelse"):
            rows = getattr(node, field, None)
            rows = [ast.dump(one) for one in rows] if isinstance(rows, list) else []
            found += sum(rows[at:at + len(wanted)] == wanted for at in range(len(rows)))
    if found != 1:
        raise Unsupported(f"{what}: {found} times instead of once")


def validate(inline=INLINE, mutator=MUTATOR):
    """Refuse an inliner that names or splices a body in another way."""
    tree = ast.parse(Path(inline).read_text("utf-8"))
    for name, text in (("_names_are_its_own", ITS_OWN), ("_given_names", GIVEN), ("_resolved", RESOLVED)):
        places(body(definition(tree, name)), text, name)
    places(body(definition(ast.parse(Path(mutator).read_text("utf-8")), "MutableModule", "clone_blocks")), CLONE, "clone_blocks")
    _holds(ast.walk(definition(tree, "_inline_multiblock_call_sites")), SPLICE, "the splice of a body of several blocks")
    alone = definition(tree, "_inline_calls_in_function")
    _holds(ast.walk(alone), ALONE, "the splice of a body of one block")
    places(alone.body[-1:], REPLACED, "the end of _inline_calls_in_function")
    _holds(ast.walk(definition(tree, "inline_module")), ASKED, "the question for the names of a body")
