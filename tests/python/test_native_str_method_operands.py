"""str methods whose operands have no static type.

The runtime answers a call with exact operands without a bound object and
without binding the signature. Every other operand (a subclass, None, another
type, too many) must reach the member that converts it or raises.
"""

import subprocess
import sys
import textwrap

MATRIX = """
    class Text(str):
        def startswith(self, *args):
            return "own", len(args)


    class Plain(str):
        pass


    class Index:
        def __index__(self):
            return 1


    def show(value):
        return type(value).__name__ + " " + repr(value)


    def call(receiver, name, operands):
        try:
            return show(getattr(receiver, name)(*operands))
        except Exception as error:
            return type(error).__name__ + ": " + str(error)


    def typed(text: str, a, b):
        out = []
        for run in (
            lambda: text.startswith(a), lambda: text.endswith(a), lambda: text.find(a), lambda: text.rfind(a),
            lambda: text.count(a), lambda: text.index(a), lambda: text.replace(a, b), lambda: text.join(a),
            lambda: text.partition(a), lambda: text.rpartition(a), lambda: text.split(a), lambda: text.split(a, b),
            lambda: text.rsplit(a, b), lambda: text.strip(a), lambda: text.lstrip(a), lambda: text.rstrip(a),
            lambda: text.removeprefix(a), lambda: text.removesuffix(a), lambda: text.startswith(a, b),
            lambda: text.ljust(a, b), lambda: text.zfill(a),
        ):
            try:
                out.append(show(run()))
            except Exception as error:
                out.append(type(error).__name__ + ": " + str(error))
        return out


    def loose(text, a, b):
        out = []
        for index in range(12):
            try:
                if index == 0:
                    value = text.startswith(a)
                elif index == 1:
                    value = text.endswith(a)
                elif index == 2:
                    value = text.find(a)
                elif index == 3:
                    value = text.count(a)
                elif index == 4:
                    value = text.replace(a, b)
                elif index == 5:
                    value = text.join(a)
                elif index == 6:
                    value = text.partition(a)
                elif index == 7:
                    value = text.split(a, b)
                elif index == 8:
                    value = text.split(a)
                elif index == 9:
                    value = text.removesuffix(a)
                elif index == 10:
                    value = text.rstrip(a)
                else:
                    value = text.rfind(a)
                out.append(show(value))
            except Exception as error:
                out.append(type(error).__name__ + ": " + str(error))
        return out


    OPERANDS = [
        "a", "", "ab", "\\u00e9", "ba", None, 1, True, 2 ** 70, -1, 1.5, b"a", ("a", "x"), (), ("a", 1), (1, "a"),
        ["a", "b"], ["a", 1], ("x", Plain("a")), Plain("a"), Plain(""), Text("a"), Index(), {"a": 1}, iter("ab"),
    ]
    RECEIVERS = ["abcab", "", "a", "\\u00e9a\\u00e9", " a b ", Plain("abcab"), Text("abcab")]
    for receiver in RECEIVERS:
        for a in OPERANDS:
            for b in ("x", 1, None, Plain("yy"), Index(), 2 ** 70):
                if type(a).__name__ == "str_ascii_iterator" or hasattr(a, "__next__"):
                    a = iter("ab")
                print(repr(receiver), type(a).__name__, type(b).__name__, typed(receiver, a, b), loose(receiver, a, b))
    for name in ("startswith", "find", "upper", "nothing", "__len__"):
        print(call("abcab", name, ()), call("abcab", name, ("a",)), call("abcab", name, ("a", 1, 2, 3)))
    """

OWNERS = """
    import gc


    def pick(table, key):
        return table[key]


    def churn(rounds):
        table = {"text": "left-middle-right" * 3, "old": "middle", "new": "center", "sep": "-", "parts": ["a", "b", "c"]}
        total = 0
        for index in range(rounds):
            text = pick(table, "text") + str(index)
            replaced = text.replace(pick(table, "old"), pick(table, "new"))
            pieces = replaced.split(pick(table, "sep"))
            joined = pick(table, "sep").join(pieces)
            head, sep, tail = joined.partition(pick(table, "sep"))
            total += len(joined) + joined.count(pick(table, "new")) + (joined.startswith(pick(table, "text"))) + len(tail)
            total += len(pick(table, "sep").join(pick(table, "parts")))
        return total


    print(churn(4000))
    before = len(gc.get_objects())
    print(churn(4000))
    gc.collect()
    print(len(gc.get_objects()) - before < 50)


    class Loud(str):
        def __del__(self):
            seen.append(str(self))


    seen = []


    def last(text: str, operands):
        return text.startswith(operands.pop()), text.find(operands.pop())


    print(last("abc", [Loud("b"), Loud("ab")]), seen)
    """


def run_both(tmp_path, compiler, archive, program, name):
    source, binary = tmp_path / f"{name}.py", tmp_path / f"{name}.out"
    source.write_text(textwrap.dedent(program), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    compiler(str(source), str(binary), backend="self", runtime_archive=archive)
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stderr) == (0, "")
    return expected.stdout.splitlines(), native.stdout.splitlines()


def test_each_operand_answers_or_raises_as_in_cpython(tmp_path, python_program_compiler, pcc_runtime_archive):
    expected, native = run_both(tmp_path, python_program_compiler, pcc_runtime_archive, MATRIX, "operands")
    assert native == expected


def test_the_operands_keep_their_owners(tmp_path, python_program_compiler, pcc_runtime_archive):
    expected, native = run_both(tmp_path, python_program_compiler, pcc_runtime_archive, OWNERS, "owners")
    assert native == expected
