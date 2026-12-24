"""Control-flow checks shared by indexed and valueclass import tests."""

import re

from pcc.frontends.python.codegen.freestanding_abi_constants import (
    PY_TYPE_BOOL,
    PY_TYPE_INT,
    PY_TYPE_STR,
)


def without_line_stores(ir_text: str) -> str:
    """``ir_text`` without the stores that record the current source line,
    which can stand between the operands of a call and the call."""
    return re.sub(r"^  store i64 \d+, ptr %activation\.frame[-\w.$]*\n", "", ir_text, flags=re.M)


def _typed_receiver(lines: list[str]) -> str | None:
    """Prove the branch uses the exact tag comparison emitted by the frontend."""
    code = [line.strip() for line in lines if line.strip()]
    branch = re.fullmatch(
        r"br i1 (%[-\w.$]+), label %((str|int)\.\w+)\.exact\.\d+, label %\2\.subclass\.\d+",
        code[-1],
    )
    if branch is None:
        return None
    condition, label, kind = branch.groups()
    tags = (PY_TYPE_STR,) if kind == "str" else (PY_TYPE_INT, PY_TYPE_BOOL)
    # The generator emits a tag read, one equality per tag and an OR for
    # the int/bool pair. Only these definitions can justify a cold edge.
    count = 2 * len(tags) + 1
    if len(code) < count:
        return None
    prefix = "%" + re.escape(label) + r"\.recv\."
    read = re.fullmatch(
        rf"({prefix}tag\.[-\w.$]+) = call i64 (?:\(ptr\) )?@py_obj_type_tag\(ptr (%[-\w.$]+)\)",
        code[-count],
    )
    if read is None:
        return None
    tag, receiver = read.groups()
    predicates = []
    for index, value in enumerate(tags, 1):
        comparison = re.fullmatch(
            rf"({prefix}is{value}\.[-\w.$]+) = icmp eq i64 {re.escape(tag)}, {value}",
            code[index - count],
        )
        if comparison is None:
            return None
        predicates.append(comparison[1])
    if len(tags) == 1:
        return receiver if condition == predicates[0] else None
    if code[-2] != f"{condition} = or i1 {predicates[0]}, {predicates[1]}":
        return None
    return receiver


_DYNAMIC_CALLS = r"py_obj_call\w*|py_valuebox_\w+"


def hot_dynamic_calls(ir_text: str, symbol: str, reported: str = _DYNAMIC_CALLS) -> list:
    """Find dynamic calls on the native path, including inside loops.

    A guarded cross-module void method loads the live method and takes its
    direct native body only for the exact loaded entry; the other branch
    calls the loaded callable so a rebound method keeps Python semantics.
    That branch is the code reachable from ``method.<name>.live_void.dynamic``
    and not from its direct branch. A method on a receiver whose class is only
    a hint compares the live method's native entry with the expected adapter:
    ``method.<name>.checked.direct`` must call that adapter's body, and only
    ``method.<name>.checked.live`` may load and call the receiver's own
    attribute. ``property.<name>.checked`` does the same for a property's
    getter. ``raise C(...)`` constructs the exception
    through the ordinary call protocol (``%raise.construct.*``). Live imports
    need an exact entry guard and a real direct call to the matching body.
    A builtin-typed receiver (``symbol: str``) admits subclass instances, so
    its typed method tests the exact type tag: ``<label>.exact`` keeps the
    native route and only ``<label>.subclass`` loads the receiver's own
    attribute. Code reachable only from that subclass edge is the fallback.
    ``reported`` is the pattern of the runtime entries to report.
    """
    ir_text = without_line_stores(ir_text)
    body = re.search(r"^define [^\n]*@" + re.escape(symbol) + r"\(.*?^}", ir_text, re.M | re.S)
    assert body is not None, symbol
    blocks: dict = {}
    label = ""
    for line in body.group(0).splitlines()[1:]:
        heading = re.match(r"^([\w.$-]+):", line)
        if heading:
            label = heading.group(1)
            blocks[label] = []
        else:
            blocks.setdefault(label, []).append(line)
    successors = {
        name: re.findall(r"label %([\w.$-]+)", "\n".join(lines)) for name, lines in blocks.items()
    }

    def reachable(start: str, skip_edge=None) -> set:
        seen: set = set()
        pending = [start]
        while pending:
            name = pending.pop()
            if name in seen:
                continue
            seen.add(name)
            pending.extend(dest for dest in successors.get(name, ()) if (name, dest) != skip_edge)
        return seen

    fallback: set = set()
    # A loop can revisit the guard from either arm. Cut just its negative
    # edge and keep every block still reachable through another predecessor.
    entry = next(iter(blocks))
    ordinary = reachable(entry)
    for name, lines in blocks.items():
        if len(successors[name]) != 2 or ".import.dynamic." not in successors[name][1]:
            continue
        guard = re.search(
            r"(%[-\w.$]+) = bitcast ptr @(user_[\w.$]+)_native_adapter to ptr\n"
            r"  (%[-\w.$]+) = call i64 (?:\(ptr, ptr\) )?@py_func_slot_has_native_entry"
            r"\(ptr (%[-\w.$]+), ptr \1\)\n"
            r"  (%[-\w.$]+) = icmp ne i64 \3, 0\n"
            r"  br i1 \5, label %([-\w.$]+\.import\.direct\.\d+), label %([-\w.$]+\.import\.dynamic\.\d+)",
            "\n".join(lines),
        )
        if guard is None:
            continue
        direct, dynamic = successors[name]
        assert (direct, dynamic) == guard.group(6, 7)
        cold = ordinary - reachable(entry, (name, dynamic))
        fast = ordinary - reachable(entry, (name, direct))
        assert any("call " in line and "@" + guard[2] + "(" in line
                   for block in fast for line in blocks[block]), direct
        assert any("@py_obj_call_slots(ptr " + guard[4] + "," in line
                   for block in cold for line in blocks[block]), dynamic
        fallback.update(cold)
    for name, lines in blocks.items():
        if len(successors[name]) != 2 or ".subclass." not in successors[name][1]:
            continue
        receiver = _typed_receiver(lines)
        if receiver is None:
            continue
        subclass = successors[name][1]
        cold = ordinary - reachable(entry, (name, subclass))
        loads = {
            match[1] for block in cold for line in blocks[block]
            if (match := re.search(
                rf"(%[-\w.$]+) = call ptr [^@]*@py_obj_load_method\(ptr {re.escape(receiver)},", line
            ))
        }
        assert loads, subclass
        if any(f"@py_obj_call_method(ptr {value}," in line
               for block in cold for line in blocks[block] for value in loads):
            fallback.update(cold)
    for name, lines in blocks.items():
        if len(successors[name]) != 2 or ".checked.live." not in successors[name][1]:
            continue
        guard = re.search(
            r"(%[-\w.$]+) = bitcast ptr @(user_[\w.$]+)_(?:method|property)_native_adapter to ptr\n"
            r"  (%[-\w.$]+) = call i64 (?:\(ptr, ptr, ptr\) )?"
            r"@py_obj_(?:method_has_native_entry|property_has_native_getter)"
            r"\(ptr %[-\w.$]+, [^\n]*(@\.pyattr\.[-\w.$]+)[^\n]*, ptr \1\)\n"
            r"  (%[-\w.$]+) = icmp ne i64 \3, 0\n"
            r"  br i1 \5, label %((?:method|property)\.[-\w.$]+\.checked\.direct\.\d+), "
            r"label %((?:method|property)\.[-\w.$]+\.checked\.live\.\d+)",
            "\n".join(lines),
        )
        if guard is None:
            continue
        direct, live = successors[name]
        assert (direct, live) == guard.group(6, 7)
        cold = ordinary - reachable(entry, (name, live))
        fast = ordinary - reachable(entry, (name, direct))
        assert any(re.search(r"\bcall [^\n]*@" + re.escape(guard[2]) + r"\(", line)
                   for block in fast for line in blocks[block]), direct
        # The other arm must look the same attribute up on the live object.
        assert any(re.search(r"@py_obj_(?:load_method|getattr)\([^\n]*" + re.escape(guard[4]) + r"\b", line)
                   for block in cold for line in blocks[block]), live
        fallback.update(cold)
    for name in blocks:
        guard = re.match(r"(method\..+\.live_void)\.dynamic\.\d+$", name)
        if guard is None:
            continue
        direct = [other for other in blocks if other.startswith(guard.group(1) + ".direct.")]
        assert len(direct) == 1, name
        assert any(re.search(r"\bcall [^\n]*@user_", line) for line in blocks[direct[0]]), name
        fallback |= reachable(name) - reachable(direct[0])
    hot = []
    for name, lines in blocks.items():
        if name in fallback:
            continue
        for line in lines:
            call = re.search(r"\bcall [^\n]*?@(" + reported + r")\(", line)
            if call is None or re.match(r"\s*%raise\.construct\.", line):
                continue
            hot.append((name, call.group(1)))
    return hot
