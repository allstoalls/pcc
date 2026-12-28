from __future__ import annotations

import re

from pcc.frontends.python.pipeline import compile_python


def test_str_join_pins_sequence_across_allocating_runtime_call(tmp_path):
    src = tmp_path / "str_join_root.py"
    out = tmp_path / "str_join_root.ll"
    src.write_text(
        "def join_parts(sep: str, parts: list[str]) -> str:\n"
        "    return sep.join(parts)\n",
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        backend="self",
        ir_scaffold_mode="on",
        emit_llvm_only=True,
    )
    ir_text = out.read_text(encoding="utf-8")
    match = re.search(
        r"define[^@]*@user_str_join_root_join_parts\([^)]*\) \{(?P<body>.*?)\n\}",
        ir_text,
        re.DOTALL,
    )
    assert match is not None, ir_text
    body = match.group("body")

    # Both operands are read from their roots for the call; the result is
    # published in its own root before anything else can run.
    call = re.search(
        r"%(\S+) = load ptr, ptr %(\S+)\n\s+%(\S+) = load ptr, ptr %(\S+)\n"
        # The running frame notes its line; that runs no other code.
        r"(?:\s+store i64 \d+, ptr %activation\.frame\.\d+\n)?"
        r"\s+%(\S+) = call ptr \(ptr, ptr\) @py_str_join\(ptr %\1, ptr %\3\)\n"
        r"\s+store ptr %\5, ptr %(\S+)\n",
        body,
    )
    assert call is not None, body
    separator, items, result = call.group(2), call.group(4), call.group(6)
    assert len({separator, items, result}) == 3
    entered = re.search(
        r"@pcc_gc_frame_enter_lifo_local(?:_mapped)?\(ptr @\.pcc\.gc\.frame\.map\.\d+, " + f"ptr %{re.escape(result)}\\)", body)
    assert entered is not None and entered.start() < call.start(), result
    # Each operand is read in the place where its parameter is kept: a slot of
    # the function's frame of borrowed roots, which is entered before the call.
    frames = set()
    for root in (separator, items):
        slot = re.search(rf"%{re.escape(root)} = getelementptr \[2 x ptr\], ptr %(\S+), i32 0, i32 [01]\n", body)
        assert slot is not None and slot.start() < call.start(), root
        frames.add(slot.group(1))
        assert f"store ptr null, ptr %{root}" not in body and f"@pcc_gc_store_root(ptr %{root}, ptr null)" not in body, root
    frame, = frames
    enters = re.search(r"@pcc_gc_frame_enter_local\(ptr @\.pcc\.gc\.frame\.map\.fn\.borrowed\.\d+, " + f"ptr %{re.escape(frame)}\\)", body)
    assert enters is not None and enters.start() < call.start(), frame
    # The block of the call does not leave that frame before the result is in its root.
    block_start = max(body.rfind(":\n", 0, call.start()), 0)
    assert "@pcc_gc_frame_leave" not in body[block_start:call.end()]
