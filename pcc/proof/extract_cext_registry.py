"""Translate the address chains in the extension type register for PCC proof.

Check the entry shape, the sole publisher and the walk. Model each
published entry by its address key. The bucket function is a parameter,
so the theorem applies even to a degenerate hash function. The native
tests cover allocation, synchronization and the platform's memory model.
"""
from __future__ import annotations

import ast
from pathlib import Path

from pcc.proof.extract_root_transfer import validate_bindings

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "runtime/py/py_capi_type_runtime.py"
OUTPUT = ROOT / "proof/cext_registry_source.py"


def _require(value, message):
    if not value:
        raise ValueError("extension type index: " + message)


def _check_contract(module, functions):
    # A matching expression is only meaningful with the same parameters,
    # imports and external callees. Include the public dispatchers as well.
    signatures = {
        "_cext_bucket": ("o", "c_ptr", ""),
        "_cext_registered": ("o", "int", ""),
        "_cext_tag_for_type": ("type_ptr", "int", ""),
        "_cext_chunk": ("table, offset: int, words: int", "int", ""),
        "_cext_registry_reserve": ("index: int", "int", ""),
        "_is_type_object": ("o", "int", ""),
        "pcc_capi_cext_type_slot": ("index: int", "c_ptr", "ptr"),
        "pcc_capi_cext_type_module_slot": ("index: int", "c_ptr", "ptr"),
        "pcc_capi_cext_type_at": ("index: int", "c_ptr", "ptr"),
        "pcc_capi_cext_tag_for": ("type_ptr", "int", "i32"),
        "pcc_capi_is_type_object": ("o", "int", "i32"),
        "pcc_capi_is_type_object_value": ("value", "int", "i64"),
    }
    externs = {
        "pcc_py_gc_minor_graph_lock": "extern('pcc_py_gc_minor_graph_lock', (), c_void)",
        "pcc_py_gc_minor_graph_unlock": "extern('pcc_py_gc_minor_graph_unlock', (), c_void)",
        "calloc_c": "extern('calloc', (c_int64, c_int64), c_ptr)",
        "free_c": "extern('free', (c_ptr,), c_void)",
    }
    expected = {name: ("function", name) for name in signatures}
    expected.update({name: ("other", name) for name in externs})
    for name in ("_static_type_index", "_class_type_tag"):
        expected[name] = ("function", name)
    for owner, imports in (
        ("pcc.extern", ("extern", "c_abi_typed_export", "c_ptr", "c_void", "c_int64")),
        ("pcc.runtime.py.py_abi_constants", ("PY_TYPE_NONE", "PY_TYPE_CEXT_TAG_BASE")),
        ("pcc.unsafe", (
            "atomic_cas_i64", "atomic_load_i32", "atomic_load_i64", "atomic_store_i32",
            "atomic_store_i64", "define_global_i32", "define_global_null_ptr_array",
            "global_addr", "int_to_ptr", "is_tagged_int", "load_i32", "load_ptr", "null",
            "ptr_add", "ptr_eq", "ptr_is_null", "ptr_to_int", "store_i32", "store_ptr",
        )),
    ):
        expected.update({name: (owner, name) for name in imports})
    try:
        validate_bindings(module, expected)
    except ValueError as exc:
        raise ValueError("extension type index: unexpected binding") from exc
    for name, (args, result, abi) in signatures.items():
        fn = functions[name]
        argument = "i64" if args == "index: int" else "ptr"
        decorators = [f"c_abi_typed_export({name!r}, {abi!r}, ({argument!r},))"] if abi else []
        _require(not getattr(fn, "type_params", ()) and ast.unparse(fn.args) == args
                 and fn.returns is not None and ast.unparse(fn.returns) == result
                 and list(map(ast.unparse, fn.decorator_list)) == decorators, "wrong signature for " + name)
    assignments = {ast.unparse(n) for n in module.body if isinstance(n, ast.Assign)}
    for name, call in externs.items():
        _require(f"{name} = {call}" in assignments, "wrong external function " + name)
    definitions = {ast.unparse(n) for n in module.body if isinstance(n, ast.Expr)}
    for suffix, size in (("types", 2048), ("type_buckets", 2048), ("type_chunks", 256),
                         ("type_module_chunks", 256), ("type_modules", 1024)):
        _require(f"define_global_null_ptr_array('pcc_capi_cext_{suffix}', {size})" in definitions,
                 "wrong static extent for " + suffix)
    count = "pcc_capi_cext_type_count"
    initial = f"define_global_i32({count!r}, 0)"
    _require(initial in definitions, "wrong initial count")
    # Apart from its declaration and the validated publication loop, the
    # count may only appear in an acquire load.
    parents = {child: node for node in ast.walk(module) for child in ast.iter_child_nodes(node)}
    declarations = 0
    for node, parent in parents.items():
        if isinstance(node, ast.Constant) and node.value == count:
            if ast.unparse(parent) == initial:
                declarations += 1
                continue
            grandparent = parents[parent]
            if grandparent in functions["_cext_tag_for_type"].body:
                # Its complete statements are validated below.
                continue
            _require(ast.unparse(grandparent) == f"atomic_load_i32(global_addr({count!r}), 0, 'acquire')",
                     "unexpected access to the count")
    _require(declarations == 1, "count must have a single definition")


def translate(source: Path = SOURCE) -> str:
    module = ast.parse(source.read_text(encoding="utf-8"))
    functions = {n.name: n for n in module.body if isinstance(n, ast.FunctionDef)}

    _check_contract(module, functions)

    def lines(name):
        fn = functions[name]
        start = 1 if ast.get_docstring(fn) is not None else 0
        return [ast.unparse(stmt) for stmt in fn.body[start:]]

    # An extra use can take the address of a slot or overwrite an existing
    # link. Reject it even if the unmodified lookup would still typecheck.
    def uses(node_type, key, expected):
        owners = sorted(f.name for f in functions.values() for n in ast.walk(f)
                        if isinstance(n, node_type)
                        and (n.id if node_type is ast.Name else n.value) == key)
        occurrences = sum(isinstance(n, node_type)
                          and (n.id if node_type is ast.Name else n.value) == key
                          for n in ast.walk(module))
        # Each storage name also occurs once in its checked declaration.
        _require(owners == sorted(expected) and occurrences == len(owners) + (node_type is ast.Constant),
                 "unexpected access to " + key)

    uses(ast.Constant, "pcc_capi_cext_type_buckets", ["_cext_bucket"])
    for name, static, chunks in (
        ("pcc_capi_cext_type_slot", "pcc_capi_cext_types", "pcc_capi_cext_type_chunks"),
        ("pcc_capi_cext_type_module_slot", "pcc_capi_cext_type_modules", "pcc_capi_cext_type_module_chunks"),
    ):
        uses(ast.Constant, static, [name])
        uses(ast.Constant, chunks, [name, "_cext_registry_reserve"])
        _require(lines(name) == [
            "if index < 0 or index >= 262144:\n    return null()",
            f"if index < 1024:\n    return ptr_add(global_addr({static!r}), index * 8)",
            f"chunk = int_to_ptr(atomic_load_i64(global_addr({chunks!r}), (index >> 10) * 8, 'acquire'))",
            "if ptr_is_null(chunk):\n    return null()",
            "return ptr_add(chunk, (index & 1023) * 8)",
        ], "invalid registry chunk or slot in " + name)
    uses(ast.Name, "pcc_capi_cext_type_module_slot", [])
    uses(ast.Name, "_cext_bucket", ["_cext_registered", "_cext_tag_for_type"])
    uses(ast.Name, "pcc_capi_cext_type_slot", ["pcc_capi_cext_type_at", "_cext_tag_for_type"])
    _require(lines("pcc_capi_cext_tag_for") == ["return _cext_tag_for_type(type_ptr)"]
             and lines("pcc_capi_is_type_object") == ["return _is_type_object(o)"]
             and lines("pcc_capi_is_type_object_value") == ["return _is_type_object(value)"],
             "disconnected public entry")
    _require(lines("_cext_bucket") == [
        "word: int = ptr_to_int(o) >> 3",
        "bucket: int = (word ^ word >> 11) & 2047",
        "return ptr_add(global_addr('pcc_capi_cext_type_buckets'), bucket * 8)",
    ], "address must select a valid bucket without reading a header")
    _require(lines("pcc_capi_cext_type_at") == [
        "if index < 0 or index >= atomic_load_i32(global_addr('pcc_capi_cext_type_count'), 0, 'acquire'):\n    return null()",
        "slot = pcc_capi_cext_type_slot(index)",
        "if ptr_is_null(slot):\n    return null()",
        "return load_ptr(slot, 0)",
    ], "forward lookup must read the published key")
    _require(lines("_cext_chunk") == [
        "if atomic_load_i64(table, offset, 'acquire') != 0:\n    return 0",
        "chunk = calloc_c(words, 8)",
        "if ptr_is_null(chunk):\n    return -1",
        "if atomic_cas_i64(table, offset, 0, ptr_to_int(chunk), 'acq_rel', 'acquire') != 0:\n    free_c(chunk)",
        "return 0",
    ], "chunk must be allocated once and remain live")
    _require(lines("_cext_registry_reserve") == [
        "if index < 1024:\n    return 0",
        "if index >= 262144:\n    return -1",
        "offset: int = (index >> 10) * 8",
        "if _cext_chunk(global_addr('pcc_capi_cext_type_chunks'), offset, 2048) != 0:\n    return -1",
        "return _cext_chunk(global_addr('pcc_capi_cext_type_module_chunks'), offset, 1024)",
    ], "missing links in a later chunk")
    writer = lines("_cext_tag_for_type")
    _require(len(writer) == 16 and writer[:10] == [
        "if ptr_is_null(type_ptr):\n    return PY_TYPE_NONE",
        "existing: int = atomic_load_i32(type_ptr, 392, 'acquire')",
        "if existing != 0:\n    return existing",
        "limit = global_addr('pcc_capi_cext_type_count')",
        "while True:\n"
        "    count: int = atomic_load_i32(limit, 0, 'acquire')\n"
        "    if _cext_registry_reserve(count) != 0:\n"
        "        return atomic_load_i32(type_ptr, 392, 'acquire')\n"
        "    pcc_py_gc_minor_graph_lock()\n"
        "    existing = atomic_load_i32(type_ptr, 392, 'acquire')\n"
        "    if existing != 0:\n"
        "        pcc_py_gc_minor_graph_unlock()\n"
        "        return existing\n"
        "    if atomic_load_i32(limit, 0, 'acquire') == count:\n"
        "        break\n"
        "    pcc_py_gc_minor_graph_unlock()",
        "tag: int = PY_TYPE_CEXT_TAG_BASE + count",
        "slot = pcc_capi_cext_type_slot(count)",
        "head = _cext_bucket(type_ptr)",
        "store_i32(type_ptr, 12, load_i32(type_ptr, 12) | 1)",
        "store_ptr(slot, 0, type_ptr)",
    ], "wrong key or bucket")
    link = {
        "store_ptr(slot, 8192, int_to_ptr(atomic_load_i64(head, 0, 'acquire')))": "*chain(rest, bucket, at)",
        "store_ptr(slot, 8192, null())": "",
    }.get(writer[10])
    _require(link is not None, "unknown predecessor")
    _require(writer[11:] == [
        "atomic_store_i64(head, 0, ptr_to_int(slot), 'release')",
        "atomic_store_i32(limit, 0, count + 1, 'release')",
        "atomic_store_i32(type_ptr, 392, tag, 'release')",
        "pcc_py_gc_minor_graph_unlock()",
        "return tag",
    ], "incomplete publication")
    _require(lines("_is_type_object") == [
        "if ptr_is_null(o) or is_tagged_int(o):\n    return 0",
        "if _static_type_index(o) >= 0:\n    return 1",
        "if _class_type_tag(o) >= 0:\n    return 1",
        "return _cext_registered(o)",
    ], "walk is disconnected")
    reader = functions["_cext_registered"].body
    _require(len(reader) == 3 and ast.unparse(reader[0]) ==
             "slot = int_to_ptr(atomic_load_i64(_cext_bucket(o), 0, 'acquire'))"
             and ast.unparse(reader[2]) == "return 0", "wrong head or empty result")
    loop = reader[1]
    _require(isinstance(loop, ast.While) and not loop.orelse and len(loop.body) == 2
             and ast.unparse(loop.test) == "not ptr_is_null(slot)"
             and ast.unparse(loop.body[1]) == "slot = load_ptr(slot, 8192)", "wrong walk")
    match = loop.body[0]
    _require(isinstance(match, ast.If) and not match.orelse and len(match.body) == 1
             and ast.unparse(match.test) == "ptr_eq(load_ptr(slot, 0), o)", "wrong equality")
    hit = {"return 0": "False", "return 1": "True"}.get(ast.unparse(match.body[0]))
    _require(hit is not None, "unsupported membership result")
    return TEMPLATE.replace("LINK", link).replace("HIT", hit)


TEMPLATE = '''"""The extension type bucket walk, projected from py_capi_type_runtime.py.

Generated by python -m pcc.proof.extract_cext_registry.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


# The checked expressions use >> 10 and & 1023 on nonnegative indices.
# Both tables store eight-byte entries. Only a type block has a second
# array of links. Its byte displacement is relative to the key slot.
def chunk_offset(index: Nat) -> Nat:
    return (index // 1024) * 8


def slot_offset(index: Nat) -> Nat:
    return (index % 1024) * 8


def link_offset(index: Nat) -> Nat:
    return slot_offset(index) + 8192


def chain(entries: list[Nat], bucket: Fn[Nat, Nat], at: Nat) -> list[Nat]:
    match entries:
        case []:
            return []
        case [key, *rest]:
            if bucket(key) == at:
                return [key, LINK]
            return chain(rest, bucket, at)


def lookup(slots: list[Nat], query: Nat) -> Bool:
    match slots:
        case []:
            return False
        case [key, *rest]:
            return HIT if key == query else lookup(rest, query)
'''


if __name__ == "__main__":
    OUTPUT.write_text(translate(), encoding="utf-8")
