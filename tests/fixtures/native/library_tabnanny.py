import tabnanny, os, tempfile, io, contextlib
with tempfile.TemporaryDirectory() as d:
    good, bad = os.path.join(d, "g.py"), os.path.join(d, "b.py")
    open(good, "w").write("if 1:\n    x = 1\n"); open(bad, "w").write("if 1:\n\tx = 1\n        y = 2\n")
    out = io.StringIO()
    with contextlib.redirect_stdout(out): tabnanny.check(good); tabnanny.check(bad)
    print(out.getvalue().replace(d, "D"))
