"""threading is a compiled module whose classes a program can subclass."""

import ast
import re
from pathlib import Path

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
    # The current owned provider registers its after-fork hook through os
    # and its lazy deprecated methods directly import warnings.
    assert {"threading", "_thread", "os", "warnings"} <= modules
    # Do not pull in the unrelated parser, traceback and container providers.
    assert not {"builtins", "types", "re", "traceback", "functools", "weakref"} & modules


def test_threading_os_and_warning_edges_have_source_owners():
    source = Path(__file__).resolve().parents[2] / "pcc/stdlib/threading.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    # The actual module initialization registers a fork hook when the target
    # supplies register_at_fork; it is not merely mentioned in a docstring.
    registration = ast.parse(
        'if hasattr(_os, "register_at_fork"):\n'
        '    _os.register_at_fork(after_in_child=_after_fork)\n'
    ).body[0]
    assert any(
        isinstance(node, ast.Import) and any(
            alias.name == "os" and alias.asname == "_os" for alias in node.names
        ) for node in tree.body
    )
    assert any(ast.dump(node) == ast.dump(registration) for node in tree.body)

    # These local imports are present in the current source even though other
    # deprecated methods only look in sys.modules. The closure must retain
    # their provider; this does not certify native warning behavior.
    for class_name, method_name, replacement in (
        ("Condition", "notifyAll", "notify_all"),
        ("Event", "isSet", "is_set"),
    ):
        owner, = (node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name)
        method, = (node for node in owner.body if isinstance(node, ast.FunctionDef) and node.name == method_name)
        assert any(
            isinstance(node, ast.Import) and any(
                alias.name == "warnings" and alias.asname is None for alias in node.names
            ) for node in method.body
        )
        calls = [node for node in ast.walk(method) if isinstance(node, ast.Call)]
        assert any(
            isinstance(node.func, ast.Attribute) and node.func.attr == "warn"
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "warnings"
            and len(node.args) >= 2 and isinstance(node.args[1], ast.Name)
            and node.args[1].id == "DeprecationWarning"
            for node in calls
        )
        # By name or through getattr: the runtime's own condition has the method, not this class's fields.
        assert any(
            ast.dump(node.func) in (
                ast.dump(ast.parse(form, mode="eval").body)
                for form in ("self." + replacement, "getattr(self, " + repr(replacement) + ")")
            )
            for node in calls
        )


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
