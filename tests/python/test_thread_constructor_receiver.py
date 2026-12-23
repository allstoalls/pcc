"""A call on a thread that the same expression creates compiles."""
import pytest

from pcc.frontends.python.pipeline import compile_python


@pytest.mark.parametrize("statement", [
    "threading.Thread(target=work).start()",
    "threading.Thread(target=work, args=(1,)).start()",
    "threading.Thread(target=work, kwargs={'value': 1}).start()",
])
@pytest.mark.parametrize("function", [False, True])
def test_new_thread_is_a_receiver(tmp_path, statement, function):
    source = tmp_path / "program.py"
    body = "def run():\n    " + statement + "\nrun()\n" if function else statement + "\n"
    source.write_text("import threading\ndef work(value=0):\n    return value\n" + body)
    output = tmp_path / "program.ll"
    compile_python(str(source), str(output), emit_llvm_only=True)
    text = output.read_text()
    assert "@py_threading_thread_new(" in text and "@py_threading_thread_start(" in text
