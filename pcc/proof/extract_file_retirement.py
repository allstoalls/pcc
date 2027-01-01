"""Read how a file is closed when nothing refers to it any more.

``python -m pcc.proof.extract_file_retirement`` reads the finalizer and the
deallocator of a file, what the dispatch of finalizers and the collector do
with one, and prints ``pcc/proof/file_retirement_source.py``. A test repeats
this. ``ways.py`` goes through the functions; the tables below belong to what
is trusted.

This is the inactive sequential retirement projection; an admitted I/O
borrow and deferred close are proved by a separate active-operation cut.
Known here: the object is a file that ``open``, ``fdopen`` or a layer of one
made. The standard streams are none of these: they last for the whole run,
and are neither registered nor freed. The collector holds what it finalizes.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.ways import RUNTIME, Unsupported, Ways, events, functions_of, loop, statements, written

FILE, LAYERS = "py_file.py", "py_file_layers.py"
FINALIZER, DEALLOC, COLLECTOR = "py_dunder.py", "py_obj_dealloc.py", "freestanding_gc_cycle_collector.py"
#: The questions, in the order in which a function takes them.
QUESTIONS = ("finalized", "other", "library", "detached", "closed", "lower", "stream")
#: The object is registered when all its words are written: the last statements of the two functions that make one.
MADE = {
    FILE: ("_file_open_body", "py_gc_track(out)", """
py_gc_track(out)
if descriptor_mode != 0:
    return 0
return _file_adopt(slots, _FILE_RESULT)
"""),
    # The provisional allocation is closed and names no stream.
    LAYERS: ("_new_lower", "py_gc_track(out)", """
store_ptr(out, _STREAM, null())
store_i32(out, _CLOSED, 1)
if standard == 0:
    py_gc_track(out)
return out
"""),
}
#: The words that the questions are about.
CONSTANTS = {
    FILE: {"_FILE_DETACHED": 1048576, "_FILE_LIBRARY_TEXT": 8388608, "_FILE_LOWER": 56, "_FILE_DICT": 64, "_FILE_OPENED": 48, "_FILE_IO_ACTIVE": 80, "_FILE_IO_CLOSE_PENDING": 84, "_FILE_GC_CLOSE": 2, "_FILE_LINKED_PENDING": 2, "_FILE_LINKED_CLOSING": 3},
    LAYERS: {"_STREAM": 16, "_CLOSED": 24, "_METADATA": 32, "_DETACHED": 1048576, "_LIBRARY_TEXT": 8388608, "_LOWER": 56, "_DICT": 64},
    "py_abi_constants.py": {"PYOBJECTHEADER_FLAGS_OFFSET": 12, "PY_FLAG_FINALIZED": 4, "PY_FLAG_GC_DEALLOCATING": 524288},
}


def pending(name):
    """The questions of ``py_file_finalize_pending`` about the object that a caller names so."""
    return {
        f"load_i32({name}, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_FINALIZED": "finalized",
        f"load_i32({name}, 24)": "closed", f"load_i64({name}, 32) & _FILE_DETACHED": "detached",
    }


def parts(functions):
    """(name, about, its function, results, the ways, a body that is not the whole one)"""
    asked = Ways(functions, pending("file"), {})
    yield "pending", "``py_file_finalize_pending``.", "py_file_finalize_pending", {"0": "False", "1": "True"}, asked, None

    finalize = Ways(functions, pending("file"), {
        "atomic_rmw_i32('or', file, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_FINALIZED, 'acq_rel')": "Mark()",
        "py_tls_exc_swap_slot(pending)": "Swap()", "_file_close(file, _FILE_GC_CLOSE)": "Close()",
        "py_err_report_unraisable(cstr('Exception ignored while finalizing file'), file)": "Report()",
    }, quiet=(
        "atomic_rmw_i64('add', global_addr('pcc_gc_user_finalizer_runs'), 0, 1, 'relaxed')",
        "pending = stack_alloc(_FILE_BYTES)", "store_ptr(pending, 0, null())",
    ), into=("py_file_finalize_pending",))
    yield "finalize", "``py_file_finalize``.", "py_file_finalize", {"None": "True"}, finalize, None

    close = Ways(functions, {
        "ptr_is_null(file)": False, "report": True, "_type_of(file) != PY_TYPE_FILE": "other",
        "foreign": "library", "load_i64(file, 32) & _FILE_DETACHED": "detached",
        "load_i32(file, 24)": "closed",
        "report == _FILE_GC_CLOSE": True,
        "mode == _FILE_LINKED_PENDING or (mode == _FILE_LINKED_CLOSING and load_i64(file, _FILE_IO_CLOSE_OWNER) != identity)": False,
        "mode != _FILE_LINKED_CLOSING": True,
        "report == _FILE_GC_CLOSE and load_i32(file, _FILE_IO_ACTIVE) != 0": False,
        "ptr_is_null(lower)": "(not lower)", "ptr_is_null(fp)": "(not stream)",
        "standard == 0": True, "standard != 0": False,
    }, {
        "py_decref(_file_foreign_call(file, cstr('close'), 0, null(), null()))": "CloseOther()",
        "py_decref(_file_foreign_call(lower, cstr('_native_gc_close'), 0, null(), null()))": "CloseOther()",
        "_file_detached_error(file)": "SayDetached()", "store_i32(file, 24, 1)": "Shut()",
        "store_ptr(file, 16, null())": "DropStream()", "_file_close(lower, report)": "CloseLower()",
        "_stream_flush(fp)": "Flush()", "if fclose(fp) != 0 and report != 0:\n    _file_write_failed()": "CloseStream()",
    }, quiet=(
        "_file_clear_decoder(file)", "fp = load_ptr(file, 16)", "lower = _file_lower(file)", "pcc_errno_set(0)",
        "pcc_py_gc_minor_graph_lock()", "pcc_py_gc_minor_graph_unlock()",
        "identity: int = _file_io_owner()", "mode: int = load_i32(file, _FILE_IO_CLOSE_PENDING)",
        "store_i32(file, _FILE_IO_CLOSE_PENDING, 0)",
        "py_incref(lower)", "py_decref(lower)", "standard: int = _file_std_fd_plus1(file)",
        "foreign: int = _file_foreign(file)",
    ))
    yield "close_file", "``_file_close``, which the finalizer asks to report.", "_file_close", {"None": "True"}, close, None

    dealloc = Ways(functions, pending("o"), {
        "store_i32(o, PYOBJECTHEADER_FLAGS_OFFSET, load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & ~PY_FLAG_GC_DEALLOCATING)": "Alive()",
        "pcc_refcount_incref(o)": "One()", "py_file_finalize(o)": "Finalize()",
        "if pcc_refcount_decref(o) != 0:\n    pcc_runtime_tripwire_fail(cstr('py_dealloc_file: closing a dead file gave it an owner'), "
        "cstr('pcc/runtime/py/py_obj_dealloc.py'), 699)": "Zero()",
        "store_i32(o, PYOBJECTHEADER_FLAGS_OFFSET, load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) | PY_FLAG_GC_DEALLOCATING)": "Dying()",
        "free(load_ptr(o, 48))": "FreeTexts()", "py_decref(pcc_gc_load_ptr(o, ptr_add(o, 56)))": "ReleaseLower()",
        "py_decref(pcc_gc_load_ptr(o, ptr_add(o, 64)))": "ReleaseDict()",
        "py_decref(pcc_gc_load_ptr(o, ptr_add(o, 72)))": "ReleaseLinked()", "pcc_gc_free_object_memory(o)": "Free()",
    }, into=("py_file_finalize_pending",))
    yield "dealloc", "``py_dealloc_file``.", "py_dealloc_file", {"None": "True"}, dealloc, None

    known = {
        "ptr_is_null(o)": False, "is_tagged_int(o)": False, "tag == PY_TYPE_GEN": False, "tag == PY_TYPE_COROUTINE": False,
        "tag == PY_TYPE_FILE": True,
    }
    quiet = ("tag: int = load_i32(o, 8)",)
    asks = Ways(functions, {**known, **pending("o")}, {}, quiet=quiet, into=("py_file_finalize_pending",))
    yield "collector_asks", "``py_user_del_pending`` for a file.", "py_user_del_pending", {"0": "False", "1": "True"}, asks, None
    dispatch = Ways(functions, known, {"py_file_finalize(o)": "Finalize()"}, quiet=quiet)
    yield "dispatch", "``py_user_del_dispatch`` for a file.", "py_user_del_dispatch", {"None": "True"}, dispatch, None

    round_ = Ways(functions, {
        "ptr_is_null(obj)": False, "is_tagged_int(obj)": False, "pcc_capi_is_cext_type_tag(tag)": False,
        "tag == abi_constant('object.type.instance')": False, "tag == abi_constant('object.type.gen')": False,
        "tag == abi_constant('object.type.file')": True,
        # The hold of the batch.
        "load_i64(obj, 0)": True, "flags_before & 4": "finalized", "load_i32(obj, 12) & 4": True,
    }, {"py_user_del_dispatch(obj)": "Dispatch()"}, quiet=(
        "record = ptr_add(records, i * _CALLBACK_RECORD_BYTES)", "obj = load_ptr(record, _CALLBACK_OBJECT)",
        "tag: i64 = load_i32(obj, 8)", "flags_before: i64 = load_i32(obj, 12)", "finalized = 1", "i = i + 1",
    ))
    yield ("finalize_round", "What ``_maybe_finalize_unreachable`` does with a file of its batch.", "_maybe_finalize_unreachable",
           {"None": "True"}, round_, loop(functions["_maybe_finalize_unreachable"]))

    dispose = Ways(functions, before(functions["_dealloc_unreachable"]), {"py_dealloc_file(obj)": "Dealloc()"},
                   quiet=("tag: i64 = load_i32(obj, 8)",))
    yield "dispose", "``_dealloc_unreachable`` for a file.", "_dealloc_unreachable", {"None": "True"}, dispose, None


def before(function):
    """What a file answers to the questions of a chain of types, up to its own."""
    wanted = "tag == abi_constant('object.type.file')"
    # Only follow the outer type dispatch, not comparisons inside the
    # rejected resource-specific branches. A file never runs those bodies.
    choices = [node for node in function.body if isinstance(node, ast.If)]
    if len(choices) != 1:
        raise Unsupported(f"{function.name}: the types before a file")
    case = choices[0]
    types = []
    while isinstance(case, ast.If):
        test = ast.unparse(case.test)
        if test == wanted:
            return dict.fromkeys(types, False) | {wanted: True}
        if not test.startswith("tag == abi_constant('object.type.") or len(case.orelse) != 1:
            break
        types.append(test)
        case = case.orelse[0]
    raise Unsupported(f"{function.name}: the types before a file")


def check(root):
    """The offsets of the words, and that a file is registered once, last of all."""
    for file, wanted in CONSTANTS.items():
        with open(f"{root}/{file}", encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), file)
        found = [(target.id, node.value) for node in tree.body if isinstance(node, ast.Assign)
                 for target in node.targets if isinstance(target, ast.Name) and target.id in wanted]
        if sorted(name for name, _ in found) != sorted(wanted) or any(ast.literal_eval(value) != wanted[name] for name, value in found):
            raise Unsupported(f"{file}: the words of a file")
    for file, (name, call, last) in MADE.items():
        function = functions_of(root, file)[name]
        last = [ast.unparse(node) for node in ast.parse(last).body]
        if ([ast.unparse(node) for node in statements(function)[-len(last):]] != last
                or [ast.unparse(node) for node in ast.walk(function) if isinstance(node, ast.Call)].count(call) != 1):
            raise Unsupported(f"{name}: registers a file that is not complete")
    # Successful publication (not provisional allocation) reads the current
    # parent state while the graph lease is held. This is the sequential
    # layer event used by the existing retirement theorem.
    publish = functions_of(root, LAYERS)["pcc_file_layer"]
    guards = [n for n in ast.walk(publish) if isinstance(n, ast.If)
              and ast.unparse(n.test) == "ptr_is_null(lower) != 0"]
    prefix = [ast.unparse(n) for n in ast.parse("""
store_ptr(made, _STREAM, load_ptr(file, _STREAM))
store_i32(made, _CLOSED, load_i32(file, _CLOSED))
""").body]
    if len(guards) != 1 or [ast.unparse(n) for n in guards[0].body[:2]] != prefix:
        raise Unsupported("successful lower publication does not take current parent state")


def translate(root=RUNTIME):
    check(root)
    functions = {}
    for file in (COLLECTOR, FINALIZER, DEALLOC, FILE):
        functions.update(functions_of(root, file))
    text = HEADER
    for title, about, name, results, ways, body in parts(functions):
        text += written(title, about, ways.write(name, results, body), QUESTIONS)
        ways.nothing_left()
    return text + NEW_LOWER


HEADER = '''"""How a file is closed when nothing refers to it, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_file_retirement``. Do not edit: change
the runtime and write it again. A function answers its result, or True where
it has none, with the list of what it does. The questions:

``finalized``: the header says that the finalizer has run; ``other``: the
object is no file of the runtime; ``library``: another object does the work of
the file; ``detached``: the file has given its lower file away; ``closed``: its
own word says so; ``lower``: there is a file below; ``stream``: it names a C stream.

This projection is for inactive retirement; linked reservation and active
operation exclusion have separate proofs. Left out: the decoder that a
closed file frees, the count of finalizers that
ran, and that the exception's place starts empty.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data
''' + events((
    ("Mark", "The header says that the finalizer has run."), ("Swap", "The exception on its way and the kept one change places."),
    ("Close", "``_file_close`` with a report."), ("Report", "An exception goes to sys.unraisablehook and is gone."),
    ("CloseOther", "The ``close`` of the object that does the work."), ("SayDetached", "ValueError."),
    ("Shut", "The file's word says that it is closed."), ("DropStream", "The file names no stream any more."),
    ("CloseLower", "``_file_close`` of the file below."), ("Flush", "What is written goes out."), ("CloseStream", "``fclose``."),
    ("Alive", "The header does not say that the object is being freed."), ("One", "The count goes up."),
    ("Finalize", "``py_file_finalize``."), ("Zero", "The count goes down, or the process stops if that is not to 0."),
    ("Dying", "The header says that the object is being freed."), ("FreeTexts", "The texts that open was given are freed."),
    ("ReleaseLower", "The reference to the file below is given back."), ("ReleaseDict", "That to the attributes is."),
    ("ReleaseLinked", "The pending linked wrapper owner is given back."),
    ("Free", "The memory of the object is freed."), ("Dispatch", "``py_user_del_dispatch``."), ("Dealloc", "``py_dealloc_file``."),
))

NEW_LOWER = '''

def new_lower(closed: Bool, stream: Bool) -> And[Bool, Bool]:
    """Whether the successfully promoted lower layer is closed and names the stream, from the current parent state."""
    return Both(closed, stream)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
