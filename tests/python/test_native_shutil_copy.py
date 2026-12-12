"""The owned shutil copy family, and the os.symlink, os.utime, os.readlink
and os.fsencode providers it stands on, against CPython on one program.

Before the shutil provider these names reached host CPython through
``__import__("shutil")``, and os.symlink/os.utime were py_cpy calls that
strict no-libpython compilation turned into NotImplementedError stubs.
Timestamps are compared as mtimes: reading a file may move its atime.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap

from pcc.frontends.python.pipeline import compile_python


_PROGRAM = textwrap.dedent(
    """
    import os
    import shutil
    import sys
    from shutil import rmtree


    def path(root, *parts):
        return os.path.join(root, *parts)


    def write(name, text):
        with open(name, "w") as stream:
            stream.write(text)


    def read(name):
        with open(name) as stream:
            return stream.read()


    def stamp(name):
        st = os.stat(name)
        return oct(st.st_mode & 0o7777), st.st_mtime_ns


    class Seconds:
        def __index__(self):
            return 7


    def errno_of(action):
        try:
            action()
        except OSError as error:
            return type(error).__name__ + " " + str(error.errno)
        except (TypeError, ValueError) as error:
            return type(error).__name__ + ": " + str(error)
        return "no error"


    def main(root):
        src = path(root, "src")
        os.makedirs(path(src, "sub"))
        write(path(src, "a.txt"), "alpha")
        write(path(src, "skip.pyc"), "bytecode")
        write(path(src, "sub", "b.txt"), "beta")
        os.symlink("a.txt", path(src, "link"))
        os.chmod(path(src, "a.txt"), 0o640)
        os.utime(path(src, "a.txt"), ns=(1500000000123456789, 1600000000987654321))
        st = os.stat(path(src, "a.txt"))
        print("ns", st.st_atime_ns, st.st_mtime_ns)
        os.utime(path(src, "sub", "b.txt"), (1700000000.25, -1.5))
        st = os.stat(path(src, "sub", "b.txt"))
        print("times", st.st_atime_ns, st.st_mtime_ns)
        os.utime(path(src, "skip.pyc"), (Seconds(), True))
        st = os.stat(path(src, "skip.pyc"))
        print("index", st.st_atime_ns, st.st_mtime_ns)
        print("readlink", os.readlink(path(src, "link")))
        print("fs", os.fsencode("caf\\u00e9"), os.fsdecode(b"abc"))
        print("symlink exists", errno_of(lambda: os.symlink("a.txt", path(src, "link"))))
        print("utime missing", errno_of(lambda: os.utime(path(root, "missing"))))
        print("utime both", errno_of(lambda: os.utime(path(src, "a.txt"), (1, 2), ns=(1, 2))))
        print("utime list", errno_of(lambda: os.utime(path(src, "a.txt"), [1, 2])))
        print("utime str", errno_of(lambda: os.utime(path(src, "a.txt"), ("1", 2))))
        print("utime nan", errno_of(lambda: os.utime(path(src, "a.txt"), (float("nan"), 2))))

        print("classes", issubclass(shutil.SameFileError, shutil.Error),
              issubclass(shutil.Error, OSError))
        copied = shutil.copy2(path(src, "a.txt"), path(root, "a2.txt"))
        print("copy2", os.path.basename(copied), read(copied), stamp(copied))
        shutil.copy(path(src, "a.txt"), path(root, "a3.txt"))
        print("copy", stamp(path(root, "a3.txt"))[0])
        try:
            shutil.copyfile(path(src, "a.txt"), path(src, "a.txt"))
        except shutil.SameFileError:
            print("same file")
        shutil.copy2(path(src, "link"), path(root, "link2"), follow_symlinks=False)
        print("copy2 link", os.path.islink(path(root, "link2")), os.readlink(path(root, "link2")))
        with open(path(src, "a.txt"), "rb") as fsrc:
            with open(path(root, "obj.bin"), "wb") as fdst:
                shutil.copyfileobj(fsrc, fdst, 2)
        print("copyfileobj", read(path(root, "obj.bin")))

        tree = shutil.copytree(src, path(root, "dst"), symlinks=True,
                               ignore=shutil.ignore_patterns("*.pyc"))
        print("copytree", os.path.basename(tree), sorted(os.listdir(tree)))
        print("tree link", os.readlink(path(tree, "link")),
              os.lstat(path(tree, "link")).st_mtime_ns == os.lstat(path(src, "link")).st_mtime_ns)
        print("tree stamp", stamp(path(tree, "a.txt")), stamp(path(tree, "sub", "b.txt")))
        flat = shutil.copytree(src, path(root, "flat"))
        print("flat", sorted(os.listdir(flat)), os.path.islink(path(flat, "link")),
              read(path(flat, "link")))
        print("flat again", errno_of(lambda: shutil.copytree(src, flat)))
        shutil.copytree(src, flat, dirs_exist_ok=True)
        print("dirs_exist_ok", read(path(flat, "sub", "b.txt")))

        bad = path(root, "bad")
        os.makedirs(bad)
        os.symlink(path(root, "nowhere"), path(bad, "dangling"))
        try:
            shutil.copytree(bad, path(root, "bad2"))
        except shutil.Error as error:
            print("tree error", len(error.args[0]), os.path.basename(error.args[0][0][0]))
        shutil.copytree(bad, path(root, "bad3"), ignore_dangling_symlinks=True)
        print("dangling ignored", os.listdir(path(root, "bad3")))

        moved = shutil.move(path(root, "a3.txt"), tree)
        print("move into", os.path.basename(moved), os.path.exists(path(root, "a3.txt")))
        try:
            shutil.move(path(src, "a.txt"), tree)
        except shutil.Error:
            print("move exists")
        shutil.move(flat, path(root, "flat_moved"))
        print("move dir", sorted(os.listdir(path(root, "flat_moved"))), os.path.exists(flat))

        tool = path(root, "tool")
        write(tool, "#!/bin/sh\\n")
        os.chmod(tool, 0o755)
        print("which", shutil.which("tool", path=root) == tool,
              shutil.which("pcc-missing-tool", path=root))

        rmtree(tree)
        remover = shutil.rmtree
        remover(path(root, "flat_moved"))
        print("rmtree", os.path.exists(tree), os.path.exists(path(root, "flat_moved")))


    main(sys.argv[1])
    """
).lstrip()


def test_shutil_copy_family_matches_cpython(tmp_path, monkeypatch, pcc_runtime_archive):
    monkeypatch.setenv("PCC_RUNTIME_CC", "pcc")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    src = tmp_path / "shutil_copy.py"
    exe = tmp_path / "shutil_copy"
    src.write_text(_PROGRAM, encoding="utf-8")
    expected_root = tmp_path / "cpython"
    native_root = tmp_path / "native"
    expected_root.mkdir()
    native_root.mkdir()

    expected = subprocess.run(
        [sys.executable, str(src), str(expected_root)],
        capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    compile_python(str(src), str(exe), ir_scaffold_mode="on")
    run = subprocess.run(
        [str(exe), str(native_root)], capture_output=True, text=True, timeout=60,
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout == expected.stdout
