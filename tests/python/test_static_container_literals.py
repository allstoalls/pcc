"""Static literal emitters share the fixed-layout L1CodeGen host state."""

import os
import subprocess
import sys


PROGRAM = '''
def tables():
    first = {"one": 1, "two": 2}
    second = {"three": 3, "four": 4}
    sequence = [5, 6]
    pair = (7, 8)
    nested = {"outer": [(9, 10), {"inner": 11}]}
    another = ([12, 13], {"last": 14})
    return first, second, sequence, pair, nested, another

def main():
    left = tables()
    right = tables()
    left[4]["outer"][1]["inner"] = 99
    left[5][0].append(15)
    print(left[0]["one"], right[1]["four"], left[2][1], right[3][0])
    print(left[4]["outer"][1]["inner"], right[4]["outer"][1]["inner"])
    print(len(left[5][0]), len(right[5][0]), right[5][1]["last"])
    try:
        raise ValueError("after literals")
    except ValueError as error:
        print(str(error))

main()
'''


def test_static_container_emission_preserves_values_and_fresh_nested_objects(
    tmp_path, monkeypatch, pcc_runtime_archive, python_program_compiler,
):
    monkeypatch.setenv("PCC_STATIC_AGGREGATE", "1")
    source = tmp_path / "static_containers.py"
    source.write_text(PROGRAM)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True,
                              text=True, timeout=10)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "static_containers"
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=10,
                            env=dict(os.environ))
    assert result.returncode == 0, f"{result.stdout}{result.stderr}"
    assert result.stdout == expected.stdout, f"{result.stdout}"


def test_static_container_probe_reaches_each_counter(tmp_path, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_STATIC_AGGREGATE", "1")
    source = tmp_path / "static_containers.py"
    source.write_text(PROGRAM)
    output = tmp_path / "static_containers.ll"
    compile_python(str(source), str(output), backend="self",
                   ir_scaffold_mode="on", emit_llvm_only=True)
    text = output.read_text()
    for name in (".pcc.static.dict.1", ".pcc.static.dict.2", ".pcc.static.list.1",
                 ".pytuple.obj.1", ".pytuple.obj.2", ".pcc.static.agg.dict.1", ".pcc.static.agg.tuple.2"):
        assert "@" + name + " =" in text, name
    monkeypatch.setenv("PCC_STATIC_AGGREGATE", "off")
    plain_output = tmp_path / "plain_containers.ll"
    compile_python(str(source), str(plain_output), backend="self",
                   ir_scaffold_mode="on", emit_llvm_only=True)
    assert "@.pcc.static.agg." not in plain_output.read_text()


def _descriptor_host(expr_text):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift

    module = parse_and_lift("table = " + expr_text + "\n", "table.py", "table")
    host = L1CodeGen(module, ir_scaffold_mode="on")
    return host, module.body[0].value


def test_static_nested_descriptor_has_one_accumulator(monkeypatch):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.codegen.literal_lowering import _CSTR, _I64
    from pcc.ir.compat import ir

    host, expr = _descriptor_host(
        '("start", {"left": [None, True, False, -7], "right": (9, "tail")})'
    )
    original = L1CodeGen._static_aggregate_words
    visits = []

    def counted(self, node):
        visits.append(node)
        return original(self, node)

    monkeypatch.setattr(L1CodeGen, "_static_aggregate_words", counted)
    words = host._static_aggregate_words(expr)
    assert visits == [expr]  # the descriptor list is allocated once, not at every node
    assert list(host._str_obj_pool) == ["start", "left", "right", "tail"]

    def number(value):
        return str(ir.Constant(_I64, value).inttoptr(_CSTR))

    def string(value):
        return str(host._str_obj_pool[value].bitcast(_CSTR))

    expected = [
        number(4), number(5), string("start"), number(2), number(5),
        string("left"), number(6), number(9), number(10), number(14),
        number(12), number(-13), string("right"),
        str(host._tuple_obj_pool[("tuple", ("int", 9), ("str", "tail"))].bitcast(_CSTR)),
    ]
    assert list(map(str, words)) == expected
    again = host._static_aggregate_words(expr)
    assert again is not words
    assert list(map(str, again)) == expected


def test_static_nested_descriptor_failure_retains_original_literal_order():
    for expr_text in (
        '("before", {"key": [1, len("dynamic"), "after"]})',
        '("before", {"key": 1, **mapping, "after": 2})',
        '("before", {"key": [], "after": 2})',
        '("before", {"key": [1, 1267650600228229401496703205376, "after"]})',
    ):
        host, expr = _descriptor_host(expr_text)
        assert host._static_aggregate_words(expr) is None
        # No later strings are pooled after rejection, and the already visited
        # prefix remains in encounter order, just as in the general lowering.
        assert list(host._str_obj_pool) == ["before", "key"]
        # A discarded partial descriptor cannot affect later independent
        # descriptor construction on the same lowering host.
        _, accepted = _descriptor_host('("key", [2])')
        words = host._static_aggregate_words(accepted)
        assert words is not None
        assert len(words) == 6
        assert list(host._str_obj_pool) == ["before", "key"]


def test_large_descriptor_reuses_only_exact_numeric_words(monkeypatch):
    from collections import Counter
    from pcc.frontends.python.codegen.literal_lowering import _CSTR
    from pcc.ir.compat import ir

    # Lists: a tuple of constants is one word, the address of its object.
    item = '[-4611686018427387904, 4611686018427387903, None, True, False, "s"]'
    host, expr = _descriptor_host("(" + ",".join([item] * 256) + ",)")
    original = ir.Constant.inttoptr
    calls = Counter()

    def counted(self, target):
        calls[self.value] += 1
        return original(self, target)

    monkeypatch.setattr(ir.Constant, "inttoptr", counted)
    words = host._static_aggregate_words(expr)
    assert words is not None
    assert len(words) == 2 + 256 * 8
    expected_bits = {4, 6, 513, 13, -9223372036854775807, 9223372036854775807, 10, 14, 12}
    assert calls == Counter({bits: 1 for bits in expected_bits})
    # All value words, including the most negative and positive tagged
    # signed values, retain the exact prior spelling and descriptor order.
    expected_item = [
        "inttoptr (i64 6 to ptr)",
        "inttoptr (i64 13 to ptr)",
        "inttoptr (i64 -9223372036854775807 to ptr)",
        "inttoptr (i64 9223372036854775807 to ptr)",
        "inttoptr (i64 10 to ptr)",
        "inttoptr (i64 14 to ptr)",
        "inttoptr (i64 12 to ptr)",
        str(host._str_obj_pool["s"].bitcast(_CSTR)),
    ]
    assert list(map(str, words[2:])) == expected_item * 256
    assert list(host._str_obj_pool) == ["s"]
    calls.clear()
    again = host._static_aggregate_words(expr)
    assert calls == Counter({bits: 1 for bits in expected_bits})
    assert again is not words and again[0] is not words[0]
    assert list(map(str, again)) == list(map(str, words))

    # Below the admission threshold, no memo is installed.
    calls.clear()
    small_host, small_expr = _descriptor_host("(" + item + "," + item + ")")
    small = small_host._static_aggregate_words(small_expr)
    assert small is not None
    assert calls[4] == 1
    assert calls[6] == calls[10] == 2


def test_large_descriptor_numeric_memo_stops_admitting_at_bound(monkeypatch):
    from collections import Counter
    from pcc.ir.compat import ir

    items = list(range(4100)) + [0, 4099, 4099]
    host, expr = _descriptor_host("(" + ",".join(map(str, items)) + ",)")
    original = ir.Constant.inttoptr
    calls = Counter()

    def counted(self, target):
        calls[self.value] += 1
        return original(self, target)

    monkeypatch.setattr(ir.Constant, "inttoptr", counted)
    words = host._static_aggregate_words(expr)
    assert words is not None
    assert len(words) == len(items) + 2
    assert calls[1] == 1  # already-admitted low value still hits
    assert calls[8199] == 3  # later unique value stays uncached
    assert list(map(str, words[2:])) == [
        "inttoptr (i64 " + str((i << 1) | 1) + " to ptr)" for i in items
    ]


def test_empty_dict_descriptor_real_goto_and_rejected_side_effects():
    import ast
    from pathlib import Path
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift

    path = Path(__file__).resolve().parents[2] / "pcc/frontends/c/parse/c_parsetab.py"
    original = path.read_text()
    stmt = next(row for row in ast.parse(original).body
                if isinstance(row, ast.AnnAssign) and row.target.id == "GOTO")
    literal = ast.get_source_segment(original, stmt.value)
    host, expr = _descriptor_host(literal)
    words = host._static_aggregate_words(expr)
    # Real table, not a synthetic replacement of its empty rows.
    pairs = len(stmt.value.keys) + sum(len(row.keys) for row in stmt.value.values)
    empty = sum(not row.keys for row in stmt.value.values)
    assert empty > 0
    assert len(words) == 2 * (1 + len(stmt.value.values)) + 2 * pairs - len(stmt.value.values)
    rendered = list(map(str, words))
    assert sum(a == "inttoptr (i64 2 to ptr)" and b == "inttoptr (i64 1 to ptr)"
               for a, b in zip(rendered, rendered[1:])) == empty
    module = parse_and_lift("table = " + literal + "\n", "table.py", "table")
    ir = str(L1CodeGen(module, ir_scaffold_mode="on").generate(module))
    calls = [line for line in ir.splitlines() if "call " in line]
    assert sum("@py_static_aggregate_build(" in line for line in calls) == 1
    assert not any("@py_dict_set(" in line for line in calls)

    host, expr = _descriptor_host('{"early": {}, "bad": make(), "late": 42}')
    assert host._static_aggregate_words(expr) is None
    assert list(host._str_obj_pool) == ["early", "bad"]
    # Top-level {} is still the normal small literal (two words are below
    # the static aggregate admission threshold); only nested empties benefit.
    host, expr = _descriptor_host("{}")
    assert len(host._static_aggregate_words(expr)) == 2
    module = parse_and_lift("table = {}\n", "table.py", "table")
    ir = str(L1CodeGen(module, ir_scaffold_mode="on").generate(module))
    assert any("call " in line and "@py_dict_new_presized(i64 0)" in line for line in ir.splitlines())
    assert not any("call " in line and "@py_static_aggregate_build(" in line for line in ir.splitlines())


EMPTY_ROWS_PROGRAM = """
def tables():
    return {"first": {}, "second": {}, "inside": ({"deep": {}}, {})}

def main():
    left = tables()
    right = tables()
    print(left["first"] is left["second"], left["first"] is right["first"])
    print(left["inside"][0]["deep"] is left["inside"][1])
    left["first"]["x"] = 42
    left["inside"][0]["deep"]["y"] = 9
    print(left["first"]["x"], len(left["second"]), len(right["first"]))
    print(left["inside"][0]["deep"]["y"], len(left["inside"][1]), len(right["inside"][0]["deep"]))
    events = []
    def dynamic():
        events.append(1)
        return {}
    try:
        mixed = {"empty": {}, "dynamic": dynamic(), "error": 1 // 0}
    except ZeroDivisionError:
        print(events)

main()
"""


def test_static_nested_empty_dicts_native_matches_reference(
    tmp_path, monkeypatch, pcc_runtime_archive, python_program_compiler,
):
    monkeypatch.setenv("PCC_STATIC_AGGREGATE", "1")
    source = tmp_path / "empty_rows.py"
    source.write_text(EMPTY_ROWS_PROGRAM)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True,
                              text=True, timeout=10)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "empty_rows"
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=10)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, "")


def test_static_aggregate_runtime_empty_dict_capacity_identity_and_failure_cleanup():
    """Execute the actual descriptor walker and partial-parent cleanup with
    a small owning-reference model; no native runtime or allocator is substituted
    in the separate native differential test."""
    import ast
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_dict.py"
    names = {"_static_agg_header_kind", "_static_agg_element", "_static_agg_dict",
             "_static_agg_sequence", "_static_agg_at"}

    class Model:
        def __init__(self, fail=0):
            self.fail = fail
            self.allocations = 0
            self.handles, self.refs, self.capacity, self.slots = {}, {}, {}, {}
            self.next_slot = 100000
            self.pending = object()
            self.saved_pending = self.pending
            self.ns = {
                "ptr_to_int": int, "untag_int": lambda value: value >> 1,
                "load_ptr": self.load, "load_i64": self.load,
                "store_ptr": self.store, "store_i64": self.store,
                "stack_alloc": self.stack, "null": lambda: None,
                "ptr_is_null": lambda value: int(value is None),
                "py_dict_new": lambda: self.allocate({}, 8),
                "py_dict_new_presized": self.presized,
                "py_tuple_new": lambda count: self.allocate([None] * count, count),
                "py_list_new": lambda count: self.allocate([], count),
                "py_dict_set": self.set, "py_tuple_set_item": self.set,
                "py_list_append": self.append, "py_decref": self.drop,
                "global_load_ptr": lambda name: name,
            }
            module = ast.parse(path.read_text())
            tree = ast.Module(body=[node for node in module.body
                                   if isinstance(node, ast.FunctionDef) and node.name in names],
                              type_ignores=[])
            exec(compile(tree, str(path), "exec"), self.ns)

        def stack(self, size):
            self.next_slot += size + 16
            return self.next_slot

        def load(self, ptr, off):
            return ptr[off // 8] if isinstance(ptr, list) else self.slots[ptr + off]

        def store(self, ptr, off, value):
            self.slots[ptr + off] = value

        def allocate(self, value, capacity):
            self.allocations += 1
            if self.allocations == self.fail:
                return None
            handle = 64 * self.allocations
            self.handles[handle] = value
            self.refs[handle] = 1
            self.capacity[handle] = capacity
            return handle

        def presized(self, count):
            assert count == 0
            return self.allocate({}, 4)

        def retain(self, value):
            if value in self.refs:
                self.refs[value] += 1

        def set(self, parent, key, value):
            self.retain(value)
            self.handles[parent][key] = value

        def append(self, parent, value):
            self.retain(value)
            self.handles[parent].append(value)

        def drop(self, value):
            if value not in self.refs:
                return
            self.refs[value] -= 1
            if self.refs[value] != 0:
                return
            del self.refs[value]
            contents = self.handles.pop(value)
            self.capacity.pop(value)
            for child in contents.values() if isinstance(contents, dict) else contents:
                self.drop(child)

        def build(self, desc):
            slot = self.stack(8)
            self.store(slot, 0, 0)
            result = self.ns["_static_agg_at"](desc, slot)
            assert self.pending is self.saved_pending
            return result

    # Outer dict two key/value pairs; two empty dicts use separate capacity-4
    # owners, never a shared singleton. A second build has distinct children.
    desc = [2, 5, 3, 2, 1, 5, 2, 1]
    model = Model()
    left = model.build(desc)
    right = model.build(desc)
    handles = [model.handles[root][key] for root in (left, right) for key in (3, 5)]
    assert len(set(handles)) == 4
    assert all(model.capacity[handle] == 4 for handle in handles)
    model.set(handles[0], 7, 85)
    assert model.handles[handles[0]] == {7: 85}
    assert all(model.handles[handle] == {} for handle in handles[1:])
    model.drop(left); model.drop(right)
    assert model.refs == model.handles == {}

    # Outer dict, tuple, and list each contain the first initialized empty
    # dict before the second nested allocation fails. Every prior owner is
    # released; the inherited pending-error identity is untouched.
    for words in (desc, [4, 5, 2, 1, 2, 1], [6, 5, 2, 1, 2, 1]):
        for failure in (1, 2, 3):
            model = Model(fail=failure)
            assert model.build(words) is None
            assert model.refs == model.handles == {}

    # The generated LR table itself has hundreds of independent empty rows.
    # Walk its exact original AST constants with the same runtime descriptor
    # grammar, using distinct synthetic immortal addresses for string leaves.
    # path = root/pcc/runtime/py/py_dict.py, parents[2] = pcc
    original = path.parents[2] / "frontends/c/parse/c_parsetab.py"
    table = ast.parse(original.read_text())
    goto = next(ast.literal_eval(row.value) for row in table.body
                if isinstance(row, ast.AnnAssign) and row.target.id == "GOTO")
    intern = {}
    def word(value):
        if type(value) is int:
            return (value << 1) | 1
        assert type(value) is str
        return intern.setdefault(value, 10_000_000 + 64 * len(intern))

    words = [2, (len(goto) << 1) | 1]
    for state, row in goto.items():
        words.extend([word(state), 2, (len(row) << 1) | 1])
        for name, target in row.items():
            words.extend([word(name), word(target)])
    model = Model()
    root = model.build(words)
    empty = [model.handles[root][word(state)] for state, row in goto.items() if not row]
    assert len(empty) > 100 and len(set(empty)) == len(empty)
    assert all(model.capacity[handle] == 4 for handle in empty)
    model.set(empty[0], word("new"), word(42))
    assert all(model.handles[handle] == {} for handle in empty[1:])
    model.drop(root)
    assert model.refs == model.handles == {}
