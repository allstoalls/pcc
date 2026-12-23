from __future__ import annotations

import re
import subprocess
import textwrap


def _function_body(ir_text: str, suffix: str) -> str:
    """The body of the one function whose symbol ends in ``suffix``."""
    match = re.search(
        r"^define[^\n]*@user_[^\n( ]*" + re.escape(suffix) + r"\([^\n]*\{\n(.*?)^\}",
        ir_text,
        re.S | re.M,
    )
    assert match is not None, suffix
    return match.group(1)


def _frame_root(body: str, name: str, *, borrowed: bool = False) -> str:
    """The slot called ``name``, checked to be a one-slot GC frame root that
    every way out of the function leaves again."""
    frame_map = r"@\.pcc\.gc\.frame\.map" + (r"\.borrowed" if borrowed else "") + r"\.1"
    entered = re.findall(
        r"@pcc_gc_frame_enter\w*\(ptr " + frame_map + r", ptr (%" + re.escape(name) + r"[.\d]*)\)",
        body,
    )
    assert len(entered) == 1, (name, body)
    slot = re.escape(entered[0])
    assert re.search(r"@pcc_gc_frame_leave\w*\(ptr " + slot + r"\)", body), (name, body)
    return entered[0]


def test_owned_object_locals_are_registered_as_gc_frame_roots(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "owned_root.py"
    out = tmp_path / "owned_root.ll"
    src.write_text(
        textwrap.dedent("""
        def make_value() -> int:
            xs = []
            ys = [xs]
            return len(ys)

        print(make_value())
        """).lstrip(),
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    ir_text = out.read_text(encoding="utf-8")

    assert "gc.frame.map = alloca" not in ir_text
    body = _function_body(ir_text, "make_value")
    for name in ("xs.addr", "ys.addr"):
        slot = _frame_root(body, name)
        # Clearing the root releases the object it owns.
        assert f"@pcc_gc_store_root(ptr {slot}, ptr null)" in body, body


def test_borrowed_class_method_parameters_are_rooted_before_calls(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "method_parameter_roots.py"
    out = tmp_path / "method_parameter_roots.ll"
    src.write_text(
        textwrap.dedent("""
        def normalize(value: str) -> str:
            return value

        class Registry:
            def register(self, namespace: str) -> str:
                namespace = normalize(namespace)
                return namespace
        """).lstrip(),
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    ir_text = out.read_text(encoding="utf-8")
    body = _function_body(ir_text, "Registry_register")
    before_call = body[: body.index("@user_method_parameter_roots_normalize")]
    for name in ("self", "namespace"):
        slot = _frame_root(body, name + ".addr", borrowed=True)
        assert re.search(r"@pcc_gc_frame_enter\w*\([^\n]*" + re.escape(slot) + r"\)", before_call), body


def test_owned_module_global_is_rooted_before_attribute_publication(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "module_global_publish_root.py"
    out = tmp_path / "module_global_publish_root.ll"
    src.write_text(
        "DUMMY = lambda data: data\n",
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    ir_text = out.read_text(encoding="utf-8")

    slot = r"ptr @\.modvar\.module_global_publish_root\.DUMMY"
    entered = re.search(r"@pcc_gc_frame_enter\(ptr @\.pcc\.gc\.frame\.map\.1, " + slot + r"\)", ir_text)
    stored = re.search(r"@pcc_gc_store_root\(" + slot + r", ptr (%[\w.]+)\)", ir_text)
    assert entered is not None and stored is not None, ir_text
    published = re.search(
        r"@py_module_attr_set\([^\n]*@\.pyattr\.DUMMY,[^\n]*ptr " + re.escape(stored[1]) + r"\)", ir_text
    )
    assert published is not None, ir_text
    assert entered.start() < stored.start() < published.start(), ir_text


def test_borrowed_module_global_default_is_not_released_after_signature_store(
    tmp_path,
):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "borrowed_module_global_default.py"
    out = tmp_path / "borrowed_module_global_default.ll"
    src.write_text(
        textwrap.dedent("""
        DUMMY = lambda data: data

        def transform(data=DUMMY):
            return data

        print(transform("ok"))
        """).lstrip(),
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    ir_text = out.read_text(encoding="utf-8")

    # The default is copied into an operand root of its own, so clearing that
    # root after the store cannot release the module global's reference.
    copied = re.search(
        r"@pcc_gc_root_copy\w*\(ptr (?P<root>%func\.default\.operand[\w.]*), ptr "
        r"@\.modvar\.borrowed_module_global_default\.DUMMY\b",
        ir_text,
    )
    assert copied is not None, ir_text
    root = re.escape(copied["root"])
    loaded = re.search(r"(?P<value>%[\w.]+) = load ptr, ptr " + root + r"\n", ir_text)
    assert loaded is not None, ir_text
    value = re.escape(loaded["value"])
    assert re.search(r"call void [^\n]*@py_tuple_set_item\([^\n]*ptr " + value + r"\)", ir_text), ir_text
    assert not re.search(r"@pcc_gc_release\w*\(ptr " + value + r"\)", ir_text), ir_text
    assert re.search(r"@pcc_gc_store_root\(ptr " + root + r", ptr null\)", ir_text), ir_text


def test_native_with_open_file_is_an_owned_gc_frame_root(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "native_with_file_root.py"
    out = tmp_path / "native_with_file_root.ll"
    src.write_text(
        textwrap.dedent("""
        def write_value(path: str) -> None:
            with open(path, "w", encoding="utf-8") as f:
                f.write("value")
        """).lstrip(),
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    ir_text = out.read_text(encoding="utf-8")

    body = _function_body(ir_text, "write_value")
    slot = _frame_root(body, "f.addr")
    assert "f.owned" in body
    assert f"@pcc_gc_store_root(ptr {slot}, ptr null)" in body, body


def test_dynamic_for_iterator_is_an_owned_gc_frame_root(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "dynamic_for_iterator_root.py"
    out = tmp_path / "dynamic_for_iterator_root.ll"
    src.write_text(
        textwrap.dedent("""
        def consume(values) -> int:
            total: int = 0
            for value in values:
                total = total + 1
            return total
        """).lstrip(),
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    ir_text = out.read_text(encoding="utf-8")

    from tests.owned_ir_validation import verify_ir_text
    from tests.python.iterator_root_contract import assert_iterator_owner, parsed_root_contract

    module = verify_ir_text(ir_text)
    function = next(fn for fn in module.functions if fn.name.startswith("user_") and fn.name.endswith("consume"))
    roots = parsed_root_contract(module, function)
    owner = next(name for name in roots.allocas if name.startswith("for.obj.iter.root."))
    assert_iterator_owner(roots, owner, private=True)
    roots.assert_frame_exits(exact_abi=True)


def test_dynamic_for_target_replaces_an_owned_gc_frame_root(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "dynamic_for_target_root.py"
    out = tmp_path / "dynamic_for_target_root.ll"
    src.write_text(
        textwrap.dedent("""
        def consume(values) -> int:
            total: int = 0
            for value in values:
                total = total + len(str(value))
            return total
        """).lstrip(),
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    ir_text = out.read_text(encoding="utf-8")

    from tests.owned_ir_validation import verify_ir_text
    from tests.python.iterator_root_contract import assert_iterator_owner, assert_iterator_target, parsed_root_contract

    module = verify_ir_text(ir_text)
    function = next(fn for fn in module.functions if fn.name.startswith("user_") and fn.name.endswith("consume"))
    roots = parsed_root_contract(module, function)
    owner = next(name for name in roots.allocas if name.startswith("for.obj.iter.root."))
    item = assert_iterator_owner(roots, owner, private=True)
    assert_iterator_target(roots, item)
    roots.assert_frame_exits(exact_abi=True)


def test_temporary_gc_roots_use_lifo_frame_api(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "lifo_temp_roots.py"
    out = tmp_path / "lifo_temp_roots.ll"
    src.write_text(
        textwrap.dedent("""
        def make_list() -> list[int]:
            return [1, 2, 3]

        def use_call() -> int:
            xs = make_list()
            print(xs, make_list())
            return len(xs)

        print(use_call())
        """).lstrip(),
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    ir_text = out.read_text(encoding="utf-8")

    # A returned object crosses the epilogue in a LIFO root, entered and left.
    literal = _function_body(ir_text, "make_list")
    entered = re.findall(r"@pcc_gc_frame_enter_lifo\w*\([^\n]*ptr (%[\w.]+)\)", literal)
    assert any(slot.startswith("%ret.shared") for slot in entered), literal
    for slot in entered:
        assert re.search(r"@pcc_gc_frame_leave_lifo\w*\(ptr " + re.escape(slot) + r"\)", literal), slot

    # The print arguments' tuple has a slot in the function's one temporary group.
    body = _function_body(ir_text, "use_call")
    group = re.search(
        r"@pcc_gc_frame_enter_local\w*\(ptr @\.pcc\.gc\.frame\.map\.fn\.owned[.\d]*, ptr (%[\w.]+)\)", body
    )
    assert group is not None, body
    assert re.search(r"%pr\.args\.tmp\.root[.\d]* = getelementptr [^\n]*ptr " + re.escape(group[1]), body), body
    left = re.findall(r"@pcc_gc_frame_leave_local\w*\(ptr " + re.escape(group[1]) + r"\)", body)
    assert len(left) >= 2, body
    assert "pr.args.frame.value" in body


def test_owned_local_cleanup_release_reads_through_gc_barrier(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "owned_cleanup_barrier.py"
    out = tmp_path / "owned_cleanup_barrier.ll"
    src.write_text(
        textwrap.dedent("""
        def make_value() -> int:
            xs = []
            return 1

        print(make_value())
        """).lstrip(),
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    ir_text = out.read_text(encoding="utf-8")

    body = _function_body(ir_text, "make_value")
    slot = _frame_root(body, "xs.addr")
    blocks = re.findall(r"^xs\.owned\.release[^:\n]*:\n(.*?)\n\n", body, re.S | re.M)
    assert blocks, body
    for block in blocks:
        # The root store reads the slot itself: no stale load feeds a release.
        assert f"@pcc_gc_store_root(ptr {slot}, ptr null)" in block, block
        assert f"load ptr, ptr {slot}" not in block, block
        assert "@pcc_gc_release" not in block, block


def test_string_subscript_assignment_is_owned_local_in_raw_scaffold(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "subscript_owned_root.py"
    out = tmp_path / "subscript_owned_root.ll"
    src.write_text(
        textwrap.dedent("""
        def pick(raw: str) -> str:
            c = raw[0]
            return c

        print(pick("x"))
        """).lstrip(),
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    ir_text = out.read_text(encoding="utf-8")

    body = _function_body(ir_text, "pick")
    assert "c.owned" in body
    _frame_root(body, "c.addr")
    _frame_root(body, "raw.addr", borrowed=True)


def test_owned_object_roots_are_left_on_function_error_exit(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "owned_root_err_exit.py"
    out = tmp_path / "owned_root_err_exit.ll"
    src.write_text(
        textwrap.dedent("""
        def callee() -> int:
            return 1

        def make_value() -> int:
            xs = []
            return callee()

        print(make_value())
        """).lstrip(),
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    ir_text = out.read_text(encoding="utf-8")

    body = _function_body(ir_text, "make_value")
    slot = _frame_root(body, "xs.addr")
    err_exit = body[body.index("err.exit:"):]
    active = re.search(r"(%[\w.]+) = select i1 [^\n]*ptr " + re.escape(slot) + r", ptr %err\.empty\.owner", err_exit)
    assert active is not None, err_exit
    cleared = err_exit.index(f"@pcc_gc_store_root(ptr {active[1]}, ptr null)")
    left = re.search(r"@pcc_gc_frame_leave\w*\(ptr " + re.escape(slot) + r"\)", err_exit)
    assert left is not None and cleared < left.start() < err_exit.index("ret ptr null"), err_exit


def _assert_inner_concat_is_rooted_across_outer(body: str) -> None:
    """The inner string's root holds it from the first + to after the second."""
    concats = [m.start() for m in re.finditer(r"= call ptr [^\n]*@(?:py_obj_add|py_str_concat)\(", body)]
    assert len(concats) == 2, body
    root = re.search(
        r"@pcc_gc_frame_enter\w*\(ptr @\.pcc\.gc\.frame\.map\.1, ptr (%binary\.object\.left\.result[\w.]*)\)", body
    )
    assert root is not None and root.start() < concats[0], body
    slot = re.escape(root[1])
    stored = re.search(r"store ptr %[\w.]+, ptr " + slot + r"\n", body[concats[0]:concats[1]])
    assert stored is not None, body
    cleared = body.index(f"@pcc_gc_store_root(ptr {root[1]}, ptr null)")
    assert cleared > concats[1], body


def test_owned_nested_string_binop_operand_is_rooted_across_outer_concat(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "nested_string_binop_root.py"
    out = tmp_path / "nested_string_binop_root.ll"
    src.write_text(
        textwrap.dedent("""
        def has_method(top_level_func_names: list[str], class_name: str, method_name: str) -> int:
            if class_name + "_" + method_name in top_level_func_names:
                return 1
            return 0
        """).lstrip(),
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    ir_text = out.read_text(encoding="utf-8")

    body = _function_body(ir_text, "has_method")
    _assert_inner_concat_is_rooted_across_outer(body)


def test_owned_nested_string_binop_argument_is_rooted_across_list_append(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "nested_string_binop_append_root.py"
    out = tmp_path / "nested_string_binop_append_root.ll"
    src.write_text(
        textwrap.dedent("""
        def collect_arg(class_name: str, method_name: str) -> int:
            arg_parts: list[str] = []
            arg_parts.append(class_name + " " + method_name)
            return len(arg_parts)
        """).lstrip(),
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    ir_text = out.read_text(encoding="utf-8")

    body = _function_body(ir_text, "collect_arg")
    _assert_inner_concat_is_rooted_across_outer(body)
    append = re.search(r"@py_list_append\(ptr %[\w.]+, ptr (%[\w.]+)\)", body)
    assert append is not None, body
    # The appended value is read from its own root, cleared after the append.
    root = re.search(r"@pcc_gc_store_root\(ptr (%list\.item\.tmp\.root[\w.]*), ptr %call\.slot\.take", body)
    assert root is not None and root.start() < append.start(), body
    assert re.search(re.escape(append[1]) + r"[\w.]*slot = select [^\n]*ptr " + re.escape(root[1]), body), body
    assert f"@pcc_gc_store_root(ptr {root[1]}, ptr null)" in body[append.end():], body


def test_explicit_collect_preserves_live_owned_object_local(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "owned_root_runtime.py"
    exe = tmp_path / "owned_root_runtime.out"
    src.write_text(
        textwrap.dedent("""
        from pcc.extern import extern, c_int32, c_int64

        pcc_gc_collect = extern("pcc_gc_collect", (c_int32,), c_int64)

        def live_collect() -> int:
            xs = [41, 1]
            pcc_gc_collect(0)
            return xs[0] + xs[1]

        def main() -> None:
            print(live_collect())

        if __name__ == "__main__":
            main()
        """).lstrip(),
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "42"
