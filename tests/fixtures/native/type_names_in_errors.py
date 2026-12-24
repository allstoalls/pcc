"""A missing attribute's error names the object's type as type() does."""
import os
import tempfile


def attempt(function, *arguments):
    try:
        function(*arguments)
    except Exception as error:
        print(type(error).__name__, error)
    else:
        print("no error")


def values():
    yield 1


async def later():
    return 1


class Plain:
    pass


waiting = later()
objects = [1, 1.5, 2j, True, None, "a", b"a", bytearray(b"a"), memoryview(b"a"), [1], (1,), {1}, frozenset([1]), {1: 2},
           range(3), slice(1), iter([1]), iter((1,)), iter("a"), iter({1}), iter({1: 2}), iter(range(3)), reversed([1]),
           {1: 2}.keys(), {1: 2}.values(), {1: 2}.items(), enumerate([1]), zip([1]), map(str, [1]), filter(None, [1]),
           values(), waiting, attempt, len, [].append, Plain(), ValueError("x"), Ellipsis,
           NotImplemented, property(), staticmethod(len), classmethod(len)]
for value in objects:
    attempt(lambda: value.missing)
waiting.close()
attempt(lambda: Plain.missing)
attempt(lambda: int.missing)

path = os.path.join(tempfile.mkdtemp(), "data")
with open(path, "wb") as binary:
    binary.write(b"abc")
    attempt(lambda: binary.missing)
    attempt(binary.write)
    attempt(binary.tell, 1)
for mode, buffering in (("r", -1), ("rb", -1), ("r+b", -1), ("rb", 0)):
    with open(path, mode, buffering) as file:
        attempt(lambda: file.missing)
        attempt(file.writelines)
        attempt(file.flush, 1)
        attempt(file.seek)
        names = dir(file)
        print([name for name in ("buffer", "raw", "peek", "readinto", "closefd", "encoding", "mode") if name in names])
os.unlink(path)
os.rmdir(os.path.dirname(path))
