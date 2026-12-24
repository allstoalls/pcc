"""The private state checks that io's own Python code calls on a file."""
import io
import os, tempfile
name = os.path.join(tempfile.mkdtemp(), "a")
f = open(name, "w")
for g in (f, f.buffer, f.buffer.raw):
    print(type(g).__name__, g._checkClosed(), g._checkWritable(), g._checkSeekable())
    enter = type(g).__enter__
    print(enter(g) is g, enter.__name__, "_checkClosed" in dir(g), hasattr(type(g), "_checkClosed"))
    try: g._checkReadable()
    except Exception as e: print(type(e).__name__, e)
    try: g._checkClosed(5)
    except TypeError as e: print(type(e).__name__)
type(f).__exit__(f, None, None, None)
print(f.closed)
try: f._checkClosed()
except ValueError as e: print(e)
try: f._checkClosed("mine")
except TypeError as e: print(type(e).__name__)
