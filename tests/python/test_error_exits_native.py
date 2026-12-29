"""What an operation that raises leaves behind: every operand dies once, the
traceback names each frame, and the exception is the one that was raised."""

import subprocess
import sys

PROGRAM = '''
import sys


class Loud:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        print("del", self.name)

    def method(self, *values, **named):
        raise KeyError(len(values), sorted(named))


def fail(*values, **named):
    raise ValueError(len(values), sorted(named))


def first(value, *rest):
    return value


def operands():
    return fail(Loud("a"), Loud("b"), [Loud("c")], k=Loud("d"))


def nested(depth):
    if depth == 0:
        return fail(Loud("x"), first(Loud("y")))
    return first(Loud("level " + str(depth)), nested(depth - 1))


def method_call(owner):
    kept = Loud("kept")
    return owner.method(Loud("m"), first(owner, Loud("n")), key=kept)


def missing_attribute(owner):
    return first(Loud("before"), owner.absent, Loud("after"))


def missing_item(table):
    return first(Loud("one"), table["none"])


def unhashable(table):
    return {first(Loud("key"), []): 1, "z": table}


def later_operand(owner):
    text = "t"
    return first(Loud("p"), text + 1)


def in_try(depth):
    try:
        return fail(Loud("try " + str(depth)), first(Loud("inner")))
    except ValueError as error:
        print("caught", error)
        if depth:
            return in_try(depth - 1)
        return first(Loud("handler"), fail(Loud("again")))
    finally:
        print("finally", depth)


def values(owner):
    yield first(1, Loud("yielded"))
    yield fail(Loud("generator"), first(Loud("operand")))


def frames(error):
    trace = error.__traceback__
    shown = []
    while trace is not None:
        shown.append((trace.tb_frame.f_code.co_name, trace.tb_lineno))
        trace = trace.tb_next
    return shown


def run(name, action, *values):
    print("==", name)
    try:
        action(*values)
    except Exception as error:
        print(type(error).__name__, error)
        print(frames(error))
    print("done")


def drain(owner):
    for value in values(owner):
        print("value", value)


owner = Loud("owner")
for name, action, argument in (
    ("operands", lambda _: operands(), None), ("nested", nested, 3), ("method", method_call, owner),
    ("attribute", missing_attribute, owner), ("item", missing_item, {}), ("unhashable", unhashable, {}),
    ("later", later_operand, owner), ("try", in_try, 2), ("generator", drain, owner),
):
    run(name, action, argument)
for count in range(2000):
    try:
        nested_quiet = first(count, [count], {}["none"])
    except KeyError:
        pass
print("end")
'''


def _sections(text):
    """Each case with its lines in any order: CPython's traceback keeps the
    frames that the exception left, and with them their arguments, until the
    handler ends."""
    return [sorted(part.splitlines()) for part in text.split("== ")]


def test_an_error_leaves_no_operand_and_names_every_frame(tmp_path, pcc_runtime_archive, python_program_compiler):
    source, program = tmp_path / "exits.py", tmp_path / "exits"
    source.write_text(PROGRAM, encoding="utf-8")
    python_program_compiler(str(source), str(program), backend="self", ir_scaffold_mode="on",
                            runtime_archive=str(pcc_runtime_archive))
    expected, answered = (
        subprocess.run(command, capture_output=True, text=True, timeout=120)
        for command in ([sys.executable, str(source)], [str(program)]))
    assert (expected.returncode, answered.returncode) == (0, 0), expected.stderr + answered.stderr
    assert _sections(answered.stdout) == _sections(expected.stdout)
