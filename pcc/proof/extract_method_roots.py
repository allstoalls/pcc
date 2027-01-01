"""Read how a method is loaded and called with the operands of the call in roots.

``python -m pcc.proof.extract_method_roots`` reads ``py_load_method_roots`` of
``py_class.py`` and ``_call_with_class_of_root`` of ``py_class_create.py`` and
prints ``pcc/proof/method_roots_source.py``. A test repeats this. ``ways.py``
goes through the functions; the tables below belong to what is trusted.

Known here: ``pcc_class_method_alone`` and ``pcc_class_wrapped_method_alone``
have what ``attr_site.py`` says and change nothing but ``first_out``;
``py_func_try_vector_call_method_roots`` and ``py_func_try_vector_call_named_roots``
have called nothing where they leave 0 in ``handled``; the two roots of the call are not the same one unless the load said
so, which ``same`` asks.
"""
from __future__ import annotations

import sys

from pcc.proof.ways import RUNTIME, Ways, events, functions_of, written

FILES = ("py_class.py", "py_class_create.py")
EVENTS = (
    ("HoldMethod", "The call has a reference to the function of the class."),
    ("HoldFunction", "It has one to the function in the wrapper."),
    ("Load", "``py_obj_load_method_at``: a callable, and in ``first_out`` the receiver or NULL."),
    ("FirstIsReceiver", "The root of the receiver has the first operand."),
    ("FirstIsResult", "The root of the result has it."),
    ("TakeClass", "That root, empty until now, has one more reference to the class."),
    ("Refuse", "An error, before anything else."),
    ("Try", "The vector call of the function with the class and the arguments."),
    ("TryNamed", "That of the function with the class, the arguments and the keywords."),
    ("PutResult", "The result stands over the class in the root of the result."),
    ("DropClass", "The reference that stood there is let go of."),
    ("ClearResult", "The root of the result lets go of what it has and the exception stays."),
    ("OpenHeld", "An empty root of this function is registered."),
    ("PutHeld", "The word of the class stands there too."),
    ("EmptyResult", "NULL stands in the root of the result; nothing is let go of."),
    ("CallHeld", "The ordinary call, with the class in the other root and that of the result empty."),
    ("CallHeldNamed", "The ordinary call with keywords, with the same two roots."),
    ("ClearHeld", "The other root lets go of what it has and the exception stays."),
    ("CloseHeld", "It is no root any more."),
)
QUESTIONS = ("method", "counted", "wrapped", "of_class", "bound", "same", "named", "pending", "handled", "raised")


def translate(root=RUNTIME):
    functions = functions_of(root, *FILES[:1]) | functions_of(root, *FILES[1:])
    load = Ways(functions, {
        "ptr_is_null(method)": "(not method)", "pcc_gc_retain_alone(method)": ("counted", "HoldMethod()"),
        "ptr_is_null(function)": "(not wrapped)", "ptr_is_null(cls)": "(not of_class)", "ptr_is_null(load_ptr(first_out, 0))": "(not bound)",
    }, {
        "store_ptr(first_out, 0, receiver_slot)": "FirstIsReceiver()", "pcc_gc_store_root(class_root, cls)": "TakeClass()",
        "store_ptr(first_out, 0, class_root)": "FirstIsResult()", "py_incref(function)": "HoldFunction()",
        "found = py_obj_load_method_at(o, name, first_out, site)": "Load()",
    }, quiet=(
        "o = load_ptr(receiver_slot, 0)", "method = pcc_class_method_alone(o, name, site)",
        "function = pcc_class_wrapped_method_alone(o, name, site, first_out)", "cls = load_ptr(first_out, 0)",
    ))
    refused = "return i64(_special_error(cstr('invalid borrowed vector call roots')))"
    call = Ways(functions, {
        "ptr_eq(class_root, result_slot)": "same", "counts > 255": "named", "py_err_occurred()": "pending", "load_i64(handled, 0)": "handled", "ptr_is_null(result)": "raised",
    }, {
        "result = py_func_try_vector_call_method_roots(load_ptr(callable_slot, 0), cls, sources, counts, handled)": "Try()",
        "result = py_func_try_vector_call_named_roots(load_ptr(callable_slot, 0), cls, sources, counts, handled)": "TryNamed()",
        "py_cleanup_one_root_preserving_exception(result_slot)": "ClearResult()", "store_ptr(result_slot, 0, result)": "PutResult()",
        "py_decref(cls)": "DropClass()", "pcc_gc_frame_enter(global_addr('pcc_class_of_call_map'), held)": "OpenHeld()",
        "store_ptr(held, 0, cls)": "PutHeld()", "store_ptr(result_slot, 0, null())": "EmptyResult()",
        "status = py_obj_call_vector_borrowed_roots(callable_slot, held, sources, counts, result_slot, 1)": "CallHeld()",
        "status: i64 = py_obj_call_keywords_borrowed_roots(callable_slot, held, sources, counts, result_slot)": "CallHeldNamed()",
        "py_cleanup_one_root_preserving_exception(held)": "ClearHeld()", "pcc_gc_frame_leave(held)": "CloseHeld()",
    }, quiet=(
        "cls = load_ptr(class_root, 0)", "handled = stack_alloc(8)", "published: i64 = i64(pcc_gc_publish_owned_root(result_slot))",
        "held = stack_alloc(C_POINTER_SIZE)", "store_ptr(held, 0, null())",
    ), stops={refused: (-1, "Refuse()")})
    text = HEAD + events(EVENTS)
    text += written("load", "``py_load_method_roots``.", load.write(
        "py_load_method_roots", {"method": "True", "function": "True", "found": "True"}), QUESTIONS)
    text += written("call", "``_call_with_class_of_root``. Yes: its status is that of a call.", call.write(
        "_call_with_class_of_root", {"-1": "False", "i64(-1)": "True", "published": "True", "status": "True"}), QUESTIONS)
    load.nothing_left()
    call.nothing_left()
    return text


HEAD = '''"""How a method is loaded and called with the operands of the call in roots, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_method_roots``. Do not edit: change the
runtime and write it again. A function answers with the list of what it did. The
questions of the load: ``method``: the class has a function there and the instance
nothing of that name; ``counted``: it has one more reference; ``wrapped``: the class
has a classmethod or a staticmethod there, and the instance nothing; ``of_class``: it
is a classmethod; ``bound``: the load found a function to call with the receiver.
Those of the call: ``same``: the first operand stands in the root of the result;
``named``: the call has keywords; ``pending``: an exception is set; ``handled``: the vector call ran the function;
``raised``: it has no result.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data
'''

if __name__ == "__main__":
    sys.stdout.write(translate())
