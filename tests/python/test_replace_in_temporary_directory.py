"""``os.replace`` inside a live ``tempfile.TemporaryDirectory``."""

from tests.python.cpython_comparison import run_both


def test_files_and_directories_are_renamed_while_the_directory_is_owned(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, """
import os
import tempfile


def write(path, text):
    with open(path, "w") as stream:
        stream.write(text)


def read(path):
    with open(path) as stream:
        return stream.read()


with tempfile.TemporaryDirectory(prefix="replace_") as directory:
    new = os.path.join(directory, "program.exe")
    write(new + ".tmp", "first")
    os.replace(new + ".tmp", new)
    print(sorted(os.listdir(directory)), read(new))
    write(new + ".tmp", "second")
    os.replace(new + ".tmp", new)
    print(sorted(os.listdir(directory)), read(new))
    os.mkdir(os.path.join(directory, "a"))
    write(os.path.join(directory, "a", "inside"), "kept")
    os.rename(os.path.join(directory, "a"), os.path.join(directory, "b"))
    print(sorted(os.listdir(directory)), read(os.path.join(directory, "b", "inside")))
    try:
        os.replace(os.path.join(directory, "missing"), new)
    except FileNotFoundError:
        print("missing", read(new))
print(os.path.exists(directory))
""")
