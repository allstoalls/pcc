"""Early exit of the loops made for a generator expression.

``any``, ``all`` and ``next`` stop at the first item that decides them. Their
generator expression becomes loops in place, and these loops share one flag:
the innermost level sets it, and each loop tests it after its body and leaves
through its ordinary end, which releases what the loop owns.
"""

from __future__ import annotations

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import Call, Name

_I1 = ir.IntType(1)


def is_generator_loop(expr) -> bool:
    """Whether ``expr`` is a generator expression that runs as loops in place."""
    return isinstance(expr, Call) and isinstance(expr.func, Name) and expr.func.ident == "_gen_comp"


def new_stop_flag(host):
    flag = host._alloca_in_entry(_I1, name=host._fresh("comp.stop"))
    host.builder.store(ir.Constant(_I1, 0), flag)
    return flag


def emit_loop_step(host, step_block, end_block) -> None:
    """End a loop body: go on with the next item, or leave when decided."""
    if host._builder_block_is_terminated():
        return
    flag = host._comprehension_stop
    if flag is None:
        host.builder.branch(step_block)
        return
    decided = host.builder.load(flag, name=host._fresh("comp.stopped"))
    host.builder.cbranch(decided, end_block, step_block)


def emit_decision(host, kind, element) -> None:
    """Test one item of ``any`` or ``all`` and set the flag if it decides."""
    truth = host._emit_condition_value(element)
    decided = host.current_function.append_basic_block(name=host._fresh(kind + ".decided"))
    after = host.current_function.append_basic_block(name=host._fresh(kind + ".next"))
    if kind == "any":
        host.builder.cbranch(truth, decided, after)
    else:
        host.builder.cbranch(truth, after, decided)
    host.builder.position_at_end(decided)
    host.builder.store(ir.Constant(_I1, 1), host._comprehension_stop)
    host.builder.branch(after)
    host.builder.position_at_end(after)
