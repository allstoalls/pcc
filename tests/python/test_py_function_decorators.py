from __future__ import annotations

import subprocess
import textwrap

from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.pipeline import compile_python_multi


def test_imported_decorators_are_applied(tmp_path):
    decos = tmp_path / "decos.py"
    decos.write_text(
        textwrap.dedent(
            """
            def times(count, module=None):
                def decorate(function):
                    def run(*args):
                        return function(*args) * count
                    run.module = module
                    return run
                return decorate


            def marked(function):
                function.mark = "seen"
                return function


            def same(function):
                """Return the function."""
                return function


            class Table:
                def __init__(self):
                    self.names = []

                def add(self, name):
                    def keep(function):
                        self.names.append(name)
                        return function
                    return keep


            table = Table()
            """
        ).lstrip(),
        encoding="utf-8",
    )
    entry = tmp_path / "entry.py"
    entry.write_text(
        textwrap.dedent(
            """
            import decos
            from decos import marked, same, table, times


            @times(2, module="entry")
            def named() -> int:
                return 21


            @decos.times(3)
            def dotted(x):
                return x + 1


            @table.add("third")
            @marked
            def third():
                return "third"


            @same
            def unchanged():
                return "same"


            class Box:
                @decos.times(4)
                def value(self):
                    return 1

                @table.add("method")
                def method(self):
                    return 2


            print(named(), named.module, dotted(1), third(), third.mark, unchanged())
            print(Box().value(), Box().method(), table.names)
            """
        ).lstrip(),
        encoding="utf-8",
    )
    exe = tmp_path / "decorated.out"

    compile_python_multi(
        [str(decos), str(entry)],
        str(exe),
        entry_module="entry",
        module_names=["decos", "entry"],
    )
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert run.returncode == 0, run.stderr
    assert run.stdout == "42 entry 6 third seen same\n4 2 ['third', 'method']\n"


def test_a_decorator_that_cannot_be_called_raises(tmp_path):
    entry = tmp_path / "entry.py"
    entry.write_text(
        textwrap.dedent(
            """
            def dispatch(value):
                return value

            decorator_factory = 0

            @decorator_factory(dispatch, module="entry")
            def value() -> int:
                return 43

            print(value())
            """
        ).lstrip(),
        encoding="utf-8",
    )
    exe = tmp_path / "module_global_decorator.out"

    compile_python(
        str(entry),
        str(exe),
        backend="self",
        ir_scaffold_mode="on",
    )
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert (run.returncode, run.stdout) == (1, "")
    assert run.stderr.endswith("TypeError: 'int' object is not callable\n")


def test_function_decorated_by_an_object_takes_keywords(tmp_path):
    entry = tmp_path / "entry_kwargs.py"
    entry.write_text(
        textwrap.dedent(
            """
            class Registry:
                def __init__(self):
                    self.found = {}

                def __call__(self, dispatcher, module=None):
                    def decorate(function):
                        self.found[function.__name__] = (dispatcher(module), function)
                        return function
                    return decorate

            decorator_factory = Registry()

            def dispatch(value):
                return value + "!"

            @decorator_factory(dispatch, module="entry")
            def value(x: int, y: int = 0) -> int:
                return x + y

            print(value(40, y=4), decorator_factory.found["value"][0], decorator_factory.found["value"][1] is value)
            """
        ).lstrip(),
        encoding="utf-8",
    )
    exe = tmp_path / "noop_decorator_kwargs.out"

    compile_python(
        str(entry),
        str(exe),
        backend="self",
        ir_scaffold_mode="on",
    )
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert run.returncode == 0, run.stderr
    assert run.stdout == "44 entry! True\n"


def test_native_decorated_function_call_accepts_kwargs_for_codegen(tmp_path):
    entry = tmp_path / "native_decorator_kwargs.py"
    entry.write_text(
        textwrap.dedent(
            """
            def identity(fn):
                return fn

            @identity
            def value(x: int, y: int = 0) -> int:
                return x + y

            result = value(40, y=4)
            print(result)
            """
        ).lstrip(),
        encoding="utf-8",
    )
    exe = tmp_path / "native_decorator_kwargs.out"

    compile_python(
        str(entry),
        str(exe),
        backend="self",
        ir_scaffold_mode="on",
    )


def test_imported_singledispatch_is_applied(tmp_path):
    # A bare decorator imported from functools: pcc compiles its own
    # functools (pcc/stdlib/functools.py), so singledispatch is a compiled
    # function the definition applies, and f is its dispatching wrapper.
    # A call with an unregistered class runs the original function.
    src = tmp_path / "bare_dec.py"
    src.write_text(
        textwrap.dedent(
            """
            from functools import singledispatch


            @singledispatch
            def f(x):
                return x + 1


            def main() -> int:
                print(f(1))
                return 0


            main()
            """
        ).lstrip(),
        encoding="utf-8",
    )
    exe = tmp_path / "bare_dec.out"
    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
    )
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert run.returncode == 0, run.stderr
    assert run.stdout == "2\n"


def test_same_module_bare_decorator_still_applies(tmp_path):
    # Boundary pin for the bare-imported-decorator metadata rule: a bare
    # decorator DEFINED IN THE SAME MODULE is semantic user code and must
    # keep applying for real (not be swallowed as metadata).
    src = tmp_path / "same_dec.py"
    src.write_text(
        textwrap.dedent(
            """
            def double_result(f):
                def wrapped(x: int) -> int:
                    return f(x) * 2
                return wrapped


            @double_result
            def g(x: int) -> int:
                return x + 1


            def main() -> int:
                print(g(3))
                return 0


            main()
            """
        ).lstrip(),
        encoding="utf-8",
    )
    exe = tmp_path / "same_dec.out"
    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
    )
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert run.returncode == 0, run.stderr
    assert run.stdout == "8\n"


def test_same_module_decorator_varargs_wrapper_forwards_args_self_backend(tmp_path):
    src = tmp_path / "same_dec_varargs.py"
    src.write_text(
        textwrap.dedent(
            """
            def bump_result(f):
                def wrapped(*args):
                    return f(*args) + 1
                return wrapped


            @bump_result
            def add(a, b):
                return a + b


            def main():
                print(add(2, 3))


            main()
            """
        ).lstrip(),
        encoding="utf-8",
    )
    exe = tmp_path / "same_dec_varargs.out"
    compile_python(
        str(src),
        str(exe),
        backend="self",
        ir_scaffold_mode="on",
    )
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert run.returncode == 0, run.stderr
    assert run.stdout == "6\n"


def test_module_global_partial_decorator_factory_replaces_function_self_backend(
    tmp_path,
):
    src = tmp_path / "partial_factory_decorator.py"
    src.write_text(
        textwrap.dedent(
            """
            import functools


            def choose_implementation(implementation, module=None):
                def decorator(dispatcher):
                    return implementation
                return decorator


            def implementation(value):
                return value + 10


            decorator_factory = functools.partial(
                choose_implementation, module="entry"
            )


            @decorator_factory(implementation)
            def public(value):
                return (value,)


            print(globals()["public"](2))
            """
        ).lstrip(),
        encoding="utf-8",
    )
    exe = tmp_path / "partial_factory_decorator.out"
    compile_python(
        str(src),
        str(exe),
        backend="self",
        ir_scaffold_mode="on",
    )
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert run.returncode == 0, run.stderr
    assert run.stdout == "12\n"


def test_cross_module_calls_use_partial_decorator_replacement_self_backend(
    tmp_path,
):
    provider = tmp_path / "provider.py"
    provider.write_text(
        textwrap.dedent(
            """
            import functools


            def choose_implementation(implementation, module=None):
                def decorator(dispatcher):
                    return implementation
                return decorator


            def implementation(value):
                return value + 10


            decorator_factory = functools.partial(
                choose_implementation, module="provider"
            )


            @decorator_factory(implementation)
            def public(value):
                return (value,)
            """
        ).lstrip(),
        encoding="utf-8",
    )
    entry = tmp_path / "entry.py"
    entry.write_text(
        textwrap.dedent(
            """
            import provider
            from provider import public

            print(public(2))
            print(provider.public(3))
            """
        ).lstrip(),
        encoding="utf-8",
    )
    exe = tmp_path / "cross_module_partial_factory_decorator.out"
    compile_python_multi(
        [str(provider), str(entry)],
        str(exe),
        entry_module="entry",
        module_names=["provider", "entry"],
        backend="self",
        ir_scaffold_mode="on",
    )
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert run.returncode == 0, run.stderr
    assert run.stdout == "12\n13\n"
