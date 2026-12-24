"""site's functions over a folder of .pth files."""
import os
import shutil
import site
import sys
import tempfile

folder = os.path.realpath(tempfile.mkdtemp())


def clean(value):
    return str(value).replace(folder, "<folder>")


for name in ("one", "two", "hidden"):
    os.mkdir(os.path.join(folder, name))
with open(os.path.join(folder, "a.pth"), "w", encoding="utf-8") as stream:
    stream.write("# a comment\none\n\ntwo\none\nimport sys; sys.pth_ran = getattr(sys, 'pth_ran', 0) + 1\n")
with open(os.path.join(folder, ".hidden.pth"), "w", encoding="utf-8") as stream:
    stream.write("hidden\n")
before = list(sys.path)
known = site.addsitedir(folder, set())
print([clean(entry) for entry in sys.path if entry not in before], sys.pth_ran)
print(sorted(clean(entry) for entry in known) if known else known)
print(site.makepath(folder, "x")[0] == os.path.join(folder, "x"))
print([clean(entry) for entry in site.getsitepackages([folder])] == [os.path.join("<folder>", "lib", "python3.15", "site-packages")])
print(site.PREFIXES == [sys.prefix, sys.exec_prefix], type(site.getuserbase()).__name__, site.getusersitepackages().startswith(site.getuserbase()))
sys.path[:] = [os.path.join(folder, "one"), os.path.join(folder, "one"), os.path.join(folder, "two")]
site.removeduppaths()
print([clean(entry) for entry in sys.path])
sys.path[:] = before
shutil.rmtree(folder)
