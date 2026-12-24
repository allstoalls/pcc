import fileinput, os, tempfile
with tempfile.TemporaryDirectory() as d:
    names = []
    for n, t in (("a", "1\n2\n"), ("b", ""), ("c", "3\n4")):
        names.append(os.path.join(d, n)); f = open(names[-1], "w"); f.write(t); f.close()
    with fileinput.input(names) as f:
        for line in f: print(repr(line), f.lineno(), f.filelineno(), f.isfirstline(), os.path.basename(f.filename()), f.isstdin())
    with fileinput.FileInput(names[0], inplace=True, backup=".bak") as f:
        for line in f: print(line.strip() * 2)
    print(open(names[0]).read(), sorted(os.listdir(d)))
    try: fileinput.input(names, mode="w")
    except ValueError as e: print(e)
