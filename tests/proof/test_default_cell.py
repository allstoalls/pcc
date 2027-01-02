"""The cells of omitted defaults: the theorems, and what the code generator does with a cell."""
from __future__ import annotations

import ast
import re
from pathlib import Path

from pcc.proof.session import Session
from pcc.proof.ways import RUNTIME, functions_of

CLAIMS = '''
from pcc.proof.default_cell import Move, Nowhere, after, by_cell, by_signature, ends, lives, one_object, one_product
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Fn, Nat


def a_call_binds_as_the_function_does(runs: list[Nat]) -> Eq[by_cell(after(runs, Nowhere())), by_signature(after(runs, Nowhere()))]:
    return one_object(runs)


def a_factory_is_the_same_one(product: Fn[Nat, Nat], runs: list[Nat]) -> Eq[
        product(by_cell(after(runs, Nowhere()))), product(by_signature(after(runs, Nowhere())))]:
    return one_product(product, runs)


def no_release_is_the_last(moves: list[Move], holders: Nat) -> Eq[ends(moves, holders, holders + 1), False]:
    return lives(moves, holders)
'''

SOURCE = """
from dataclasses import dataclass, field
LIMIT = 7
def f(x, y=LIMIT, *, z=(), w=f"{LIMIT}"): return x, y, z, w
class K:
    def m(self, a, n=LIMIT): return a, n
@dataclass
class D:
    a: int
    b: int = LIMIT
    c: list = field(default_factory=list)
def calls(k: K): return f(1), f(1, z=2), k.m(1), D(1)
"""


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_each_cell_has_a_reference_to_what_the_signature_gets():
    from pcc.frontends.python import type_infer
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift

    codegen = L1CodeGen(type_infer.infer_module(parse_and_lift(SOURCE, "cells.py", "cells")), ir_scaffold_mode="on")
    codegen._generate_initial_module()
    filled, read = [], set()
    text = str(codegen.module)
    for line in re.findall(r"(?m)^@pcc_default_.*$", text):
        assert line.endswith("global ptr @py_none_storage")
    for body in re.findall(r"(?ms)^define .*?^}", text):
        lines = [line.strip() for line in body.splitlines()]
        for at, line in enumerate(lines):
            if "@pcc_default_" not in line:
                continue
            cell = re.search(r"@(pcc_default_[\w.]+)", line)[1]
            stored = re.fullmatch(r"store ptr (%[\w.]+), ptr @pcc_default_[\w.]+", line)
            if stored is None:
                loaded = re.fullmatch(r"(%[\w.]+) = load ptr, ptr @pcc_default_[\w.]+", line)[1]
                # The next to use it takes a reference, or asks the factory.
                used = next(text for text in lines[at + 1:] if re.search(re.escape(loaded) + r"\b", text))
                assert re.search(r"@(pcc_gc_retain|py_func_factory_product)\(", used), used
                read.add(cell)
                continue
            # The cell's own reference to the object of the root that the
            # signature then takes its item from.
            kept = re.fullmatch(re.escape(stored[1]) + r" = call ptr \(ptr\) @pcc_gc_retain(?:_known)?\(ptr (%[\w.]+)\)", lines[at - 1])[1]
            root = next(text for text in lines if text.startswith(kept + " = ")).split("= load ptr, ptr ")[1]
            item = next(text for text in lines[at:] if re.search(r"@py_tuple_set_item\(ptr %func\.sig\.defaults\.", text))
            value = re.search(r"ptr (%[\w.]+)\)$", item)[1]
            assert value + " = load ptr, ptr " + root in lines
            filled.append(cell)
    assert len(filled) == 6 and read == set(filled)


def test_the_binder_asks_the_same_function_for_the_product():
    text = (Path(RUNTIME) / "py_func.py").read_text("utf-8")
    assert '@c_abi_export("py_func_factory_product")\ndef _factory_product(factory):' in text
    functions = functions_of(RUNTIME, "py_func.py")
    assert "_factory_product(" in ast.unparse(functions["_bind_dataclass_factory"])
    assert "_factory_product(" in ast.unparse(functions["_vector_make_factories"])
