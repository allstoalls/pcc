"""A tag-guarded dynamic container method call yields one owned result.

Python Language Reference 6.3.4 (calls): ``obj.add(a, b)`` calls whatever
``add`` the receiver has; for a receiver of unknown type pcc tests the
runtime tag and runs the native set (or dict) method only for a real set,
sending every other receiver to generic dispatch. Generic dispatch returns a
new reference while a native method such as set.add answers the borrowed
None, so the join must give both edges an owner. Treating the joined value
as borrowed leaked every generic result (a user object's ``add`` result
lived forever) and made the value unusable as a call argument
(``builder.store(builder.add(x, one), slot)`` in the Rust frontend failed
with "slot-call operand has no authoritative source or owned result").
Library Reference, ``object.__del__``: CPython finalizes the result when its
last reference goes, so the native program must print the same order.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

PROGRAM = '''class Obj:
    def __init__(self, n):
        self.n = n

    def __del__(self):
        print("del", self.n)


class Builder:
    def add(self, a, b):
        return Obj(a + b)

    def store(self, value, extra):
        return value.n + extra


class Other:
    def add(self, a, b):
        return Obj(a * b)

    def store(self, value, extra):
        return value.n - extra


def nested(builder, a, b):
    return builder.store(builder.add(a, b), 100)


def assigned(builder, a, b):
    made = builder.add(a, b)
    print("made", made.n)
    made = None
    print("cleared")


def put(target, item):
    return target.add(item)


for builder in [Builder(), Other()]:
    print(nested(builder, 3, 4))
    assigned(builder, 5, 6)
values = {1}
print(put(values, 2), sorted(values))
'''


def _strict_ir(source):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(source, "guard_owner.py", "guard_owner"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on", emit_cpy_main_exitcode=False)
    return str(codegen.generate(module))


def _body(text, name):
    match = re.search(r"^define [^\n]*@user_guard_owner_" + name + r"\(.*?^}", text, re.M | re.S)
    assert match is not None, name
    return match.group(0)


def test_guarded_result_is_an_owned_call_argument():
    text = _strict_ir("def step(builder, current, cursor, one):\n"
                      "    builder.store(builder.add(current, one), cursor)\n")
    body = _body(text, "step")
    assert "strict.nolib.stub" not in body
    # The receiver's exact type is read in place, not asked of the runtime.
    assert re.search(r"%dyn\.set\.recv\.type\.is[.\d]* = icmp eq i32 %dyn\.set\.recv\.type\.tag", body)
    assert "@py_obj_type_tag(" not in body


def test_guarded_result_is_transferred_not_retained_again():
    body = _body(_strict_ir("def step(builder, a, b):\n"
                            "    made = builder.add(a, b)\n"
                            "    return made\n"), "step")
    # The owner moves into the local; a borrowed-local retain would leave
    # the generic call's own reference without an owner.
    assert "made.local.borrowed.retain" not in body
    # The set edge's borrowed None takes its own reference before the join.
    one_argument = _body(_strict_ir("def step(target, item):\n"
                                    "    made = target.add(item)\n"
                                    "    return made\n"), "step")
    assert re.search(r"%dyn\.set\.native\.owned[.\d]* = call ptr \(ptr\) @pcc_gc_retain", one_argument)


def test_guarded_results_program_matches_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "guard_owner.py"
    source.write_text(PROGRAM, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=60)
    assert reference.returncode == 0, reference.stderr
    assert reference.stdout == (
        "del 7\n107\nmade 11\ndel 11\ncleared\n"
        "del 12\n-88\nmade 30\ndel 30\ncleared\n"
        "None [1, 2]\n"
    )
    executable = tmp_path / "guard_owner"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(executable)], capture_output=True, text=True,
                            timeout=60, env=environment)
    assert (result.returncode, result.stdout, result.stderr) == (0, reference.stdout, "")
