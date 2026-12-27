"""Project the ordinary supplied-capture publication in the real FUNC ctor.

The prefix starts after the already checked successful private allocation.
It ends at the retaining store of the caller-supplied captures tuple, not
at the constructor's return or at tracking. Unknown creator/refcount slow
paths are Fault; the old destination's real null-decref entry is projected.
The retained tuple is proved only in the stable ordinary positive path.
"""
from __future__ import annotations

import ast
import copy
import hashlib
from pathlib import Path
import re
import sys

from pcc.proof import extract
from pcc.proof import extract_fixed_func_alloc as allocation
from pcc.proof import extract_lone_store
from pcc.proof import extract_root_handoff as handoff
from pcc.proof.extract_described_copy import CopyFunction, CONSTANTS as COPY_CONSTANTS, functions, typed
from pcc.proof.extract_root_transfer import normalized, expression, validate_bindings
from pcc.proof.ways import without

RUNTIME = Path(extract.RUNTIME)
OBJECTS = RUNTIME / "py_obj.py"
FUNC = RUNTIME / "py_func.py"
ABI = RUNTIME / "py_abi_constants.py"
HANDOFF_SOURCE = Path(__file__).with_name("root_handoff_source.py")
CONSTANTS = (*COPY_CONSTANTS, "PY_TYPE_TUPLE", "PY_TYPE_FUNC")
CONTROLS = ("pcc_gc_config_initialized", "pcc_gc_backend_selected",
            "pcc_diagnostics_runtime_log_fast_state", "pcc_gc_refcount_atomic")
UNKNOWN = {"pcc_gc_backend": "Int", "pcc_diagnostics_runtime_log_event_code": "Unit",
           "_py_incref_checked_tail": "Unit", "unmodeled_decref_tail": "Unit",
           "py_tuple_new": "Ptr"}


def require(ok, message):
    if not ok:
        raise ValueError("unsupported ordinary FUNC capture publication: " + message)


def statement(text):
    return normalized(ast.parse(text).body[0])


def declaration(tree, text):
    require(sum(normalized(n) == statement(text) for n in tree.body) == 1, text)


def arguments(node, names, result, exported=True):
    require([a.arg for a in node.args.args] == names and all(a.annotation is None for a in node.args.args)
            and not any((node.args.posonlyargs, node.args.kwonlyargs,
                         node.args.vararg, node.args.kwarg, node.args.defaults))
            and normalized(node.returns) == expression(result)
            and [normalized(d) for d in node.decorator_list] ==
                ([expression(f"c_abi_export({node.name!r})")] if exported else []),
            "actual signature " + node.name)


def integer_annotations(node):
    for stmt in ast.walk(node):
        if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.annotation, ast.Name) and stmt.annotation.id == "int":
            stmt.annotation = ast.Name(id="i64", ctx=ast.Load())
    return node


class CaptureFunction(CopyFunction):
    def kind(self, node, env):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            name = node.func.id
            if name in UNKNOWN:
                return UNKNOWN[name]
            if name == "load_i32":
                if any(normalized(node) == expression(f"load_i32(global_addr({word!r}),0)") for word in CONTROLS):
                    return "Int"
                if normalized(node.args[1]) == expression("PYOBJECTHEADER_TYPE_TAG_OFFSET"):
                    return "Int"
        return super().kind(node, env)

    def call(self, node, env, then):
        name = node.func.id
        if name in UNKNOWN:
            return "Fault()"
        if name == "py_decref":
            # Bypass the default abstract release rule; the real null entry
            # below is the only branch needed by the scoped retaining store.
            target, (kinds, result, fuel) = self.callee(name)
            return self.arguments(node.args, kinds, env, [],
                                  lambda texts: self.called(target, fuel, result, texts, then))
        return super().call(node, env, then)


def constant_table(tree):
    values = {}
    validate_bindings(tree, {name: ("other", name) for name in CONSTANTS})
    for name in CONSTANTS:
        rows = [n.value for n in tree.body if isinstance(n, ast.Assign) and len(n.targets) == 1
                and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name]
        require(len(rows) == 1 and isinstance(rows[0], ast.Constant)
                and type(rows[0].value) is int, "ABI " + name)
        values[name] = rows[0].value
    return values


def ctor_prefix(ctor, constants):
    """Cut at the actual ordinary capture store, before other owner/track work."""
    size, tag, flags = allocation.fixed_call(ctor, constants)
    require((size, tag, flags) == (96, constants["PY_TYPE_FUNC"], 0),
            "already proved FUNC allocation")
    before = ast.parse("""
store_ptr(fn, 16, null())
store_ptr(fn, 24, null())
store_ptr(fn, 32, null())
store_ptr(fn, 40, null())
store_ptr(fn, 48, null())
store_ptr(fn, 56, entry)
store_ptr(fn, 72, name)
store_ptr(fn, 80, null())
store_ptr(fn, 88, null())
captures = captures_tuple
made_captures: int = 0
if ptr_is_null(captures):
    captures = py_tuple_new(0)
    made_captures = 1
store_ptr(fn, 64, null())
""").body
    start = 3
    cut = start + len(before)
    require([normalized(n) for n in ctor.body[start:cut]] == [normalized(n) for n in before],
            "actual initialized constructor prefix")
    require(normalized(ctor.body[cut]) == statement("pcc_gc_store_ptr(fn, ptr_add(fn, 64), captures)"),
            "actual role-one capture store boundary")
    require(normalized(ctor.body[cut+1]) == statement("if ptr_is_null(self_obj) == 0: pcc_gc_store_ptr(fn, ptr_add(fn, 80), self_obj)")
            and normalized(ctor.body[-2]) == statement("py_gc_track(fn)"),
            "capture prefix precedes later owner/track work")
    # Keep the verified source order. The first nine straight-line stores
    # use a pure finite interpreter with exactly store/bind semantics. The
    # supplied-capture branch and its final store are a separate source cut.
    rows = []
    for stmt in ctor.body[start:start+9]:
        call = stmt.value
        require(isinstance(call, ast.Call) and normalized(call.func) == expression("store_ptr")
                and normalized(call.args[0]) == expression("fn") and type(call.args[1].value) is int,
                "ordered actual initialization store")
        expr = normalized(call.args[2])
        text = next((out for inp,out in (("null()","Null()"),("entry","entry"),("name","name"))
                     if expr == expression(inp)), None)
        require(text is not None,"actual pointer initialization value")
        rows.append((call.args[1].value,text))
    words = "Nil()"
    for offset,value in reversed(rows):
        words = f"Cons(Word({offset}, {value}), {words})"
    node = ast.parse("def func_capture_tail(fn, captures_tuple): pass").body[0]
    node.body = copy.deepcopy(ctor.body[start+9:cut]) + ast.parse("return captures").body
    return integer_annotations(node), words


def translate(objects=OBJECTS, func=FUNC, abi=ABI, handoff_source=HANDOFF_SOURCE):
    obj, fn, table = (ast.parse(Path(p).read_text()) for p in (objects, func, abi))
    expected = {n: ("pcc.unsafe", n) for n in
                ("global_addr", "load_i32", "load_ptr", "store_ptr", "ptr_eq", "ptr_is_null",
                 "is_tagged_int", "null", "atomic_load_i64", "atomic_rmw_i64")}
    expected.update({n: ("pcc.extern", n) for n in ("extern", "c_ptr", "c_int32", "c_int64", "c_void", "c_abi_export")})
    # Constants consulted by the translated actual py_incref fast path.
    used = ("PYOBJECTHEADER_FLAGS_OFFSET", "PYOBJECTHEADER_REFCOUNT_OFFSET",
            "PYOBJECTHEADER_TYPE_TAG_OFFSET", "PY_TYPE_NONE", "PY_TYPE_CONTINUATION",
            "PY_TYPE_CPY_HANDLE", "PY_TYPE_USER", "PY_TYPE_CEXT_TAG_BASE", "PY_FLAG_IMMORTAL")
    expected.update({n: ("pcc.runtime.py.py_abi_constants", n) for n in used})
    expected.update({n: ("function", n) for n in
                     ("py_incref", "py_decref", "_py_incref_checked_tail", "pcc_gc_store_ptr")})
    expected.update({n: ("other", n) for n in ("pcc_gc_backend", "pcc_diagnostics_runtime_log_event_code")})
    validate_bindings(obj, expected)
    declaration(obj, 'pcc_gc_backend = extern("pcc_gc_backend", (), c_int64)')
    declaration(obj, 'pcc_diagnostics_runtime_log_event_code = extern("pcc_diagnostics_runtime_log_event_code", (c_int32,c_int32,c_int64,c_int64,c_ptr), c_void)')
    expected_fn = {n: ("pcc.unsafe", n) for n in ("store_ptr", "ptr_add", "ptr_is_null", "null")}
    expected_fn.update({n: ("pcc.extern", n) for n in ("extern", "c_ptr", "c_int64", "c_int32", "c_void", "c_abi_export")})
    expected_fn.update({n: ("function", n) for n in ("_func_new", "py_func_new", "py_func_new_named")})
    expected_fn.update({n: ("other", n) for n in ("pcc_gc_alloc", "pcc_gc_store_ptr", "py_tuple_new", "py_decref", "py_gc_track")})
    expected_fn["PY_TYPE_FUNC"] = ("pcc.runtime.py.py_abi_constants", "PY_TYPE_FUNC")
    validate_bindings(fn, expected_fn)
    for decl in (
        'pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64,c_int32,c_int32), c_ptr)',
        'pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr,c_ptr,c_ptr), c_void)',
        'py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)',
        'py_decref = extern("py_decref", (c_ptr,), c_void)',
        'py_gc_track = extern("py_gc_track", (c_ptr,), c_void)'):
        declaration(fn, decl)
    values = constant_table(table)
    funcs, ctors = functions(obj), functions(fn)
    ctor = ctors["_func_new"]
    require([a.arg for a in ctor.args.args] == ["entry","captures_tuple","name","self_obj"]
            and not any((ctor.args.posonlyargs,ctor.args.kwonlyargs,ctor.args.vararg,ctor.args.kwarg,ctor.args.defaults)),
            "FUNC constructor arguments")
    for name, args, body in (
        ("py_func_new", ["entry","captures_tuple"], "return py_func_new_named(entry, captures_tuple, null())"),
        ("py_func_new_named", ["entry","captures_tuple","name"], "return _func_new(entry, captures_tuple, name, null())"),
    ):
        wrapper = ctors[name]
        require([a.arg for a in wrapper.args.args] == args and
                [normalized(n) for n in wrapper.body] == [statement(body)] and
                [normalized(d) for d in wrapper.decorator_list] == [expression(f"c_abi_export({name!r})")],
                "actual ordinary entry " + name)
    # The short ways of the only thread do the same: lone_store.py.
    inc = without(funcs["py_incref"], extract_lone_store.SHORT_COUNT)
    dec = without(funcs["py_decref"], extract_lone_store.SHORT_DROP)
    store = funcs["pcc_gc_store_ptr"]
    arguments(inc, ["o"], "None")
    arguments(dec, ["o"], "None")
    arguments(store, ["owner","slot","value"], "None")
    require(normalized(dec.body[0]) == statement("if ptr_is_null(o) != 0 or is_tagged_int(o) != 0: return") and
            normalized(funcs["_let_go_alone"].body[1]) == statement("if is_tagged_int(old) != 0 or ptr_is_null(old) != 0: return"),
            "actual null release entry")
    require([normalized(n) for n in store.body] == [normalized(n) for n in ast.parse("""
if ptr_is_null(slot):
    return
backend: int = 0
if load_i32(global_addr("pcc_gc_config_initialized"), 0) == 0:
    backend = pcc_gc_backend()
else:
    backend = load_i32(global_addr("pcc_gc_backend_selected"), 0)
if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
    pcc_diagnostics_runtime_log_event_code(2, 3, backend, 0, owner)
old = load_ptr(slot, 0)
if ptr_eq(old, value) != 0:
    return
py_incref(value)
store_ptr(slot, 0, value)
py_decref(old)
return
""").body], "actual ordinary retaining field store")
    fingerprints = {n.name: hashlib.sha256(normalized(n).encode()).hexdigest()
                    for n in (ctor, ctors["py_func_new"], ctors["py_func_new_named"], inc, dec, store)}
    module = extract.Module()
    module.constants = values
    # This is the allocation/handoff collector memory, not the older
    # described-copy's independent numbering of control words. The one
    # pure relaxed-RMW helper below has no global dependency.
    doc = ast.get_docstring(ast.parse(Path(handoff_source).read_text())) or ""
    mapped = re.findall(r"Global\((\d+)\) is ([^.\s]+)\.", doc)
    require([int(n) for n,_ in mapped] == list(range(22)) and len({p for _,p in mapped}) == 22 and
            dict(mapped)["16"] == "pcc_diagnostics_runtime_log_fast_state" and
            dict(mapped)["20"] == "pcc_gc_config_initialized" and dict(mapped)["21"] == "pcc_gc_backend_selected" and
            CONTROLS[-1] not in {p for _,p in mapped},
            "existing collector/allocator/root memory identity")
    for _, name in mapped:
        module.symbol(name)
    module.symbol(CONTROLS[-1])
    projected_dec = copy.deepcopy(dec)
    projected_dec.body = [copy.deepcopy(dec.body[0]), ast.parse("unmodeled_decref_tail(o)").body[0]]
    tail, words = ctor_prefix(ctor, values)
    nodes = (typed(copy.deepcopy(inc), True, "None"), projected_dec,
             integer_annotations(copy.deepcopy(store)), tail)
    for node in nodes:
        CaptureFunction(module, node).write()
    globals_text = "".join(f"\nGlobal({number}) is {name}." for name,number in module.globals.items())
    header = """\"""Actual ordinary supplied FUNC capture publication.

Generated by extract_func_capture. The real retaining field store is
projected; the ctor prefix begins after successful allocation and stops
before self/temporary-owner processing or tracking. Nonselected creator,
slow retain, nonnull old release and diagnostic paths are Fault.
Full actual source fingerprints:
""" + "\n".join(f"{name}: {value}" for name,value in fingerprints.items()) + "\n" + "\n".join(f"{name} = {value}" for name,value in values.items()) + globals_text + """
\"""
from __future__ import annotations

from pcc.proof.described_copy_source import relaxed_add_old
from pcc.proof.func_capture_words import PointerWord, Word, execute_words
from pcc.proof.memory import Bits, Count, Done, Fault, Global, Link, Memory, Null, Out, Ptr, World, bind, flags_and, flags_zero, is_null, is_tagged, item, load_i32, load_i64, load_number, load_ptr, same_ptr, store
from pcc.proof.prelude import Cons, List, Nil, Tt, Unit
from pcc.proof.runtime import Int, nonneg


"""
    return header + "\n\n".join(module.lines) + f"""

def func_initial_words(entry: Ptr, name: Ptr) -> List[PointerWord]:
    return {words}


def func_words_before_capture(w: World, m: Memory, fn: Ptr, entry: Ptr, captures_tuple: Ptr, name: Ptr) -> Out[Ptr]:
    return bind(execute_words(m,fn,func_initial_words(entry,name)),
                lambda n: lambda _: func_capture_tail(w,n,fn,captures_tuple))


def func_capture_prefix(w: World, m: Memory, fn: Ptr, entry: Ptr, captures_tuple: Ptr, name: Ptr) -> Out[Unit]:
    return bind(func_words_before_capture(w,m,fn,entry,captures_tuple,name),
                lambda m: lambda captures: pcc_gc_store_ptr(w,m,fn,item(fn,nonneg(64)),captures))
"""


if __name__ == "__main__":
    sys.stdout.write(translate())
