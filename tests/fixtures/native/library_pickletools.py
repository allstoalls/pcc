import pickletools, io
data = b"\x80\x04\x95\x11\x00\x00\x00\x00\x00\x00\x00]\x94(K\x01\x8c\x01a\x94}\x94h\x01K\x02se."
out = io.StringIO(); pickletools.dis(data, out); print(out.getvalue())
print([op.name for op, arg, pos in pickletools.genops(data)], len(pickletools.optimize(data)))
out = io.StringIO(); pickletools.dis(b"(lp0\nI1\naS'x'\np1\na.", out, annotate=30); print(out.getvalue())
