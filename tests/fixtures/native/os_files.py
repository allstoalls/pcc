"""Descriptors, paths, links, modes and folders of os. Runs in a new folder."""
import os, stat, sys, tempfile
root = os.path.realpath(tempfile.mkdtemp())
os.chdir(root)
hide = lambda value: str(value).replace(root, "ROOT")

# Every name is an ordinary attribute.
print([n for n in ("open", "close", "mkdir", "fdopen", "pwrite", "ftruncate", "path", "O_RDWR", "getuid") if n not in dir(os) or not hasattr(os, n)])
namespace = {}
exec("from os import *", namespace)
print([n for n in os.__all__ if n not in namespace], namespace["open"] is os.open, getattr(os, "open") is os.open)

# Descriptors
fd = os.open("a", os.O_CREAT | os.O_RDWR, 0o644)
print(os.write(fd, b"hello world"), os.pwrite(fd, bytearray(b"HE"), 0), os.pwrite(fd, memoryview(b"xyz")[1:], 9), os.lseek(fd, 0, os.SEEK_SET), os.read(fd, 5), os.pread(fd, 4, 6))
buffer = bytearray(4)
print(os.lseek(fd, 0, 0), os.readinto(fd, buffer), buffer, os.readinto(fd, memoryview(buffer)[2:]), buffer)
print(os.writev(fd, [b"12", bytearray(b"345"), b""]), os.lseek(fd, 0, 0))
parts = [bytearray(3), bytearray(20)]
print(os.readv(fd, parts), parts)
print(os.pwritev(fd, [b"AB", b"C"], 1), os.preadv(fd, parts, 0), parts)
os.ftruncate(fd, 5); print(os.fstat(fd).st_size); os.truncate("a", 3); print(os.stat("a").st_size); os.truncate(fd, 7); print(os.stat(fd).st_size)
copy = os.dup(fd); print(os.get_inheritable(copy), os.get_inheritable(fd)); os.set_inheritable(copy, True); print(os.get_inheritable(copy))
print(os.dup2(copy, 77), os.get_inheritable(77), os.dup2(copy, 78, inheritable=False), os.get_inheritable(78))
os.closerange(77, 79)
for n in (77, 78):
    try: os.fstat(n)
    except OSError as e: print(e, e.filename)
print(os.fsync(fd), os.isatty(fd), os.get_blocking(fd)); os.set_blocking(fd, False); print(os.get_blocking(fd))
print(os.lockf(fd, os.F_LOCK, 0), os.lockf(fd, os.F_ULOCK, 0)); os.close(copy); os.close(fd)
r, w = os.pipe(); print(os.get_inheritable(r), os.write(w, b"abc"), os.read(r, 10)); os.close(r); os.close(w)
with os.fdopen(os.open("a", os.O_RDONLY)) as f: print(f.read(1))

# Paths, links and modes, as text and as bytes
old = os.umask(0o022); print(os.umask(old))
os.mkdir("d", 0o700); os.mkdir(b"e"); os.link("a", "hard"); os.symlink("a", "soft"); os.symlink("d", b"dlink", target_is_directory=True); os.symlink("missing", "broken")
print(os.readlink("soft"), os.readlink(b"soft"), os.stat("hard").st_nlink, stat.S_ISLNK(os.lstat("soft").st_mode), stat.filemode(os.lstat("d").st_mode))
os.chmod("a", 0o600); print(oct(os.stat("a").st_mode)); os.chmod("a", 0o640, follow_symlinks=True); os.fchmod((f := open("a")).fileno(), 0o604); print(oct(os.stat("a").st_mode & 0o777)); f.close()
print(os.chown("a", -1, -1), os.lchown("soft", -1, -1), os.fchown((f := open("a")).fileno(), -1, -1)); f.close()
os.utime("a", (1000, 2000)); s = os.stat("a"); print(s.st_atime, s.st_mtime, s.st_mtime_ns, s[7:9]); os.utime("a", ns=(5, 7)); print(os.stat("a").st_mtime_ns); os.utime("soft", (3, 4), follow_symlinks=False); print(os.lstat("soft").st_mtime, os.stat("a").st_mtime_ns)
print(os.access("a", os.R_OK), os.access("nope", os.F_OK), os.access("a", os.X_OK, effective_ids=True), os.access(b"d", os.W_OK))
d = os.open(".", os.O_RDONLY)
os.mkdir("in", dir_fd=d); os.rename("in", "moved", src_dir_fd=d, dst_dir_fd=d); print(stat.S_ISDIR(os.stat("moved", dir_fd=d).st_mode), os.readlink("soft", dir_fd=d)); os.rmdir("moved", dir_fd=d); os.link("a", "h2", src_dir_fd=d, dst_dir_fd=d); os.unlink("h2", dir_fd=d); os.symlink("a", "s2", dir_fd=d); os.remove("s2", dir_fd=d)
print(sorted(os.listdir(d)) == sorted(os.listdir()), sorted(os.listdir(b"."))[:3]); os.close(d)
os.mkfifo("fifo", 0o600); print(stat.S_ISFIFO(os.stat("fifo").st_mode)); os.replace("fifo", "fifo2"); os.remove("fifo2")
os.fchdir(d := os.open("d", os.O_RDONLY)); print(hide(os.getcwd()), hide(os.getcwdb())); os.close(d); os.chdir(b".."); print(hide(os.getcwd()))
print(os.major(os.makedev(3, 4)), os.minor(os.makedev(3, 4)))
v = os.statvfs("."); print(type(v), v.f_bsize == v[0], len(v), v.f_namemax, os.fstatvfs(os.open(".", os.O_RDONLY)) is not None, sorted(n for n in dir(v) if n[0] == "f"))
print(os.pathconf(".", "PC_NAME_MAX"), os.pathconf(".", os.pathconf_names["PC_PATH_MAX"]), os.sysconf("SC_PAGESIZE") == os.sysconf(os.sysconf_names["SC_PAGE_SIZE"]), os.confstr("CS_PATH"), len(set(os.sysconf_names) - {"SC_MINSIGSTKSZ"}), len(os.confstr_names), len(os.pathconf_names))
for call in (lambda: os.sysconf("SC_NOPE"), lambda: os.pathconf(".", 1.5), lambda: os.confstr("x"), lambda: os.sysconf(99999)):
    try: print(call())
    except (ValueError, TypeError, OSError) as e: print(type(e).__name__, e)

# Folders
os.makedirs("t/a/b/c", exist_ok=True); os.makedirs(b"t/x", mode=0o700); open("t/1", "w").close(); open("t/a/2", "w").close(); os.symlink("a", "t/link")
print([(p, sorted(x), sorted(y)) for p, x, y in os.walk("t")]); print([(p, sorted(x), sorted(y)) for p, x, y in os.walk(b"t", topdown=False)] != [])
print(sorted((p, sorted(x), sorted(y)) for p, x, y in os.walk("t", followlinks=True)))
print([(p, sorted(x), sorted(y), type(n)) for p, x, y, n in os.fwalk("t")], len(list(os.fwalk("t", topdown=False))), [p for p, *_ in os.fwalk(b"t")][:1])
d = os.open("t", os.O_RDONLY); print([(p, sorted(x)) for p, x, y, n in os.fwalk("a", dir_fd=d)]); os.close(d)
errors = []; print(list(os.walk("none", onerror=errors.append)), errors)
with os.scandir("t") as it:
    for e in sorted(it, key=lambda e: e.name):
        print(repr(e), e.name, e.path, e.is_dir(), e.is_dir(follow_symlinks=False), e.is_file(), e.is_symlink(), e.is_junction(), e.inode() == os.lstat(e).st_ino, e.stat() is e.stat(), e.stat(follow_symlinks=False).st_ino == e.inode(), os.fspath(e))
print(list(it), type(e))
print(sorted((e.name, e.path) for e in os.scandir(b"t"))); d = os.open("t", os.O_RDONLY); print(sorted((e.name, e.path, e.stat().st_size >= 0, e.is_dir()) for e in os.scandir(d))); os.close(d)
os.makedirs("r/s"); os.renames("r/s", "q/w"); print(os.path.exists("r"), os.path.isdir("q/w")); os.removedirs("q/w"); print(os.path.exists("q"))
for call in (lambda: os.makedirs("t"), lambda: os.makedirs("a/b"), lambda: os.rmdir("t"), lambda: os.unlink("none"), lambda: os.rename("none", "x"), lambda: os.link("none", b"x"), lambda: os.scandir("none"), lambda: os.listdir("a"), lambda: os.open("none", 0), lambda: os.mkdir("d"), lambda: os.readlink("a"), lambda: os.close(999), lambda: os.stat("a/b"), lambda: os.chdir("none")):
    try: call()
    except OSError as e: print(type(e).__name__, e, e.errno, e.filename, e.filename2)
