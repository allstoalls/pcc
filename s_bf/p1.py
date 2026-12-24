import io, os
p = "/tmp/pcc_bf.txt"
f = open(p, "w"); print(isinstance(f, io.TextIOWrapper), isinstance(f, io.IOBase), isinstance(f, io.TextIOBase), type(f)); f.close()
f = open(p, "rb"); print(isinstance(f, io.BufferedReader), isinstance(f, io.BufferedIOBase), isinstance(f, io.IOBase), type(f)); f.close()
os.remove(p)
