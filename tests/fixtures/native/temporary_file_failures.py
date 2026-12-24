# What the module promises when names, permissions and clean-up go wrong.
import gc, os, re, tempfile, weakref
root = tempfile.mkdtemp()


def show(call):
    try:
        print(call())
    except Exception as error:
        text = re.sub("tmp[a-z0-9_]{8}", "NAME", str(error).replace(root, "ROOT"))
        print(type(error).__name__, text, getattr(error, "errno", None))


def count():
    return len(os.listdir(root))


names = {tempfile.mkdtemp(dir=root, prefix="", suffix="") for _ in range(20)}
print(len(names), all(os.path.dirname(name) == root for name in names))
for name in names:
    os.rmdir(name)
os.chdir(root)
relative = tempfile.mkdtemp(dir="."); print(os.path.isabs(relative), os.path.isdir(relative)); os.rmdir(relative)
manager = tempfile.TemporaryDirectory(dir=".", suffix=".d"); print(manager.name.endswith(".d")); manager.cleanup()
show(lambda: tempfile.mkdtemp(dir=root, prefix="bad\0name"))
show(lambda: tempfile.TemporaryDirectory(dir=os.path.join(root, "missing")).name)
show(lambda: tempfile.mkdtemp(b"x", dir=root))
show(lambda: tempfile.NamedTemporaryFile("w", "bad", dir=root))
show(lambda: tempfile.NamedTemporaryFile("nonsense", dir=root))
print("after failures", count())

# The manager removes its directory again even when somebody made a new one.
manager = tempfile.TemporaryDirectory(dir=root); os.rmdir(manager.name); os.mkdir(manager.name)
manager.cleanup(); manager.cleanup(); print("recreated", count())
with tempfile.TemporaryDirectory(dir=root, delete=False) as kept:
    pass
print("kept", os.path.isdir(kept)); os.rmdir(kept)
manager = tempfile.TemporaryDirectory(dir=root); kept, manager.name = manager.name, "changed"
gc.collect(); del manager; gc.collect(); print("original name", os.path.exists(kept))
manager = tempfile.TemporaryDirectory(dir=root); reference = weakref.ref(manager); alias = manager; del manager
print("alive", reference() is alias, count()); del alias; gc.collect(); print("collected", reference(), count())


class Loud(tempfile.TemporaryDirectory):
    def cleanup(self):
        print("cleanup of", type(self).__name__); super().cleanup()


with Loud(dir=root):
    print("inside", count())
print("outside", count())

# A link in the place of the directory is not followed.
target = os.path.join(root, "target"); os.mkdir(target); open(os.path.join(target, "file"), "w").close()
manager = tempfile.TemporaryDirectory(dir=root); os.rmdir(manager.name); os.symlink(target, manager.name)
show(manager.cleanup); print("link", os.listdir(target), os.path.islink(manager.name)); os.unlink(manager.name)
with tempfile.TemporaryDirectory(dir=root) as closed:
    os.mkdir(os.path.join(closed, "locked")); open(os.path.join(closed, "locked", "f"), "w").close()
    os.chmod(os.path.join(closed, "locked"), 0)
print("locked", os.path.exists(closed))

file = tempfile.NamedTemporaryFile("w+", dir=root); name = file.name
write = file.write; file.name = "changed"; write("text"); file.seek(0)
print(file.read(), list(file), file.delete if hasattr(file, "delete") else None); file.close(); file.close()
print("closed", os.path.exists(name))
file = tempfile.NamedTemporaryFile(dir=root); name = file.name
try:
    raise KeyError("pending")
except KeyError as error:
    del file; gc.collect(); print(repr(error), os.path.exists(name))


class Path:
    calls = 0

    def __fspath__(self):
        Path.calls += 1
        return root


file = tempfile.NamedTemporaryFile(dir=Path()); print(os.path.dirname(file.name) == root, Path.calls > 0); file.close()
print(tempfile.mkdtemp is tempfile.mkdtemp, tempfile.TemporaryDirectory.__name__, tempfile.mkdtemp.__name__)
os.environ["TMPDIR"] = root; tempfile.tempdir = None
print(tempfile.gettempdir() == root, os.path.dirname(tempfile.mktemp()) == root); tempfile.tempdir = "/elsewhere"; print(tempfile.gettempdir())
os.chdir("/"); os.unlink(os.path.join(target, "file")); os.rmdir(target); print(os.listdir(root)); os.rmdir(root)
