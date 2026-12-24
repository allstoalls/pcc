"""Native os.stat, os.lstat, os.fstat and Path.stat return CPython's record."""

import os
import subprocess
import sys


PROGRAM = '''
import os
import stat
import sys
from pathlib import Path

NAMES = ("st_mode", "st_ino", "st_dev", "st_nlink", "st_uid", "st_gid", "st_size",
         "st_mtime", "st_mtime_ns", "st_ctime", "st_ctime_ns", "st_blksize", "st_blocks",
         "st_rdev", "st_flags", "st_gen", "st_birthtime", "st_birthtime_ns",
         "st_file_attributes", "st_reparse_tag")


def show(label, record):
    print(label, [(name, getattr(record, name)) for name in NAMES if hasattr(record, name)])
    print(label, len(record), record.n_fields, tuple(record)[:7], tuple(record)[8:])


root = sys.argv[1]
# Before any output: a pipe's size is the bytes its reader has not taken yet.
standard_output = os.fstat(1)
for name in ("plain.txt", "tool.EXE", "run.bat", "archive.example", "folder", "read-only", "link", "gone"):
    path = os.path.join(root, name)
    try:
        show(name, os.stat(path))
        show("lstat " + name, os.lstat(path))
        print(name, os.stat(path) == Path(path).stat(), stat.S_ISDIR(os.stat(path).st_mode),
              stat.S_ISREG(os.stat(path).st_mode), stat.S_ISLNK(os.lstat(path).st_mode))
    except OSError as error:
        print(name, type(error).__name__, error.errno, os.path.basename(error.filename))
with open(os.path.join(root, "plain.txt"), "rb") as handle:
    opened = os.fstat(handle.fileno())
    show("fstat", opened)
    print(os.path.samestat(opened, os.stat(os.path.join(root, "plain.txt"))))
    with open(os.path.join(root, "run.bat"), "rb") as other:
        print(os.path.sameopenfile(handle.fileno(), handle.fileno()),
              os.path.sameopenfile(handle.fileno(), other.fileno()))
print(os.path.samefile(os.path.join(root, "folder"), Path(root) / "folder" / ".." / "folder"),
      os.path.samefile(os.path.join(root, "folder"), root))
print(stat.S_ISFIFO(standard_output.st_mode), standard_output.st_size)
try:
    os.fstat(987)
except OSError as error:
    print("fstat", type(error).__name__, error.errno)
try:
    os.close(987)
except OSError as error:
    print("close", type(error).__name__, error.errno, error.args, str(error), error.filename)
'''


def test_native_stat_records_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    root = tmp_path / "files"
    root.mkdir()
    (root / "folder").mkdir()
    for name, size in (("plain.txt", 11), ("tool.EXE", 0), ("run.bat", 3),
                       ("archive.example", 70000), ("read-only", 5)):
        (root / name).write_bytes(b"x" * size)
        # Before and after the Unix epoch, to the 100 ns that NTFS stores.
        when = -86400_123456700 if name == "run.bat" else 1700000000_123456700
        os.utime(root / name, ns=(when, when))
    os.chmod(root / "read-only", 0o444)
    if os.name != "nt":  # A symbolic link needs a privilege on Windows.
        (root / "link").symlink_to("plain.txt")
    source = tmp_path / "records.py"
    source.write_text(PROGRAM, encoding="utf-8")
    executable = tmp_path / ("records.exe" if os.name == "nt" else "records")
    compile_python(str(source), str(executable))
    outputs = []
    for command in ([sys.executable, "-I", str(source)], [str(executable)]):
        result = subprocess.run([*command, str(root)], capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stderr
        outputs.append(result.stdout)
    os.chmod(root / "read-only", 0o644)
    assert outputs[1] == outputs[0]
    assert "gone FileNotFoundError 2 gone" in outputs[0]
