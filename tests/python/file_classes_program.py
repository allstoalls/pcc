"""The classes of files and the names io and inspect give them."""
import inspect
import io
import os
import tempfile

path = os.path.join(tempfile.mkdtemp(), "data")
with open(path, "wb") as file:
    print(type(file).__name__, type(file) is io.BufferedWriter, isinstance(file, io.BufferedReader), isinstance(file, (io.BufferedReader, io.BufferedWriter)))
    file.write(b"one\ntwo\n")
with open(path, "rb") as file:
    print(type(file).__name__, type(file) is io.BufferedReader, isinstance(file, io.BufferedReader), file.read(3))
with open(path, "r+b") as file:
    print(type(file).__name__, type(file) is io.BufferedRandom, isinstance(file, io.BufferedWriter))
with open(path) as file:
    print(type(file).__name__, isinstance(file, io.BufferedReader), file.read())
with io.FileIO(path) as file:
    print(file.read())
with io.FileIO(path, "w") as file:
    print(file.write(b"three"))
with io.FileIO(path, "ab") as file:
    file.write(b" four")
with open(path, "rb") as file:
    print(file.read())
with open(path, "w+b") as file:
    print(file.write(b"0123456789"), file.seekable(), file.truncate(), file.truncate(6), file.tell())
    print(file.seek(2), file.read(1), file.truncate(), file.tell(), file.read(), file.seek(0), file.read())
    print(file.truncate(None), file.truncate(5), file.seek(0), file.read())
    try:
        file.truncate(-1)
    except (OSError, ValueError) as error:
        print(type(error).__name__)
with open(path, "w+", encoding="utf-8") as file:
    print(file.write("a\u00e9b"), file.truncate(), file.seek(0), file.read(), file.truncate(3), file.seek(0), file.read())
with open(path, "rb") as file:
    print(file.seekable(), file.read())
    try:
        file.truncate(1)
    except OSError:
        print("not writable")
for cls in (io.FileIO, io.BufferedReader, io.BufferedWriter, io.BufferedRandom):
    print(cls.__name__, isinstance(5, cls), isinstance(io.BytesIO(), cls))
print(inspect.CO_OPTIMIZED | inspect.CO_NEWLOCALS | inspect.CO_VARARGS | inspect.CO_VARKEYWORDS, inspect.CO_NESTED, inspect.CO_GENERATOR, inspect.CO_NOFREE, inspect.CO_COROUTINE, inspect.CO_ITERABLE_COROUTINE, inspect.CO_ASYNC_GENERATOR)
