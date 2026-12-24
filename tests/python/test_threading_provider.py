"""threading is a compiled module whose classes a program can subclass."""

import re

import pytest


def _closure(tmp_path, source):
    from pcc.frontends.python import pipeline_dependency_closure as closure

    program = tmp_path / "prog.py"
    program.write_text(source)
    return set(closure._prepare_multi_source_compile_closure(
        [str(program)], ["prog"], ir_scaffold_mode="on", recursive_stdlib=True,
        entry_module="prog")[1])


@pytest.mark.parametrize("source", [
    "import threading\nlock = threading.Lock()\nprint(threading.get_ident() > 0)\n",
    "from threading import Event, Condition\nprint(Event().is_set())\n",
])
def test_a_program_using_only_native_objects_compiles_no_provider(tmp_path, source):
    assert _closure(tmp_path, source) == {"prog"}


def test_a_program_with_threads_compiles_a_small_provider(tmp_path):
    modules = _closure(tmp_path, "import threading\nthreading.Thread(target=print).start()\n")
    assert {"threading", "_thread"} <= modules
    # traceback, warnings, functools and weakref bring in the parser and re.
    # As in CPython, threading registers a function that os.fork() calls.
    assert not {"builtins", "types", "re", "traceback", "warnings", "functools", "weakref"} & modules


PROGRAM = '''\
import threading


class Worker(threading.Thread):
    def __init__(self, out):
        super().__init__(name="worker")
        self.out = out

    def run(self):
        self.out.append(threading.current_thread().name)


class Values(threading.local):
    def __init__(self, start):
        self.value = start


def main():
    out = []
    worker = Worker(out)
    worker.start()
    worker.join()
    print(out, Values(3).value)


main()
'''


def test_subclasses_of_provider_classes_lower_and_the_program_joins_its_threads(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "prog.py"
    source.write_text(PROGRAM)
    llvm = tmp_path / "prog.ll"
    compile_python(str(source), str(llvm), backend="self", emit_llvm_only=True, recursive_stdlib=True)
    text = llvm.read_text()
    # The warnings module keeps functions whose imports this program leaves out.
    stubs = re.findall(r"^define [^\n]+@(\w+)\([^\n]*\nstrict\.nolib\.stub:", text, re.MULTILINE)
    assert [name for name in stubs if name.startswith(("user_threading_", "user__thread_"))] == []
    assert "@py_super_getattr(" in re.search(
        r"^define [^\n]*@user_prog_Worker___init__\(.*?^}", text, re.M | re.S)[0]
    # CPython's threading._shutdown() runs before the modules are torn down.
    end = re.search(r"^define internal [^\n]*@_pcc_py_program_end\(.*?^}", text, re.M | re.S)[0]
    assert "@.pcc.program.end.module.threading," in end and "@.pcc.program.end.call.threading," in end
    main = re.search(r"^define [^\n]*@main\(.*?^}", text, re.M | re.S)[0]
    assert main.index("@_pcc_py_program_end(") < main.index("_module_fini")
