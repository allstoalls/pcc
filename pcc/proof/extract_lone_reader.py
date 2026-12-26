"""Read what a reader of a field counts, with the owner's lock and without it.

``python -m pcc.proof.extract_lone_reader`` reads ``pcc_gc_retain_alone`` and
``_py_incref_prepare`` of ``py_obj.py`` and prints
``pcc/proof/lone_reader_source.py``. A test repeats this.

This translator is trusted. It knows the conditions and statements below by
their text and refuses any other. ``pcc_gc_counts_alone`` asks for the one
thread, and the gate that both functions stand behind is ``_gc0_owner_fast_path``: no provenance probe, no PCC_DEBUG_RUNTIME and no log.
"""
from __future__ import annotations

import ast
import os
import sys

RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")
SOURCE = "py_obj.py"
CONSTANTS = "py_abi_constants.py"
GATE = "pcc_gc_counts_alone() == 0"
ALONE_BODY = "return load_i32(global_addr('pcc_sole_thread'), 0) == 1 and _gc0_owner_fast_path() != 0"
GATE_BODY = (
    "return load_i32(global_addr('pcc_gc_refcount_atomic'), 0) != 0"
    " and load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) == 0"
    " and (load_i32(global_addr('pcc_debug_runtime_enabled_cache'), 0) == 0)"
)
#: What each condition says of an object behind the gate.
ATOMS = {
    "ptr_is_null(o) != 0": "False",
    "is_tagged_int(o) != 0": "False",
    "_refcount_provenance_probe_enabled() != 0": "False",
    "_debug_refuses_unmanaged(o, prepared) != 0": "False",
    "_pcc_debug_runtime_enabled() != 0": "False",
    "not _ptr_can_have_header(o)": "False",
    "pcc_capi_is_cext_type_tag(tag) == 0": "foreign",
    "flags & PY_FLAG_GC_TRACKED == 0": "untracked",
    "_untracked_task_object_is_known(o, backend) == 0": "unknown",
    "flags & PY_FLAG_IMMORTAL != 0": "immortal",
    "load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL != 0": "immortal",
    "load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET) < 0": "freed",
    "count < 0": "freed",
}
ALONE_COUNTS = "store_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, count + 1)"
PREPARE_COUNTS = "new_rc: int = pcc_refcount_incref(o)"
#: No calls into the runtime between a successful gate and an unlocked retain.
ALONE_READS = {
    "tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)",
    "count: int = load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET)",
}
QUIET = {
    "_py_refcount_prepared_reset(prepared, o)", "backend: int = 0", "tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)",
    "flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)", "store_ptr(prepared, 0, o)", "store_i64(prepared, 8, tag)",
    "store_i64(prepared, 16, flags)", "store_i64(prepared, 24, backend)", "store_i64(prepared, 48, 1)",
    "store_i64(prepared, 32, new_rc)", "store_i64(prepared, 40, 1)", "_note_unmanaged_refcount_op(1)", "backend = pcc_gc_backend()",
    "backend = load_i32(global_addr('pcc_gc_backend_selected'), 0)",
}
CONFIGURED = "if load_i32(global_addr('pcc_gc_config_initialized'), 0) == 0:"


#: Conditions that the gate makes false.
NEVER = {"False", "(False and False)"}


class Unsupported(Exception):
    pass


def module(root, name):
    with open(os.path.join(root, name), encoding="utf-8") as handle:
        return ast.parse(handle.read(), name)


def condition(node, numbers):
    text = ast.unparse(node)
    if text in ATOMS:
        return ATOMS[text]
    if isinstance(node, ast.BoolOp):
        word = " and " if isinstance(node.op, ast.And) else " or "
        return "(" + word.join(condition(value, numbers) for value in node.values) + ")"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return f"(not {condition(node.operand, numbers)})"
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and ast.unparse(node.left) == "tag":
        number = numbers[ast.unparse(node.comparators[0])]
        sign = {ast.Lt: "<", ast.Gt: ">", ast.LtE: "<=", ast.GtE: ">=", ast.Eq: "=="}[type(node.ops[0])]
        # The checker has < and ==.
        return {"<": f"(tag < {number})", ">": f"({number} < tag)", "<=": f"(tag < {number + 1})",
                ">=": f"(not (tag < {number}))", "==": f"(tag == {number})"}[sign]
    raise Unsupported(text)


def asked(text, questions):
    """A question about the tag as a call of a function of its own."""
    if "tag" not in text:
        return text
    name, wanted = QUESTIONS[len(questions)]
    questions.append(f"\n\ndef {name}({', '.join(f'{one}: {kind}' for one, kind in wanted)}) -> Bool:\n    return {text}\n")
    return f"{name}({', '.join(one for one, _ in wanted)})"


def ends(body):
    return isinstance(body[-1], ast.Return)


def outcome(body, numbers, counts, questions, done=False):
    """The rest of a function as a checked expression: what it returns, and whether it counted."""
    branches = []
    for statement in body:
        text = ast.unparse(statement)
        if text == counts:
            if done:
                raise Unsupported(text)
            done = True
        elif isinstance(statement, ast.Return):
            # Callers test nonzero. A different integer or a call is not
            # the refusal represented by False in the model.
            if counts == ALONE_COUNTS:
                if text not in ("return 0", "return 1"):
                    raise Unsupported(text)
            elif statement.value is not None:
                raise Unsupported(text)
            return "".join(branches) + f"Both({text == 'return 1'}, {done})"
        elif counts == PREPARE_COUNTS and isinstance(statement, ast.If) and text.startswith(CONFIGURED):
            if any(ast.unparse(line) not in QUIET for line in statement.body + statement.orelse):
                raise Unsupported(text)
        elif isinstance(statement, ast.If) and not statement.orelse and condition(statement.test, numbers) in NEVER:
            pass
        elif isinstance(statement, ast.If) and not statement.orelse and ends(statement.body):
            taken = asked(condition(statement.test, numbers), questions)
            branches.append(f"{outcome(statement.body, numbers, counts, questions, done)} if {taken} else ")
        elif text not in (ALONE_READS if counts == ALONE_COUNTS else QUIET):
            raise Unsupported(text)
    if counts == ALONE_COUNTS:
        raise Unsupported("retain must return a decision")
    return "".join(branches) + f"Both(False, {done})"


def statements(function):
    """Only a real docstring may precede the statements we model."""
    return function.body[1:] if ast.get_docstring(function) is not None else function.body


def translate(root=RUNTIME):
    numbers = {}
    for item in module(root, CONSTANTS).body:
        if isinstance(item, ast.Assign) and isinstance(item.value, ast.Constant) and isinstance(item.value.value, int):
            numbers[item.targets[0].id] = item.value.value
    functions = {item.name: item for item in module(root, SOURCE).body if isinstance(item, ast.FunctionDef)}
    for name, body in (("_gc0_owner_fast_path", GATE_BODY), ("pcc_gc_counts_alone", ALONE_BODY)):
        if [ast.unparse(stmt) for stmt in statements(functions[name])] != [body]:
            raise Unsupported(name)
    alone = statements(functions["pcc_gc_retain_alone"])
    if not alone or ast.unparse(alone[0]) != f"if {GATE}:\n    return 0":
        raise Unsupported("pcc_gc_retain_alone")
    parts, questions = [], []
    for name, text, body, counts in (
        ("alone", "``pcc_gc_retain_alone`` behind its gate: whether it answers 1, and whether it counted.", alone[1:], ALONE_COUNTS),
        ("prepared", "``_py_incref_prepare``. It answers nothing; the second is whether it counted.",
         functions["_py_incref_prepare"].body, PREPARE_COUNTS),
    ):
        parts.append(f'\n\ndef {name}({PARAMETERS}) -> And[Bool, Bool]:\n    """{text}"""\n')
        parts.append(f"    return {outcome(body, numbers, counts, questions)}\n")
    return HEADER + "".join(questions + parts)


#: The questions about the tag, in the order in which the two functions ask them.
QUESTIONS = (
    ("not_admitted", (("tag", "Nat"),)),
    ("refused", (("tag", "Nat"), ("foreign", "Bool"))),
    ("unknown_task", (("tag", "Nat"), ("untracked", "Bool"), ("unknown", "Bool"))),
)
PARAMETERS = "tag: Nat, immortal: Bool, freed: Bool, foreign: Bool, untracked: Bool, unknown: Bool"
HEADER = '''"""What a reader of a field counts, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_lone_reader``. Do not edit: change the
runtime and write it again. ``tag`` is an object's type tag. ``foreign`` says
that no extension registered it, ``untracked`` and ``unknown`` what the runtime
asks of a task object.
"""
from __future__ import annotations

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Nat
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
