import sys
sys.stdout.buffer.write(b"abc\n"); sys.stdout.buffer.flush()
b = sys.stdout.buffer
print(type(b), type(sys.stdout))
b.write(b"x\n"); b.flush()
print(sys.stdin.buffer.read())
