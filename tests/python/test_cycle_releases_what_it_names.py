"""An object in a garbage cycle lets go of everything that it names.

The collector empties the slots of the objects that it frees. What such a slot
named and other code still uses must have one reference less afterwards, and
what nothing else uses must go, for each kind of container and for the key as
well as the value of a dict.
"""

import subprocess
import sys
import textwrap

import pytest

PROGRAMS = {
    "counts": """
        import gc
        import sys


        class Token:
            pass


        class Holder:
            pass


        def in_dict_value(token):
            d = {}
            d["me"] = d
            d["token"] = token


        def in_dict_key(token):
            d = {}
            d["me"] = d
            d[token] = 1


        def in_both(token):
            d = {token: token}
            d["me"] = d


        def after_a_deletion(token):
            d = {"gone": token, "kept": token}
            del d["gone"]
            d["me"] = d


        def in_list(token):
            items = [token]
            items.append(items)


        def in_tuple(token):
            items = []
            items.append((token, items))


        def in_set(token):
            items = {token}
            holder = Holder()
            holder.items, holder.me = items, holder


        def in_instance(token):
            holder = Holder()
            holder.token, holder.me = token, holder


        def in_closure(token):
            def inner(n):
                return inner(n - 1) if n else token

            inner(1)


        def in_function_attribute(token):
            def inner():
                return inner

            inner.token = token


        def in_default(token):
            def inner(value=token):
                return inner


        makers = (
            in_dict_value, in_dict_key, in_both, after_a_deletion, in_list, in_tuple, in_set, in_instance, in_closure,
            in_function_attribute, in_default,
        )
        gc.collect()
        for make in makers:
            for token in (Token(), "text " * 9 + make.__name__, (make.__name__, 1.5)):
                before = sys.getrefcount(token)
                for _ in range(20):
                    make(token)
                gc.collect()
                after = sys.getrefcount(token)
                print(make.__name__, type(token).__name__, after - before)
        """,
    "ends": """
        import gc
        import weakref


        class Token:
            def __init__(self, name):
                self.name = name

            def __del__(self):
                print("end of", self.name)


        def value():
            d = {}
            d["me"] = d
            d["token"] = Token("a value")


        def key():
            d = {}
            d["me"] = d
            d[Token("a key")] = 1


        def text(watched):
            class Text(str):
                pass

            d = {}
            d["me"] = d
            d["text"] = Text("a text")
            watched.append(weakref.ref(d["text"]))


        watched = []
        for make in (value, key):
            make()
            gc.collect()
        text(watched)
        gc.collect()
        print([one() for one in watched])
        """,
}


@pytest.mark.parametrize("name", PROGRAMS)
def test_what_a_dead_cycle_named_is_let_go(name, tmp_path, python_program_compiler, pcc_runtime_archive):
    source, binary = tmp_path / f"{name}.py", tmp_path / f"{name}.out"
    source.write_text(textwrap.dedent(PROGRAMS[name]), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=pcc_runtime_archive)
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stdout, native.stderr) == (0, expected.stdout, "")
