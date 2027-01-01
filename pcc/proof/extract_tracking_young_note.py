"""Project an ordinary current-carrier in-room young candidate note.

The selected source is the existing log helper and the consecutive
count/query/log cut after the earlier header and newly-tracked test.
The earlier full-header/guard proof is not supplied by this projection.
The append is a candidate record, not a managed owning edge or a root.
"""
from __future__ import annotations

import ast
import copy
import hashlib
from pathlib import Path
import re
import sys

from pcc.proof import extract, extract_tracking_count_note as count
from pcc.proof.extract_root_transfer import expression, fault, normalized, validate_bindings
from pcc.proof.long_ways import long_way

TRACKING = count.TRACKING
STATE = count.STATE
CAPTURE_SOURCE = count.CAPTURE_SOURCE
COUNT_SOURCE = Path(extract.__file__).with_name("tracking_count_note_source.py")
LOG = "_young_log_note"
TLS_LOG = "pcc_tls_young_log_chunk"
YOUNG = "pcc_gc_tracking_young_bit"
SETTER = "pcc_gc_tracking_enter_flag_mode"
COUNT_SHA256 = "5fb3bf92fcf203dcc790ed92ce25977e924cbe555529da9b34a6d709a05e8443"
EXPECTED = {
    LOG: "77ad8507743208703911f73ec99a62440ff6c32acdefc6fd6be9f37ed0b1933f",
    count.CALLER: count.EXPECTED[count.CALLER],
    count.NOTE: count.EXPECTED[count.NOTE],
    SETTER: "a8ba2868fe71d37cc938aaf268c2677f06a5042c855e48c806fb26d5a300b5fa",
}
CONSTANTS = (
    ("_YOUNG_CHUNK_OWNER_CURRENT", "young_current_offset"),
    ("_YOUNG_CHUNK_USED", "young_used_offset"),
    ("_YOUNG_CHUNK_ITEMS", "young_items_start"),
    ("_YOUNG_CHUNK_CAPACITY", "young_capacity"),
    ("_YOUNG_CHUNK_BYTES", "young_extent"),
)


def require(ok, message):
    if not ok:
        raise ValueError("unsupported ordinary young candidate note: " + message)


def tls_declaration(tree):
    declarations = [s for s in tree.body if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)
                    and isinstance(s.value.func, ast.Name) and s.value.func.id.startswith("define_")
                    and s.value.args and isinstance(s.value.args[0], ast.Constant)
                    and s.value.args[0].value == TLS_LOG]
    require(len(declarations) == 1 and normalized(declarations[0]) ==
            count.statement(f"define_thread_local_ptr_null({TLS_LOG!r})"), "actual log TLS pointer declaration")


def source_constants(tree):
    constants = {}
    for name, _ in CONSTANTS:
        values = [n for n in tree.body if isinstance(n, ast.AnnAssign) and
                  isinstance(n.target, ast.Name) and n.target.id == name]
        require(len(values) == 1 and normalized(values[0].annotation) == expression("i64")
                and isinstance(values[0].value, ast.Constant) and type(values[0].value.value) is int
                and values[0].value.value >= 0, "actual ordinary log constant " + name)
        constants[name] = values[0].value.value
    return constants


def ordinary_young_policy(node):
    # This locks the real positive young word in the ordinary policy, not
    # the implementation or successful execution of the policy transition.
    candidates = [s for s in node.body if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)
                  and isinstance(s.value.func, ast.Name) and s.value.func.id == "atomic_store_i32"
                  and len(s.value.args) == 4 and normalized(s.value.args[3]) == expression("'release'") and normalized(s.value.args[0]) ==
                  expression(f"global_addr({YOUNG!r})") and normalized(s.value.args[1]) == expression("0")]
    require(len(candidates) == 1 and isinstance(candidates[0].value.args[2], ast.Constant)
            and type(candidates[0].value.args[2].value) is int and candidates[0].value.args[2].value > 0,
            "actual positive ordinary young policy literal")
    return candidates[0].value.args[2].value


def project_log(node):
    count.signature(node, LOG, [("obj", "c_ptr")], "pcc_gc_young_log_note")
    first = ast.parse('''
first = global_load_ptr("pcc_tls_young_log_chunk")
chunk = first
''').body
    require([normalized(s) for s in node.body[:2]] == [normalized(s) for s in first],
            "actual selected first chunk reads")
    outer = node.body[2]
    require(isinstance(outer, ast.If) and not outer.orelse and
            normalized(outer.test) == expression("ptr_is_null(first) == 0"), "actual existing-chunk guard")
    expected = ast.parse('''
chunk = load_ptr(first, _YOUNG_CHUNK_OWNER_CURRENT)
used: i64 = load_i64(chunk, _YOUNG_CHUNK_USED)
if used < _YOUNG_CHUNK_CAPACITY:
    store_ptr(chunk, _YOUNG_CHUNK_ITEMS + used * 8, obj)
    store_i64(chunk, _YOUNG_CHUNK_USED, used + 1)
    return
''').body
    require([normalized(s) for s in outer.body[:3]] == [normalized(s) for s in expected],
            "actual selected in-room candidate/store/count order")
    projected = copy.deepcopy(node)
    projected.body[2].body = projected.body[2].body[:3] + [fault()]
    projected.body = projected.body[:3] + [fault()]
    return projected


def project_caller(node):
    count.check_caller(node)
    flag = next(s for s in node.body if isinstance(s, ast.If) and
                normalized(s.test) == expression("_flag_only_tracking() != 0"))
    selected = next(s for s in flag.body if isinstance(s, ast.If) and
                    normalized(s.test) == expression("(previous & (_TRACKED | _IMMORTAL)) == 0"))
    expected = ast.parse('''
_tracked_count_note(1)
if atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire") != 0:
    _young_log_note(obj)
''').body
    require([normalized(s) for s in selected.body] == [normalized(s) for s in expected],
            "actual selected consecutive count/query/append source cut")
    out = ast.parse("def ordinary_count_log_suffix(obj: c_ptr) -> None: pass").body[0]
    out.body = copy.deepcopy(selected.body)
    return out


def translate(tracking=TRACKING, state=STATE, capture_source=CAPTURE_SOURCE, count_source=COUNT_SOURCE):
    rt = ast.parse(Path(tracking).read_text())
    st = ast.parse(Path(state).read_text())
    validate_bindings(rt, {**{n:("pcc.unsafe",n) for n in
                          ("global_addr","global_load_ptr","load_ptr","load_i32","load_i64","atomic_load_i32","atomic_store_i32",
                           "store_ptr","store_i32","store_i64","ptr_is_null","define_thread_local_ptr_null")},
                           **{name:("other",name) for name,_ in CONSTANTS},
                           **{name:("function",name) for name in EXPECTED},
                           "c_abi_export":("pcc.extern","c_abi_export"),
                           "c_ptr":("pcc.extern","c_ptr"),"i64":("pcc","i64")})
    validate_bindings(st,{"define_global_i32":("pcc.unsafe","define_global_i32")})
    tls_declaration(rt)
    count.declaration(st,YOUNG,"define_global_i32")
    nodes = {n.name:n for n in rt.body if isinstance(n, ast.FunctionDef)}
    nodes[count.CALLER] = long_way(nodes, count.CALLER)
    projected = project_log(nodes[LOG])
    caller = project_caller(nodes[count.CALLER])
    constants = source_constants(rt)
    setting = ordinary_young_policy(nodes[SETTER])
    fingerprints = {name:hashlib.sha256(normalized(nodes[name]).encode()).hexdigest() for name in EXPECTED}
    require(fingerprints == EXPECTED, "actual log/helper/caller/policy AST identities")
    previous = Path(count_source).read_bytes()
    require(hashlib.sha256(previous).hexdigest() == COUNT_SHA256 and
            count.translate(tracking=tracking,state=state,capture_source=capture_source) == previous.decode("utf-8"),
            "unchanged actual prior count-note projection")
    doc = ast.get_docstring(ast.parse(previous.decode("utf-8"))) or ""
    rows = re.findall(r"^Global\((\d+)\) is ([A-Za-z_][A-Za-z0-9_]*)\.$",doc,re.M)
    require([int(i) for i,_ in rows] == list(range(23)) and len({name for _,name in rows}) == 23 and
            all(name not in (TLS_LOG,YOUNG) for _,name in rows), "prior exact count-note symbol domain")
    module = extract.Module()
    for _,name in rows: module.symbol(name)
    for name in (TLS_LOG,YOUNG): module.symbol(name)
    module.constants = constants
    # Reuse the prior checked source helper, rather than a second copy.
    module.functions["tracked_count_note"] = (("Int",),"Unit",False)
    module.exported[count.NOTE] = "tracked_count_note"
    count.CountFunction(module,projected).write()
    count.CountFunction(module,caller).write()
    header = '''"""Actual ordinary current-carrier candidate note and consecutive suffix.

Generated by extract_tracking_young_note. The in-room existing-chunk path
is projected. The caller cut starts inside the already selected
newly-tracked branch, after the earlier full header/guard obligation.
The positive policy literal is source-bound, not a proof of its setup.
Candidate recording is not markability, ownership, or a whole tracker.
Actual source AST fingerprints:
''' + "\n".join(f"{name}: {digest}" for name,digest in fingerprints.items()) + '\n' + '\n'.join(
        f"Global({i}) is {name}." for name,i in module.globals.items()) + '''
"""
from __future__ import annotations

from pcc.proof.memory import Count, Done, Fault, Global, Link, Memory, Out, Ptr, World, bind, is_null, item, load_i64, load_number, load_ptr, store
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Int, Nat, nonneg
from pcc.proof.tracking_count_note_source import tracked_count_note


'''
    header += "\n\n".join(f"def {out}() -> Nat:\n    return {constants[name]}" for name,out in CONSTANTS)
    header += f"\n\ndef selected_young_policy() -> Nat:\n    return {setting}\n\n\n"
    return (header + "\n\n".join(module.lines)).rstrip() + '\n'


if __name__ == "__main__":
    sys.stdout.write(translate())
