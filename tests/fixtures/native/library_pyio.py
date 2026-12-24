# _pyio, the io module in Python.
import _pyio, io, os, tempfile

with tempfile.TemporaryDirectory() as folder:
    name = os.path.join(folder, "file.txt")
    with _pyio.open(name, "w", encoding="utf-8", newline="\r\n") as f:
        print(f.write("héllo\nline two\n"), type(f).__name__, f.mode if hasattr(f, "mode") else "-", f.writable(), f.readable())
    with _pyio.open(name, "rb") as f:
        print(type(f).__name__, f.read(4), f.peek(2)[:2], f.tell(), f.seek(-3, 2), f.read(), f.readline())
    with _pyio.open(name, encoding="utf-8") as f:
        print(f.readline(), f.tell() > 0, list(f), f.newlines, f.encoding, f.errors, f.line_buffering)
    with _pyio.open(name, "r+b", buffering=0) as f:
        print(type(f).__name__, f.read(2), f.write(b"XY"), f.seek(0), f.readall()[:6], f.truncate(5), os.path.getsize(name))
    with _pyio.open(name, "a+", encoding="utf-8", errors="replace") as f:
        f.write("tail"); f.seek(0); print(f.read())
    for arguments in ((name, "q"), (name, "rw"), (name, "rb", -1, "utf-8"), (name, "r", 0), (os.path.join(folder, "none"),)):
        try:
            _pyio.open(*arguments)
        except (ValueError, OSError) as error:
            print(type(error).__name__, str(error).replace(folder, "DIR"))
b = _pyio.BytesIO(b"abc\ndef"); print(b.readline(), b.read(1), b.getvalue(), b.seek(1), b.write(b"ZZZ"), bytes(b.getbuffer()), b.readinto(bytearray(2)), b.closed)
t = _pyio.StringIO("one\r\ntwo", newline=None); print(t.read().encode(), t.getvalue().encode(), t.seek(0), t.readlines())
r, w = os.pipe(); pair = _pyio.BufferedRWPair(_pyio.FileIO(r, "rb"), _pyio.FileIO(w, "wb")); print(pair.write(b"through"), pair.flush(), pair.read(7)); pair.close()
d = _pyio.IncrementalNewlineDecoder(None, True); print(repr(d.decode("a\r")), repr(d.decode("\nb\rc", True)), d.newlines)
wrapper = _pyio.TextIOWrapper(_pyio.BytesIO(), encoding="utf-16", write_through=True); wrapper.write("hé"); print(wrapper.buffer.getvalue()[2:], wrapper.detach().tell())
print(isinstance(b, _pyio.IOBase), isinstance(io.BytesIO(), _pyio.IOBase), _pyio.text_encoding(None), _pyio.DEFAULT_BUFFER_SIZE == io.DEFAULT_BUFFER_SIZE)
try:
    b.close(); b.read()
except ValueError as error:
    print(error)
