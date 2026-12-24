# pathlib: pure paths of both systems, and files, folders, globs, walks and copies in a temporary folder.
import os, pathlib, pickle, stat, sys, tempfile
from pathlib import Path, PosixPath, PurePath, PurePosixPath, PureWindowsPath, UnsupportedOperation


def show(call, *arguments, **keywords):
    try:
        value = call(*arguments, **keywords)
    except Exception as error:
        value = type(error).__name__ + " " + str(error)
    print(str(value).replace(root, "ROOT"))


root = os.path.realpath(tempfile.mkdtemp())
for kind in (PurePosixPath, PureWindowsPath):
    for text in ("", ".", "/", "//", "///a", "a/b/../c.tar.gz", "./a//b/", "/usr/lib/x.py", "c:/Windows/x.TXT", "c:x", "//server/share/dir/f", ".hidden", "a."):
        p = kind(text)
        print(kind.__name__, repr(p), str(p), p.parts, [p.drive, p.root, p.anchor], p.name, p.stem, p.suffix, p.suffixes, p.parent, list(map(str, p.parents)), p.is_absolute(), p.as_posix())
a = PurePosixPath("/a/b/c.txt")
print(a / "d" / "e", "x" / a, "x" / PurePosixPath("y"), a.joinpath("e", "f"), a / "/abs", a.with_name("n"), a.with_stem("s"), a.with_suffix(".py"), a.with_suffix(""), a.with_segments("q", "r"))
print(a == PurePosixPath("/a/b//c.txt"), a < PurePosixPath("/b"), hash(a) == hash(PurePosixPath("/a/b/c.txt")), PureWindowsPath("A") == PureWindowsPath("a"), a == "/a/b/c.txt")
print(a.relative_to("/a"), a.is_relative_to("/a/b"), a.is_relative_to("/x"), PurePosixPath("/a/x").relative_to("/a/b/c", walk_up=True))
show(a.relative_to, "/x"); show(PurePosixPath("a").relative_to, "/a"); show(a.with_name, "a/b"); show(PurePosixPath("").with_name, "x"); show(a.with_suffix, "py"); show(lambda: a < 3); show(lambda: a / 3); show(PurePath, b"x"); show(PurePath, None)
print(a.match("*.txt"), a.match("b/*"), a.match("/a/*"), a.full_match("/a/**/*.txt"), a.full_match("*.txt"), PureWindowsPath("A/B.TXT").match("*.txt"), a.match("*.TXT", case_sensitive=False))
print(PurePosixPath("/a b/é").as_uri() if sys.version_info < (3, 14) else Path("/a b/é").as_uri(), Path.from_uri("file:///a%20b/c"), os.fspath(a), bytes(a), type(PurePath("x")).__name__, type(Path("x")).__name__)
show(Path.from_uri, "http://x/y"); show(Path("rel").as_uri); show(lambda: pathlib.WindowsPath("x")); print(UnsupportedOperation.__mro__)
print(pickle.loads(pickle.dumps(a)) == a, PurePosixPath(a) is a, isinstance(Path(), PurePosixPath), issubclass(PosixPath, os.PathLike))

top = Path(root); print(top.exists(), top.is_dir(), top.is_file(), top.is_symlink(), top.is_mount(), top.is_socket(), top.is_fifo(), top.is_block_device(), top.is_junction())
f = top / "one.txt"; print(f.exists(), f.write_text("héllo\nline\n", encoding="utf-8"), f.read_text(encoding="utf-8").splitlines(), f.read_bytes(), f.write_bytes(b"bytes"), f.stat().st_size, oct(f.stat().st_mode & 0o777) != "0")
with f.open("a", encoding="ascii", newline="\n") as file:
    file.write(" more\n")
print(f.read_text(), f.touch(), f.owner() == Path(root).owner(), isinstance(f.group(), str))
show(f.touch, exist_ok=False); show((top / "none").read_text); show((top / "none").unlink); print((top / "none").unlink(missing_ok=True))
d = top / "x" / "y" / "z"; show(d.mkdir); print(d.mkdir(parents=True), d.mkdir(parents=True, exist_ok=True)); show(d.mkdir)
for name in ("a.py", "b.txt", ".dot"):
    (d / name).touch()
(top / "x" / "c.py").write_text("c")
(top / "link").symlink_to(d, target_is_directory=True); print((top / "link").is_symlink(), str((top / "link").readlink()).replace(root, "ROOT"), str((top / "link" / "a.py").resolve()).replace(root, "ROOT"), (top / "link").samefile(d))
(top / "hard").hardlink_to(f); print((top / "hard").stat().st_nlink, f.samefile(top / "hard"))
print(sorted(p.name for p in top.iterdir()), sorted(str(p.relative_to(top)) for p in top.glob("**/*.py")), sorted(str(p.relative_to(top)) for p in top.rglob("*")))
print(sorted(str(p.relative_to(top)) for p in top.rglob("*.py", recurse_symlinks=True)), sorted(p.name for p in top.glob("X*", case_sensitive=False)), sorted(p.name for p in d.glob("*")))
show(lambda: list(top.glob(""))); show(lambda: list(top.glob("/x")))
for base, folders, files in top.walk():
    folders.sort(); print(str(base).replace(root, "ROOT"), folders, sorted(files))
print([str(base.relative_to(top)) for base, folders, files in (top / "x").walk(top_down=False)])
print((top / "one.txt").rename(top / "two.txt").name, (top / "two.txt").replace(top / "three.txt").name, sorted(p.name for p in top.iterdir()))
print(str((top / "x").copy(top / "copied")).replace(root, "ROOT"), sorted(str(p.relative_to(top)) for p in (top / "copied").rglob("*")))
print(str((top / "three.txt").copy_into(top / "copied")).replace(root, "ROOT"), str((top / "copied").move(top / "moved")).replace(root, "ROOT"), (top / "copied").exists(), str((top / "three.txt").move_into(top / "moved")).replace(root, "ROOT"))
(top / "hard").chmod(0o600); print(oct((top / "hard").stat().st_mode & 0o777), (top / "link").lstat().st_mode != (top / "link").stat().st_mode, stat.S_ISLNK((top / "link").lstat().st_mode))
show(d.rmdir); show((top / "hard").rmdir)
old = os.getcwd(); os.chdir(root); print(str(Path.cwd()).replace(root, "ROOT"), str(Path("x/../x").absolute()).replace(root, "ROOT"), str(Path("x/../y").resolve()).replace(root, "ROOT"), sorted(map(str, Path().glob("*")))); show(Path("q").resolve, strict=True); os.chdir(old)
os.environ["HOME"] = "/home/me"; print(Path.home(), Path("~/x").expanduser(), Path("a/~").expanduser()); show(Path("~nobody-here/x").expanduser)
info = (top / "moved").info; print(info.exists(), info.is_dir(), info.is_file(), info.is_symlink())


class Mine(PurePosixPath):
    def __init__(self, *segments, label="none"):
        super().__init__(*segments); self.label = label

    def with_segments(self, *segments):
        return type(self)(*segments, label=self.label)


m = Mine("/a/b", label="kept"); print(repr(m / "c"), (m / "c").label, m.parent.label, repr(m.parent))
print(pathlib.__all__, pathlib.types.__name__ if hasattr(pathlib, "types") else "no types")
