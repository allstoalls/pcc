"""Integer and text arguments of builtin methods: their range and their errors.

An integer outside the machine range was the nearest end of it, so
``text.split(" ", 2 ** 70)`` split without a limit and ``b"".zfill(-2 ** 70)``
wrote outside its buffer. Replacing the empty string did nothing, and an error
about None named NoneType.
"""

import subprocess
import sys
import textwrap

import pytest

COMMON = '''
    def dyn(value):
        return value


    def show(label, run):
        try:
            print(label, repr(run())[:80])
        except Exception as error:
            print(label, type(error).__name__, error)
'''

INTEGERS = COMMON + '''

    class Index:
        def __index__(self):
            return 2 ** 70


    for name, value in (("big", dyn(2 ** 70)), ("neg", dyn(-2 ** 70)), ("index", dyn(Index()))):
        text, data, items, pair = dyn("a b c"), dyn(b"a b c"), dyn([1, 2, 3]), dyn((1, 2))
        for label, run in (
            ("split", lambda: text.split(" ", value)), ("rsplit", lambda: text.rsplit(" ", value)),
            ("split first", lambda: text.split("", value)), ("zfill", lambda: text.zfill(value)),
            ("ljust", lambda: text.ljust(value)), ("center", lambda: text.center(value)),
            ("replace", lambda: text.replace("a", "b", value)), ("find", lambda: text.find("b", value)),
            ("slice", lambda: text[:value]), ("list slice", lambda: items[value:]),
            ("item", lambda: text[value]), ("list item", lambda: items[value]),
            ("tuple item", lambda: pair[value]), ("bytes item", lambda: data[value]),
            ("pop", lambda: items.pop(value)), ("tuple index", lambda: pair.index(2, value)),
            ("bytes split", lambda: data.split(b" ", value)), ("bytes zfill", lambda: data.zfill(value)),
            ("bytes replace", lambda: data.replace(b"a", b"b", value)), ("bytes ljust", lambda: data.ljust(value)),
            ("hex", lambda: data.hex(":", value)), ("chr", lambda: chr(value)), ("map chr", lambda: list(map(chr, [value]))),
            ("to_bytes", lambda: (5).to_bytes(value, "big")),
        ):
            show(name + " " + label, run)
    ends = dyn(-2 ** 63)
    show("ends", lambda: [b"ab".zfill(ends), b"ab".ljust(ends), "ab".zfill(ends), "a b".split(" ", ends)])
'''

EMPTY = COMMON + '''

    texts = ["abc", "", "\\u00e9\\u65e5\\U0001f600", "a"]
    empty = dyn("")
    for text in texts:
        for count in (-1, 0, 1, 2, 9):
            print(ascii([text.replace("", "-", count), dyn(text).replace(empty, "\\u00e9", count), text.replace("", "", count)]))
        print(ascii([text.replace("", "<>"), dyn(text).replace(empty, "x"), text.count("")]))
    for data in (b"abc", b"", bytearray(b"ab")):
        print(data.replace(b"", b"-"), dyn(data).replace(dyn(b""), b"--"), data.replace(b"", b"-", 1), data.replace(b"a", b""))
'''

NONE = COMMON + '''
    import sys


    none, text, data = dyn(None), dyn("abc"), dyn(b"abc")
    for label, run in (
        ("format", lambda: text.__format__(none)), ("object format", lambda: object().__format__(none)),
        ("add_note", lambda: ValueError().add_note(none)), ("decode", lambda: data.decode(none)),
        ("decode errors", lambda: data.decode("utf-8", none)), ("encode", lambda: text.encode(none)),
        ("encode errors", lambda: text.encode("utf-8", none)), ("write", lambda: sys.stdout.write(none)),
        ("cast", lambda: memoryview(data).cast(none)), ("bytes", lambda: bytes("a", none)),
        ("bytearray", lambda: bytearray("a", "utf-8", none)), ("count", lambda: text.count(none)),
        ("find", lambda: text.find(none)), ("rindex", lambda: text.rindex(none)),
        ("startswith", lambda: text.startswith(none)), ("replace", lambda: text.replace(none, "a")),
        ("replace with", lambda: text.replace("a", none)), ("removeprefix", lambda: text.removeprefix(none)),
        ("maketrans", lambda: str.maketrans("a", none)), ("ljust", lambda: text.ljust(5, none)),
        ("partition", lambda: text.partition(none)), ("count int", lambda: text.count(dyn(5))),
    ):
        show(label, run)
'''


@pytest.mark.parametrize("program", [INTEGERS, EMPTY, NONE], ids=["integers", "empty", "none"])
def test_the_arguments_convert_as_in_cpython(tmp_path, python_program_compiler, pcc_runtime_archive, program):
    source, binary = tmp_path / "arguments.py", tmp_path / "arguments.out"
    source.write_text(textwrap.dedent(program), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=pcc_runtime_archive)
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stderr) == (0, "")
    assert native.stdout.splitlines() == expected.stdout.splitlines()
