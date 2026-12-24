import os
p = "/tmp/pcc_bf2.txt"
f = open(p, "w+"); f.buffer.write(b"abc\n"); f.buffer.flush(); f.seek(0); print(f.read(), f.newlines, f.closed, f.write_through)
f.reconfigure(line_buffering=True); print(f.line_buffering)
b = f.detach(); print(type(b), b.read()); b.close()
f = open(p, "rb"); x = bytearray(3); print(f.readinto(x), x, f.peek(1), f.read1(1), f.raw, f.readinto1(x))
f = open(p, "rb", 0); print(f, f.readall())
os.remove(p)
