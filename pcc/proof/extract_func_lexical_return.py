"""Source cut of the ordinary FUNC constructor's lexical return control.

The tracking call is an explicit action parameter. This extractor does not
translate or prove its implementation, or admit nonselected owner paths.
"""
from __future__ import annotations

import ast
import copy
import hashlib
from pathlib import Path
import sys

from pcc.proof import extract, extract_func_capture as capture


CAPTURE_SOURCE = Path(capture.__file__).with_name("func_capture_source.py")


def require(ok, message):
    if not ok:
        raise ValueError("unsupported ordinary FUNC lexical return: " + message)


def project_suffix(ctor):
    # The preceding allocator/entry guards and actual capture prefix also
    # have their existing source extractor checks. Here enforce their
    # lexical placement, plus precisely the actual remaining statements.
    expected_start = ast.parse("""
if ptr_is_null(entry): return null()
fn = pcc_gc_alloc(96, PY_TYPE_FUNC, 0)
if ptr_is_null(fn): return null()
""").body
    require([capture.normalized(n) for n in ctor.body[:3]] ==
            [capture.normalized(n) for n in expected_start], "actual entry/allocation guards")
    marks = [i for i, stmt in enumerate(ctor.body) if capture.normalized(stmt) ==
             capture.statement("pcc_gc_store_ptr(fn, ptr_add(fn, 64), captures)")]
    require(len(marks) == 1, "selected retaining-store cut")
    suffix = ctor.body[marks[0] + 1:]
    expected = ast.parse("""
if ptr_is_null(self_obj) == 0:
    pcc_gc_store_ptr(fn, ptr_add(fn, 80), self_obj)
if made_captures != 0:
    py_decref(captures)
py_gc_track(fn)
return fn
""").body
    require([capture.normalized(n) for n in suffix] ==
            [capture.normalized(n) for n in expected],
            "actual self/temporary guard, tracking call and return order")
    node = ast.parse("def func_return_suffix(fn, captures, made_captures: i64, self_obj): pass").body[0]
    node.body = copy.deepcopy(suffix)
    return node


class LocalTail(capture.CaptureFunction):
    def block(self, body, env, end):
        # The sole synthetic return at the actual checked cut returns the
        # two lexical bindings rather than forgetting the made flag.
        if body and isinstance(body[0], ast.Return) and isinstance(body[0].value, ast.Tuple):
            require(len(body) == 1 and self.result == "CaptureLocals" and
                    capture.normalized(body[0]) == capture.statement("return captures, made_captures"),
                    "exact cut locals")
            a, b = body[0].value.elts
            return self.value(a, env, "Ptr", lambda x: self.value(
                b, env, "Int", lambda y: f"Done(m, Locals({x}, {y}))"))
        return super().block(body, env, end)

    def write_locals(self):
        env = {a.arg: self.parameter(a) for a in self.node.args.args}
        require(env == {"fn": "Ptr", "captures_tuple": "Ptr"} and not self.fuel,
                "ordinary finite local cut")
        self.result = "CaptureLocals"
        self.define(self.name, env, self.result,
                    "    return " + self.block(self.node.body, env, None))


class ReturnSuffix(capture.CaptureFunction):
    declared = "w: World, tracking: Fn[Memory, Ptr, Out[Unit]]"
    given = "w, tracking"

    def call(self, node, env, then):
        name = node.func.id
        if name in ("pcc_gc_store_ptr", "py_decref"):
            # The separate self and temporary-owner branches are not
            # admitted. Only the ordinary selected no-self/no-temp path.
            return "Fault()"
        if name == "py_gc_track":
            require(len(node.args) == 1 and not node.keywords,
                    "one actual tracking call")
            return self.value(node.args[0], env, "Ptr", lambda p: (
                f"bind(tracking(m)({p}), lambda m: lambda _: {then('')})"))
        return super().call(node, env, then)


def translate(objects=capture.OBJECTS, func=capture.FUNC, abi=capture.ABI,
              handoff_source=capture.HANDOFF_SOURCE, capture_source=CAPTURE_SOURCE):
    tree = ast.parse(Path(func).read_text())
    ctors = capture.functions(tree)
    ctor = ctors["_func_new"]
    suffix = project_suffix(ctor)
    # Re-run the prior exact binding, allocator, source-order, wrapper and
    # retaining-store checks. This supplies the existing imported semantics.
    require(capture.translate(objects=objects, func=func, abi=abi,
                              handoff_source=handoff_source) == Path(capture_source).read_text(),
            "unchanged existing capture projection")
    values = capture.constant_table(ast.parse(Path(abi).read_text()))
    tail, _ = capture.ctor_prefix(ctor, values)
    require(capture.normalized(tail.body[-1]) == capture.statement("return captures"),
            "prior selected local cut")
    tail.name = "func_capture_tail_locals"
    tail.body[-1] = ast.parse("return captures, made_captures").body[0]
    module = extract.Module()
    module.constants = values
    LocalTail(module, tail).write_locals()
    ReturnSuffix(module, suffix).write()
    fingerprints = {name: hashlib.sha256(capture.normalized(ctors[name]).encode()).hexdigest()
                    for name in ("_func_new", "py_func_new", "py_func_new_named")}
    header = '''"""Actual ordinary FUNC lexical cut and conditional return control.

Generated by extract_func_lexical_return. The supplied capture and local
temporary flag are carried from the real prefix. The actual suffix's sole
tracking call remains a typed explicit action, not a successful tracker
model. Unselected entry/allocation-null and self/temporary ownership paths
are outside the projected successful run.
Actual source fingerprints:
''' + "\n".join(f"{name}: {digest}" for name, digest in fingerprints.items()) + '''
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collector_counted_memory import Host
from pcc.proof.fixed_func_alloc_source import ordinary_func_alloc
from pcc.proof.func_capture_source import func_initial_words, pcc_gc_store_ptr
from pcc.proof.func_capture_words import PointerWord, execute_words
from pcc.proof.memory import Done, Fault, Link, Memory, Null, Out, Ptr, World, bind, is_null, item, store
from pcc.proof.prelude import List, Tt, Unit
from pcc.proof.runtime import Data, Fn, Int, nonneg


class CaptureLocals(Data):
    pass


@dataclass(frozen=True)
class Locals(CaptureLocals):
    captures: Ptr
    made: Int


class LexicalCut(Data):
    pass


@dataclass(frozen=True)
class Cut(LexicalCut):
    owner: Ptr
    values: CaptureLocals


'''
    return header + "\n\n".join(module.lines) + '''

def initialize_locals_given(w: World,m: Memory,fn: Ptr,words: List[PointerWord],captures: Ptr) -> Out[CaptureLocals]:
    return bind(execute_words(m,fn,words),lambda n: lambda _: func_capture_tail_locals(w,n,fn,captures))


def capture_locals_given(w: World,m: Memory,fn: Ptr,words: List[PointerWord],captures: Ptr) -> Out[CaptureLocals]:
    return bind(initialize_locals_given(w,m,fn,words,captures),lambda n: lambda locals_: bind(
        pcc_gc_store_ptr(w,n,fn,item(fn,nonneg(64)),locals_.captures),lambda n: lambda _: Done(n,locals_)))


def actual_capture_locals_prefix(w: World,m: Memory,fn: Ptr,entry: Ptr,captures_tuple: Ptr,name: Ptr) -> Out[CaptureLocals]:
    return capture_locals_given(w,m,fn,func_initial_words(entry,name),captures_tuple)


def actual_lexical_prefix(w: World,h: Host,m: Memory,entry: Ptr,captures_tuple: Ptr,name: Ptr) -> Out[LexicalCut]:
    return Fault() if is_null(entry) else bind(ordinary_func_alloc(w,h,m),lambda n: lambda fn: (
        Fault() if is_null(fn) else bind(actual_capture_locals_prefix(w,n,fn,entry,captures_tuple,name),
            lambda n: lambda locals_: Done(n,Cut(fn,locals_)))))


def ordinary_named_return_with(w: World,h: Host,tracking: Fn[Memory,Ptr,Out[Unit]],m: Memory,entry: Ptr,captures_tuple: Ptr,name: Ptr) -> Out[Ptr]:
    # Actual named public wrapper passes no self. The tracking action
    # remains the sole explicit unproved effect.
    return bind(actual_lexical_prefix(w,h,m,entry,captures_tuple,name),lambda n: lambda cut:
        func_return_suffix(w,tracking,n,cut.owner,cut.values.captures,cut.values.made,Null()))


def ordinary_return_with(w: World,h: Host,tracking: Fn[Memory,Ptr,Out[Unit]],m: Memory,entry: Ptr,captures_tuple: Ptr) -> Out[Ptr]:
    # Actual ordinary public wrapper also passes a null name.
    return ordinary_named_return_with(w,h,tracking,m,entry,captures_tuple,Null())
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
