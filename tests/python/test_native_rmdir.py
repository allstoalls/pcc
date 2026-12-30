import os
import subprocess

from pcc.frontends.python.pipeline import compile_python


def test_native_rmdir_preserves_nonempty_directories_and_removes_empty_ones(tmp_path, pcc_runtime_archive):
    source = tmp_path / "remove_dir.py"
    source.write_text('''
import os
import sys
def main():
    root = sys.argv[1]
    os.makedirs(root, mode=0o700, exist_ok=False)
    with open(root + "/file", "w") as stream:
        stream.write("kept")
    try:
        os.rmdir(root)
    except OSError:
        print("nonempty kept")
    os.unlink(root + "/file")
    os.rmdir(root)
    print(os.path.exists(root))
main()
''')
    output = tmp_path / "remove_dir"
    compile_python(str(source), str(output), backend="self",
                   runtime_archive=str(pcc_runtime_archive))
    directory = tmp_path / ("directory-" + "0")
    result = subprocess.run([str(output), str(directory)], capture_output=True, text=True,
                            env=dict(os.environ), timeout=10)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "nonempty kept\nFalse\n"
    assert not directory.exists()
