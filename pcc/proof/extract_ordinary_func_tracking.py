"""Project the actual ordinary flag-mode registration of a fresh FUNC.

Only one admitted stable carrier with an existing in-room log, positive
young policy and an exclusive uninterrupted operation is modeled. The
unchanged prior count/query/log source is called, not modeled again.
Other tracking representations and admission paths are outside this cut.
"""
from __future__ import annotations

import ast
import copy
import hashlib
from pathlib import Path
import re
import sys

from pcc.proof import extract, extract_fixed_func_alloc as alloc, extract_tracking_young_note as young
from pcc.proof.extract_root_transfer import expression, fault, normalized, validate_bindings
from pcc.proof.long_ways import long_way

PROOF = Path(extract.__file__).parent
MODE = "pcc_gc_tracking_flag_mode"
MATERIAL = "pcc_gc_tracking_materialized"
EMPTY = "pcc_empty_tuple_storage"
MODE_FN = "_flag_only_tracking"
YOUNG_SHA = "79ef25867d40015470149e0501bc1f91b29bf0adf9686eba3d82f0b099dd99bd"
FULL_SHA = "07c7a98f71df23a5fb19d6eb7d956765b7a33159f1e428e09e59e88cc5a04dc9"
MODE_AST = "6d108f801532840bc793c9228aee02b185e4496a45741795c386cfaa71c1bad5"
CAS_AST = "22decd447a207f23c38e78d4dd929a6a143138cd32751618657ab818deb709e4"
ADMIT_AST = "3e53b04bfb03b276c3632aae762476b649ded09bb56424a7fdcbdd36737d00d5"


def require(ok, what):
    if not ok:
        raise ValueError("unsupported ordinary FUNC tracking: " + what)


def fp(node):
    return hashlib.sha256(normalized(node).encode()).hexdigest()


def one(tree, name):
    found = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name]
    require(len(found) == 1, "unique definition of " + name)
    return long_way({node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}, name)


def builtin(name):
    return ("pcc.unsafe", name)


def nodes(text):
    return [normalized(s) for s in ast.parse(text).body]


def mode_read_projection(original):
    require(fp(original) == MODE_AST, "actual representation-mode predicate")
    expected = f"""
if atomic_load_i32(global_addr({MODE!r}), 0, "acquire") == 0:
    return 0
if atomic_load_i32(global_addr({MATERIAL!r}), 0, "acquire") != 0:
    return 0
return 1
"""
    require([normalized(s) for s in original.body[1:]] == nodes(expected), "ordered mode acquires")
    mode = copy.deepcopy(original)
    # With one stable current carrier and no overlapping operation, these
    # acquire observations have the same returned words as ordinary reads.
    for statement in mode.body[1:3]:
        call = statement.test.left
        call.func.id = "load_i32"
        call.args.pop()
    return mode


def caller_projection(original, tracked, flags_offset):
    require(fp(original) == young.EXPECTED[young.count.CALLER], "actual py_gc_track")
    obj_guards = f"""
if ptr_is_null(obj):
    return
if is_tagged_int(obj):
    return
if ptr_eq(obj, global_addr({EMPTY!r})) != 0:
    return
if ptr_is_null(global_load_ptr({young.TLS_LOG!r})) != 0 and pcc_current_thread_id() == 0:
    pcc_platform_abort()
    return
"""
    require([normalized(s) for s in original.body[:4]] == nodes(obj_guards), "object and current carrier guards")
    actual = original.body[4]
    require(isinstance(actual, ast.If) and not actual.orelse and
            normalized(actual.test) == expression("_flag_only_tracking() != 0") and len(actual.body) == 3,
            "actual representation branch")
    update, fresh, finish = actual.body
    load = f"atomic_load_i32(global_addr({young.YOUNG!r}), 0, 'acquire')"
    rmw = f'previous: i64 = _track_flags_if_mortal(obj, _TRACKED | {load})'
    require(normalized(update) == nodes(rmw)[0] and tracked == 2, "actual conditional old-result CAS")
    require(isinstance(fresh, ast.If) and not fresh.orelse and
            normalized(fresh.test) == expression("(previous & (_TRACKED | _IMMORTAL)) == 0") and
            normalized(finish) == nodes("return")[0], "test of previous tracked bit and return")
    suffix = young.project_caller(original)
    require([normalized(s) for s in fresh.body] == [normalized(s) for s in suffix.body],
            "literal previous count/query/log cut")
    caller = copy.deepcopy(original)
    caller.name = "ordinary_positive_func_track"
    outside = caller.body[3]
    # The source's left conjunct is still read. All paths requiring the
    # right operand are excluded; none is modeled as a successful run.
    outside.test = outside.test.values[0]
    outside.body = [fault()]
    flag = caller.body[4]
    flag.body[0].value = ast.parse(f"ordinary_or_previous(obj, {load})", mode="eval").body
    flag.body[1].test = ast.parse("ordinary_previous_clear(previous) != 0", mode="eval").body
    flag.body[1].body = ast.parse("ordinary_count_log_suffix(obj)").body
    caller.body = caller.body[:5] + [fault()]
    return caller


def source_value(tree, name):
    found = one(tree, name)
    require(len(found.body) == 1 and isinstance(found.body[0], ast.Return)
            and isinstance(found.body[0].value, ast.Constant) and type(found.body[0].value.value) is int,
            "actual header projection literal " + name)
    return found.body[0].value.value


def translate(tracking=young.TRACKING, state=young.STATE, objects=alloc.RUNTIME/"py_tuple.py",
              unsafe=alloc.RUNTIME.parents[1]/"unsafe"/"__init__.py", abi=alloc.ABI,
              count_source=young.COUNT_SOURCE, prior=PROOF/"tracking_young_note_source.py",
              full_source=PROOF/"full_func_header_alloc_source.py"):
    tree = ast.parse(Path(tracking).read_text())
    st = ast.parse(Path(state).read_text())
    tuples = ast.parse(Path(objects).read_text())
    low = ast.parse(Path(unsafe).read_text())
    validate_bindings(tree, {**{s:builtin(s) for s in ("ptr_is_null","is_tagged_int","ptr_eq","global_addr",
        "global_load_ptr","atomic_load_i32","atomic_cas_i32","load_i32")},
        **{s:("function",s) for s in (young.count.CALLER, MODE_FN, young.count.NOTE, young.LOG, "_track_flags_if_mortal")},
        "_TRACKED":("other","_TRACKED"),"_IMMORTAL":("other","_IMMORTAL"),"i64":("pcc","i64"),"c_ptr":("pcc.extern","c_ptr"),
        "c_abi_export":("pcc.extern","c_abi_export")})
    validate_bindings(st, {"define_global_i32":builtin("define_global_i32")})
    for sym in (MODE, MATERIAL):
        young.count.declaration(st, sym, "define_global_i32")
    validate_bindings(tuples, {"define_global_i64_array":builtin("define_global_i64_array"),
        **{n:("pcc.runtime.py.py_abi_constants",n) for n in ("PY_FLAG_IMMORTAL","PY_TYPE_TUPLE")}})
    images = [s for s in tuples.body if isinstance(s,ast.Expr) and isinstance(s.value,ast.Call)
              and isinstance(s.value.func,ast.Name) and s.value.func.id.startswith("define_")
              and s.value.args and isinstance(s.value.args[0],ast.Constant) and s.value.args[0].value == EMPTY]
    require([normalized(s) for s in images] == nodes(f'define_global_i64_array({EMPTY!r}, 1 << 60, '
            '(PY_FLAG_IMMORTAL << 32) | PY_TYPE_TUPLE, 0)'), "actual distinguished singleton storage")
    require(fp(one(low, "atomic_cas_i32")) == CAS_AST, "source intrinsic returns old word")
    require(fp(one(tree, "_track_flags_if_mortal")) == ADMIT_AST,
            "conditional registration helper, retries on changed header")
    immortal_nodes = [s for s in tree.body if isinstance(s, ast.AnnAssign) and
                      isinstance(s.target, ast.Name) and s.target.id == "_IMMORTAL"]
    require([normalized(s) for s in immortal_nodes] == nodes("_IMMORTAL: i64 = 1"),
            "immortal header guard")
    prior_bytes = Path(prior).read_bytes()
    require(hashlib.sha256(prior_bytes).hexdigest() == YOUNG_SHA and
            young.translate(tracking=tracking, state=state, count_source=count_source) == prior_bytes.decode(),
            "literal previous ordinary count/log source projection")
    full_bytes = Path(full_source).read_bytes()
    require(hashlib.sha256(full_bytes).hexdigest() == FULL_SHA, "previous full numeric header projection")
    header = ast.parse(full_bytes)
    mask, offset = source_value(header,"full_tracked_mask"), source_value(header,"full_flags_offset")
    abi_values = alloc.constants(ast.parse(Path(abi).read_text()))
    tracked_nodes = [s for s in tree.body if isinstance(s,ast.AnnAssign) and
                     isinstance(s.target,ast.Name) and s.target.id == "_TRACKED"]
    require([normalized(s) for s in tracked_nodes] == nodes(f"_TRACKED: i64 = {mask}") and
            abi_values["PY_FLAG_GC_TRACKED"] == mask and
            abi_values["PYOBJECTHEADER_FLAGS_OFFSET"] == offset, "representation agrees with header ABI")
    policy = young.ordinary_young_policy(one(tree,young.SETTER))
    require(policy == 131072 and mask == 2 and mask != policy and
            all(v > 0 and v & (v-1) == 0 for v in (mask,policy)) and mask | policy <= 2147483647,
            "two distinct positive i32 one-bit masks")
    mode = mode_read_projection(one(tree, MODE_FN))
    caller = caller_projection(one(tree, young.count.CALLER),mask,offset)
    rows = re.findall(r"^Global\((\d+)\) is ([A-Za-z_][A-Za-z0-9_]*)\.$",
                      ast.get_docstring(ast.parse(prior_bytes)) or "",re.M)
    require([int(i) for i,_ in rows] == list(range(25)) and len({s for _,s in rows}) == 25
            and not ({s for _,s in rows} & {MODE,MATERIAL,EMPTY}), "prior symbol domain")
    module = extract.Module()
    for _, sym in rows:
        module.symbol(sym)
    for sym in (MODE,MATERIAL,EMPTY):
        module.symbol(sym)
    module.functions.update({"ordinary_count_log_suffix":(("Ptr",),"Unit",False),
        "ordinary_or_previous":(("Ptr","Int"),"Int",False),
        "ordinary_previous_clear":(("Int",),"Int",False)})
    young.count.CountFunction(module,mode).write()
    young.count.CountFunction(module,caller).write()
    require(len(module.globals) == 28, "no accidental symbol")
    doc = '"""Source-bound ordinary positive FUNC registration; one stable carrier.\n\n' \
          'Generated by extract_ordinary_func_tracking. Other representations and\n' \
          'admission paths are outside this projection. A stable successful CAS ORs two distinct\n' \
          'positive one-hot source masks and returns the previous numeric word.\n'
    doc += "\n".join(f"{name}: {digest}" for name,digest in (
        (young.count.CALLER,young.EXPECTED[young.count.CALLER]),(MODE_FN,MODE_AST),("atomic_cas_i32",CAS_AST),("_track_flags_if_mortal",ADMIT_AST)))
    doc += "\n" + "\n".join(f"Global({i}) is {s}." for s,i in module.globals.items())
    return (doc + '\n"""\n' + PRIMITIVES + "\n\n".join(module.lines)).rstrip()+"\n"


PRIMITIVES = """from __future__ import annotations

from pcc.proof.full_func_header_alloc import bit_present
from pcc.proof.full_func_header_alloc_source import full_flags_offset, full_tracked_mask
from pcc.proof.memory import Count, Done, Fault, Global, Memory, Out, Ptr, World, bind, is_null, is_tagged, load_number, load_ptr, same_ptr, store
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Int, Nat, nonneg
from pcc.proof.tracking_young_note_source import ordinary_count_log_suffix, selected_young_policy


def set_one(word: Nat, mask: Nat) -> Nat:
    # OR with one positive power of two, preserving all other bits.
    return word if bit_present(word,mask) else word+mask


def full_with_tracking(word: Nat) -> Nat:
    return set_one(set_one(word,full_tracked_mask()),selected_young_policy())


def write_and_return_old(m: Memory, obj: Ptr, old: Int) -> Out[Int]:
    match old:
        case nonneg(word):
            if word <= 2147483647:
                if bit_present(word,1):
                    return Done(m,old)
                return bind(store(m,obj,full_flags_offset(),Count(nonneg(full_with_tracking(word)))),
                            lambda post:lambda _:Done(post,old))
            return Fault()
        case _:
            return Fault()


def ordinary_or_previous(w: World, m: Memory, obj: Ptr, policy: Int) -> Out[Int]:
    if policy == nonneg(selected_young_policy()):
        return bind(load_number(m,obj,full_flags_offset()),lambda state:lambda old:write_and_return_old(state,obj,old))
    return Fault()


def ordinary_previous_clear(w: World, m: Memory, previous: Int) -> Out[Int]:
    match previous:
        case nonneg(word):
            return Done(m,nonneg(0) if bit_present(word,full_tracked_mask()) or bit_present(word,1) else nonneg(1))
        case _:
            return Fault()


"""


if __name__ == "__main__":
    sys.stdout.write(translate())
