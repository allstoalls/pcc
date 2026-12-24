import io
class R(io.RawIOBase):
    def __init__(self, d): self.d = d
    def readable(self): return True
    def readinto(self, b):
        n = min(len(b), len(self.d), 3); b[:n] = self.d[:n]; self.d = self.d[n:]; return n
print(R(b"hello world").read(), R(b"hello").readall(), list(R(b"a\nb\nc")))
print(io.TextIOWrapper(io.BufferedReader(R(b"hello\nworld\n")), "utf-8").readlines())
with R(b"q") as r: print(r.closed, r.seekable(), r.writable())
print(r.closed)
try: r.fileno()
except io.UnsupportedOperation as e: print(e)
