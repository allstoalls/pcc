"""zipapp: archives of an application, their interpreters, entry points, errors."""
import io, os, pathlib, shutil, stat, sys, tempfile, zipapp, zipfile


root = os.path.realpath(tempfile.mkdtemp()); old_folder = os.getcwd(); os.chdir(root); os.umask(0o022)


def r(f, *a, **k):
    try: print(repr(f(*a, **k)).replace(root, "<root>"))
    except Exception as e: print(type(e).__module__, type(e).__qualname__, str(e).replace(root, "<root>"))


def look(name):
    raw = name if isinstance(name, bytes) else open(name, "rb").read()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        print(raw[:raw.index(b"PK")], [(i.filename, i.compress_type, i.file_size) for i in sorted(z.infolist(), key=lambda i: i.filename)], z.read("__main__.py") if "__main__.py" in z.namelist() else None)


print(zipapp.__all__, zipapp.MAIN_TEMPLATE, zipapp.shebang_encoding, zipapp.ZipAppError.__mro__[1])
os.makedirs("app/pkg"); open("app/__main__.py", "w").write("print('hello')\n"); open("app/pkg/__init__.py", "w").write(""); open("app/pkg/m.py", "w").write("x = 1\n" * 50); os.makedirs("lib"); open("lib/m.py", "w").write("def go(): pass\n")
r(zipapp.create_archive, "app"); look("app.pyz"); r(zipapp.create_archive, "app", "b.pyz", "/usr/bin/env python3", compressed=True); look("b.pyz"); print(stat.filemode(os.stat("app.pyz").st_mode), stat.filemode(os.stat("b.pyz").st_mode))
r(zipapp.create_archive, pathlib.Path("lib"), "c.pyz", main="m:go"); look("c.pyz"); target = io.BytesIO(); r(zipapp.create_archive, "app", target, interpreter="python", filter=lambda p: print("filter", p.as_posix()) if p.name != "m.py" and False else p.name != "m.py"); look(target.getvalue())
for name in ("app.pyz", "b.pyz", pathlib.Path("b.pyz"), io.BytesIO(target.getvalue()), io.BytesIO(b"PK")): r(zipapp.get_interpreter, name)
for a, k in ((("none",), {}), (("lib",), {}), (("app",), {"main": "m:go"}), (("lib",), {"main": "m"}), (("lib",), {"main": "1:go"}), (("lib",), {"main": "m:go()"}), (("app", "app/inside.pyz"), {}), (("app", "none/x.pyz"), {}), (("app",), {"interpreter": 5})): r(zipapp.create_archive, *a, **k)
r(zipapp.create_archive, "b.pyz", "d.pyz", "other"); look("d.pyz"); r(zipapp.create_archive, "b.pyz", "e.pyz"); look("e.pyz"); r(zipapp.create_archive, io.BytesIO(target.getvalue()), "f.pyz", "new"); look("f.pyz"); print(stat.filemode(os.stat("d.pyz").st_mode))


def main(*a):
    old = sys.stdout, sys.stderr; sys.stdout = sys.stderr = io.StringIO()
    try:
        try: zipapp.main(list(a))
        except SystemExit as e: print("exit", e.code)
        text = sys.stdout.getvalue()
    finally: sys.stdout, sys.stderr = old
    print(a, text.replace(root, "<root>"))


main("app", "-o", "g.pyz", "-p", "py", "-c"); look("g.pyz"); main("g.pyz", "--info"); main("app.pyz", "--info"); main("app", "--info"); main("g.pyz"); main("g.pyz", "-o", "g.pyz"); main("g.pyz", "-o", "h.pyz", "-m", "m:go"); main("lib", "-m", "m:go"); look("lib.pyz")
os.chdir(old_folder); shutil.rmtree(root)
