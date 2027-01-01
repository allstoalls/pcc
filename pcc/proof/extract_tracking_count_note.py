"""Project the ordinary current-carrier in-range tracked count note.

One admitted stable carrier's signed count cell is modeled as a distinct
numeric Global word. Only the selected local read/add/store/return is
translated. The source caller is locked for the ordinary note of one,
not modeled as a whole tracker. No other tracker action is admitted.
"""
from __future__ import annotations

import ast
import copy
import hashlib
from pathlib import Path
import re
import sys

from pcc.proof import extract
from pcc.proof.extract_root_transfer import expression, fault, normalized, validate_bindings
from pcc.proof.long_ways import long_way

RUNTIME = Path(extract.RUNTIME)
TRACKING = RUNTIME / "freestanding_gc_tracking.py"
STATE = RUNTIME / "freestanding_gc_state.py"
CAPTURE_SOURCE = Path(extract.__file__).with_name("func_capture_source.py")
TLS = "pcc_tls_tracked_delta"
SHARED = "py_gc_tracked_count"
NOTE = "_tracked_count_note"
CALLER = "py_gc_track"
EXPECTED = {
    NOTE: "824f18c11b90fffb9998d088c7836b1f3d0ba659694268af3130ad1199ba797f",
    CALLER: "b1910cf03239fef210f28dafa25e00e7f394cb6e7a748d41aabdc596253ad159",
}
CAPTURE_SHA256 = "6b473c0f52cb2ff59bec605c8d57ae56cc29672e0ff50fcd83b05a2c4caf2d9b"


def require(ok, message):
    if not ok:
        raise ValueError("unsupported ordinary tracked count note: " + message)


def statement(text):
    return normalized(ast.parse(text).body[0])


def declaration(tree, symbol, kind):
    # Require the one real declaration of each selected word, not merely
    # the presence of a matching declaration amongst other definitions.
    matches = [n for n in tree.body if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
               and isinstance(n.value.func, ast.Name) and n.value.func.id.startswith("define_")
               and n.value.args and isinstance(n.value.args[0], ast.Constant)
               and n.value.args[0].value == symbol]
    require(len(matches) == 1 and normalized(matches[0]) == statement(f'{kind}({symbol!r}, 0)'),
            "actual declaration of " + symbol)


def signature(node, name, args, exported):
    require(node.name == name and [(a.arg, normalized(a.annotation)) for a in node.args.args] ==
            [(a, expression(t)) for a, t in args] and not any((node.args.posonlyargs, node.args.kwonlyargs,
                   node.args.vararg, node.args.kwarg, node.args.defaults, node.args.kw_defaults))
            and normalized(node.returns) == expression("None")
            and [normalized(d) for d in node.decorator_list] == [expression(f"c_abi_export({exported!r})")],
            "actual signature of " + name)


def project_helper(node):
    signature(node, NOTE, [("change", "i64")], "pcc_gc_tracked_count_note")
    prefix = ast.parse('''
slot = global_addr("pcc_tls_tracked_delta")
pending: i64 = load_i32(slot, 0) + change
if pending < 64 and pending > -64:
    store_i32(slot, 0, pending)
    return
''').body
    require([normalized(s) for s in node.body[:len(prefix)]] == [normalized(s) for s in prefix],
            "actual local read/add/range/store/return")
    # Unmodeled paths are Fault, not an assertion about their native result.
    result = copy.deepcopy(node)
    result.body = result.body[:len(prefix)] + [fault()]
    return result


def check_caller(node):
    signature(node, CALLER, [("obj", "c_ptr")], CALLER)
    selected = [s for s in node.body if isinstance(s, ast.If) and
                normalized(s.test) == expression("_flag_only_tracking() != 0")]
    require(len(selected) == 1 and not selected[0].orelse, "selected tracking caller")
    count = [s for s in selected[0].body if isinstance(s, ast.If) and
             normalized(s.test) == expression("(previous & (_TRACKED | _IMMORTAL)) == 0")]
    require(len(count) == 1 and count[0].body and
            normalized(count[0].body[0]) == statement("_tracked_count_note(1)"),
            "actual selected count-one call")
    applications = [n for n in ast.walk(node) if isinstance(n, ast.Call) and
                    isinstance(n.func, ast.Name) and n.func.id == NOTE]
    require(len(applications) == 1, "unique count note in the selected caller")


class CountFunction(extract.Function):
    def kind(self, node, env):
        # The source lock above ensures this load is of the declared signed
        # local counter, not a flag mask. The existing extractor's numeric
        # read/store paths retain their original operations.
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and (
            node.func.id == "load_i32" or (node.func.id == "atomic_load_i32" and
            len(node.args) == 3 and ast.literal_eval(node.args[2]) == "acquire")
        ):
            return "Int"
        return super().kind(node, env)


def translate(tracking=TRACKING, state=STATE, capture_source=CAPTURE_SOURCE):
    rt = ast.parse(Path(tracking).read_text())
    st = ast.parse(Path(state).read_text())
    validate_bindings(rt, {**{n:("pcc.unsafe",n) for n in
                       ("global_addr","load_i32","store_i32","define_thread_local_i32")},
                       "c_abi_export":("pcc.extern","c_abi_export"),
                       "c_ptr":("pcc.extern","c_ptr"),"i64":("pcc","i64"),
                       NOTE:("function",NOTE),CALLER:("function",CALLER),
                       "_flag_only_tracking":("function","_flag_only_tracking")})
    validate_bindings(st,{"define_global_i32":("pcc.unsafe","define_global_i32")})
    declaration(rt,TLS,"define_thread_local_i32")
    declaration(st,SHARED,"define_global_i32")
    nodes = {n.name:n for n in rt.body if isinstance(n, ast.FunctionDef)}
    nodes[CALLER] = long_way(nodes, CALLER)
    projected = project_helper(nodes[NOTE])
    check_caller(nodes[CALLER])
    fingerprints = {name:hashlib.sha256(normalized(nodes[name]).encode()).hexdigest() for name in EXPECTED}
    require(fingerprints == EXPECTED, "actual helper and caller AST identities")
    source_bytes = Path(capture_source).read_bytes()
    require(hashlib.sha256(source_bytes).hexdigest() == CAPTURE_SHA256,
            "unchanged previous capture source symbols")
    doc = ast.get_docstring(ast.parse(source_bytes.decode("utf-8"))) or ""
    rows = re.findall(r"^Global\((\d+)\) is ([A-Za-z_][A-Za-z0-9_]*)\.$",doc,re.M)
    require([int(i) for i,_ in rows] == list(range(21)) and
            len({name for _,name in rows}) == 21 and all(name not in (TLS,SHARED) for _,name in rows),
            "prior exact global symbol domain")
    module = extract.Module()
    for _,name in rows: module.symbol(name)
    for name in (TLS,SHARED): module.symbol(name)
    CountFunction(module,projected).write()
    header = '''"""Actual ordinary current-carrier tracked count note.

Generated by extract_tracking_count_note; one stable admitted carrier's
signed TLS count is projected as a distinct word. Only the in-range local
read/add/store/return is modeled. The other path is outside this proof.
The caller source is locked for the selected note of one, not proved here.
This is not tracking registration, markability, or a global count census.
Actual source AST fingerprints:
''' + "\n".join(f"{name}: {digest}" for name,digest in fingerprints.items()) + '\n' + '\n'.join(
        f"Global({i}) is {name}." for name,i in module.globals.items()) + '''
"""
from __future__ import annotations

from pcc.proof.memory import Count, Done, Fault, Global, Memory, Out, World, bind, load_number, store
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Int, nonneg


'''
    return (header + "\n\n".join(module.lines)).rstrip() + '\n'


if __name__ == "__main__":
    sys.stdout.write(translate())
