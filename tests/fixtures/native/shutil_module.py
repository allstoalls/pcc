"""shutil: copies, trees, moves, removal, archives, which and their errors."""
import errno, io, os, shutil, stat, sys, tempfile, warnings


root = os.path.realpath(tempfile.mkdtemp()); old_folder = os.getcwd(); os.chdir(root)


def show(value):
    return repr(value).replace(root, "<root>")


def r(f, *a, **k):
    try: print(show(f(*a, **k)))
    except Exception as e: print(type(e).__module__, type(e).__qualname__, str(e).replace(root, "<root>"), getattr(e, "errno", None))


def write(name, data="text", mode=None):
    os.makedirs(os.path.dirname(name) or ".", exist_ok=True)
    with open(name, "w") as f: f.write(data)
    if mode is not None: os.chmod(name, mode)
    return name


def tree(folder):
    out = []
    for top, folders, files in os.walk(folder):
        folders.sort()
        for n in sorted(files + folders):
            p = os.path.join(top, n); st = os.lstat(p)
            out.append((p, stat.filemode(st.st_mode), os.readlink(p) if stat.S_ISLNK(st.st_mode) else st.st_size if stat.S_ISREG(st.st_mode) else None))
    return out


print(shutil.__all__, shutil.COPY_BUFSIZE, sorted(n for n in dir(shutil) if getattr(getattr(shutil, n), "__module__", None) == "shutil"))
for cls in (shutil.Error, shutil.SameFileError, shutil.SpecialFileError, shutil.ReadError, shutil.RegistryError): print(cls, cls.__mro__[1:-3], cls.__doc__)
with warnings.catch_warnings(record=True) as seen:
    warnings.simplefilter("always"); print(shutil.ExecError, [(w.category.__name__, str(w.message)) for w in seen])
r(getattr, shutil, "nothing")

# files
write("a.txt", "alpha", 0o640); os.utime("a.txt", ns=(1500000000123456789, 1600000000987654321)); write("ro", "read only", 0o444); os.symlink("a.txt", "link"); os.symlink("none", "dangling"); os.mkdir("folder"); os.mkfifo("fifo")
r(shutil.copyfile, "a.txt", "b.txt"); r(shutil.copyfile, "a.txt", "a.txt"); r(shutil.copyfile, "link", "a.txt"); r(shutil.copyfile, "none", "x"); r(shutil.copyfile, "a.txt", "folder"); r(shutil.copyfile, "folder", "x"); r(shutil.copyfile, "fifo", "x"); r(shutil.copyfile, "a.txt", "none/x"); r(shutil.copyfile, "a.txt", "fifo")
r(shutil.copyfile, "link", "l2", follow_symlinks=False); print(os.path.islink("l2")); r(shutil.copyfile, "link", "l3"); print(os.path.islink("l3"), open("l3").read())
r(shutil.copymode, "ro", "b.txt"); print(stat.filemode(os.stat("b.txt").st_mode)); r(shutil.copymode, "link", "l2", follow_symlinks=False)
r(shutil.copystat, "a.txt", "b.txt"); st = os.stat("b.txt"); print(stat.filemode(st.st_mode), st.st_mtime_ns); r(shutil.copystat, "link", "l2", follow_symlinks=False); r(shutil.copystat, "none", "b.txt")
r(shutil.copy, "a.txt", "folder"); r(shutil.copy2, "a.txt", os.path.join("folder", "c.txt")); print(tree("folder"), os.stat("folder/c.txt").st_mtime_ns); r(shutil.copy2, "link", "l4", follow_symlinks=False); print(os.path.islink("l4")); r(shutil.copy2, "a.txt", "none/none")
source = io.BytesIO(b"0123456789" * 10); target = io.BytesIO(); r(shutil.copyfileobj, source, target, 7); print(len(target.getvalue())); r(shutil.copyfileobj, io.StringIO("ab"), io.BytesIO())
with open("big", "wb") as f: f.write(os.urandom(700000))
shutil.copyfile("big", "big2"); print(open("big", "rb").read() == open("big2", "rb").read())


# trees
write("src/one.txt", "1"); write("src/skip.pyc", "x"); write("src/sub/two.txt", "22", 0o600); write("src/sub/deep/three", "333"); os.symlink("one.txt", "src/ln"); os.symlink("sub", "src/lsub"); os.mkdir("src/empty"); os.chmod("src/empty", 0o700)
r(shutil.copytree, "src", "d1", symlinks=True, ignore=shutil.ignore_patterns("*.pyc", "deep")); print(tree("d1")); r(shutil.copytree, "src", "d2"); print(tree("d2")); r(shutil.copytree, "src", "d2"); r(shutil.copytree, "src", "d2", dirs_exist_ok=True)
calls = []; r(shutil.copytree, "src", "d3", copy_function=lambda a, b, **k: calls.append((a, b, sorted(k))) or b); print(sorted(calls)); r(shutil.copytree, "none", "d4"); r(shutil.copytree, "a.txt", "d5")
os.symlink("nowhere", "src/bad"); r(shutil.copytree, "src", "d6"); r(shutil.copytree, "src", "d7", ignore_dangling_symlinks=True); print(os.path.lexists("d7/bad")); os.unlink("src/bad")
def ignore(folder, names): print("ignore", folder, sorted(names)); return {"sub", "lsub"}
r(shutil.copytree, "src", "d8", ignore=ignore); print(tree("d8"))
def broken(a, b, **k): raise OSError(errno.EIO, "no " + os.path.basename(a), a)
try: shutil.copytree("src/sub", "d9", copy_function=broken)
except shutil.Error as e: print(sorted(e.args[0]))
print(sorted(shutil.ignore_patterns("*.py", "t?o")("x", ["a.py", "two", "b"])))

# moves
r(shutil.move, "b.txt", "moved"); r(shutil.move, "moved", "folder"); r(shutil.move, "a.txt", "folder"); r(shutil.move, "d1", "d1/inside"); r(shutil.move, "d1", "d1x"); r(shutil.move, "d1x", "folder/"); r(shutil.move, "none", "x"); r(shutil.move, "l2", "l9"); print(tree("folder"))
real = os.rename
def refuse(a, b, **k): raise OSError(errno.EXDEV, "cross-device")
os.rename = refuse
r(shutil.move, "d2", "e2"); r(shutil.move, "l9", "l10"); r(shutil.move, "ro", "ro2"); r(shutil.move, "e2", "e2/sub/x"); r(shutil.move, "big", "big3", copy_function=shutil.copy); os.rename = real
print(tree("e2"), os.path.exists("d2"), os.readlink("l10"), stat.filemode(os.stat("ro2").st_mode), os.path.exists("big"))

# removal
r(shutil.rmtree, "none"); r(shutil.rmtree, "none", True); r(shutil.rmtree, "a.txt"); r(shutil.rmtree, "a.txt", ignore_errors=True); os.symlink("src", "lsrc"); r(shutil.rmtree, "lsrc"); print(os.path.exists("src/one.txt"))
def onexc(function, name, error): print("onexc", function.__module__, function.__name__, name.replace(root, "<root>"), type(error).__name__)
def onerror(function, name, info): print("onerror", function.__name__, name, info[0].__name__, type(info[1]).__name__, info[2] is not None)
r(shutil.rmtree, "none", onexc=onexc); r(shutil.rmtree, "none", onerror=onerror); r(shutil.rmtree, "a.txt", onexc=onexc); r(shutil.rmtree, "lsrc", onexc=onexc); r(shutil.rmtree, "none", False, onerror, onexc=onexc)
def stop(function, name, error): raise error
r(shutil.rmtree, "none", onexc=stop)
if os.getuid():
    os.chmod("d3", 0o755); write("locked/in/file"); os.chmod("locked/in", 0o500); r(shutil.rmtree, "locked"); r(shutil.rmtree, "locked", onexc=onexc); r(shutil.rmtree, "locked", ignore_errors=True); print(os.path.exists("locked/in/file")); os.chmod("locked/in", 0o700)
    r(shutil.rmtree, "locked"); print(os.path.exists("locked"))
print(shutil.rmtree.avoids_symlink_attacks); fd = os.open(".", os.O_RDONLY); r(shutil.rmtree, "e2", dir_fd=fd); r(shutil.rmtree, "e2", dir_fd=fd); os.close(fd); r(shutil.rmtree, b"d6"); r(shutil.rmtree, "d7/"); print(os.path.exists("e2"), os.path.exists("d6"), os.path.exists("d7"))

# archives
print([n for n, _ in shutil.get_archive_formats()], [(n, e) for n, e, _ in shutil.get_unpack_formats()])
for kind in ("tar", "gztar", "bztar", "xztar", "zip", "zstdtar"):
    try: name = shutil.make_archive("arc", kind, "src")
    except ValueError as e: print(kind, e); continue
    print(show(name)); shutil.unpack_archive(name, "un-" + kind); print(tree("un-" + kind)); os.unlink(name)
r(shutil.make_archive, "arc2", "tar", ".", "src/sub"); r(shutil.unpack_archive, "arc2.tar", "un2", "tar", filter="data"); print(tree("un2")); r(shutil.make_archive, "dry", "zip", "src", dry_run=True); print(os.path.exists("dry.zip"))
r(shutil.make_archive, "x", "rar"); r(shutil.make_archive, "x", "tar", "none"); r(shutil.make_archive, "new/x", "tar", "src", "sub"); print(tree("new")); r(shutil.make_archive, "x", "zip", owner="no such user")
r(shutil.unpack_archive, "a.txt"); r(shutil.unpack_archive, "folder/a.txt", "u", "zip"); r(shutil.unpack_archive, "folder/a.txt", "u", "tar"); r(shutil.unpack_archive, "folder/a.txt", "u", "rar"); r(shutil.unpack_archive, "none.zip"); r(shutil.unpack_archive, "none.tar")
def pack(base, folder, **k): print("pack", show(base), folder, sorted(k)); return base + ".my"
def unpack(name, folder, **k): print("unpack", name, folder, sorted(k))
r(shutil.register_archive_format, "my", pack, [("level", 3)], "my archive"); print(("my", "my archive") in shutil.get_archive_formats()); r(shutil.make_archive, "m", "my", "src"); r(shutil.unregister_archive_format, "my"); r(shutil.unregister_archive_format, "my")
r(shutil.register_archive_format, "bad", 5); r(shutil.register_archive_format, "bad", pack, 5); r(shutil.register_archive_format, "bad", pack, [(1, 2, 3)])
r(shutil.register_unpack_format, "my", [".my"], unpack, [("k", 1)], "mine"); r(shutil.unpack_archive, "z.my", "out"); r(shutil.register_unpack_format, "my2", [".my"], unpack); r(shutil.register_unpack_format, "my3", [".zz"], 5); r(shutil.unregister_unpack_format, "my"); r(shutil.unregister_unpack_format, "my")

# the rest
use = shutil.disk_usage("."); print(type(use), use._fields, use.total >= use.used > 0, use.free > 0); r(shutil.disk_usage, "none"); r(shutil.chown, "folder"); r(shutil.chown, "folder", os.getuid(), os.getgid()); r(shutil.chown, "folder", "no such user"); r(shutil.chown, "folder", group="no such group"); r(shutil.chown, "none", os.getuid())
write("bin/tool", "", 0o755); write("bin/plain", "", 0o644); os.mkdir("bin/folder"); here = os.path.join(root, "bin")
r(shutil.which, "tool", path=here); r(shutil.which, "plain", path=here); r(shutil.which, "plain", os.F_OK, here); r(shutil.which, "folder", path=here); r(shutil.which, b"tool", path=here); r(shutil.which, "./bin/tool"); r(shutil.which, os.path.join(here, "tool")); r(shutil.which, "tool", path=""); r(shutil.which, "tool", path=os.pathsep.join(["none", here, here])); r(shutil.which, "none", path=here); r(shutil.which, 5)
os.environ["COLUMNS"] = "77"; os.environ["LINES"] = "11"; r(shutil.get_terminal_size); os.environ["COLUMNS"] = "x"; r(shutil.get_terminal_size, (9, 8)); del os.environ["LINES"]; r(shutil.get_terminal_size, fallback=(9, 8))
os.chdir(old_folder); shutil.rmtree(root); print(os.path.exists(root))
