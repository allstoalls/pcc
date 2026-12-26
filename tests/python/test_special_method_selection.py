"""Special methods that a class selects, and that it lacks, as the class changes.

``with``, ``hash()``, sets, dicts and the end of an object ask a class for
``__enter__``, ``__exit__``, ``__hash__``, ``__eq__`` and ``__del__`` each time.
The runtime keeps the answers, so these programs change the class in between,
and use every kind of signature that such a method can have.
"""

import subprocess
import sys
import textwrap

import pytest

PROGRAMS = {
    "context": """
        import _thread
        import gc
        import threading
        import traceback as tb


        class Star:
            def __enter__(self, *extra):
                print("enter", extra)
                return self

            def __exit__(self, *info):
                print("exit", len(info), info[0] and info[0].__name__, str(info[1]), info[2] is not None)
                return info[0] is KeyError


        class Defaults:
            def __enter__(self, value=7, **more):
                return value, more

            def __exit__(self, kind, value, traceback, extra="x", *, flag=False):
                print("left", kind, value, traceback is None, extra, flag)


        class Wrong:
            def __enter__(self, needed):
                pass

            def __exit__(self, *info):
                print("not reached")


        class Raises:
            def __enter__(self):
                return 1

            def __exit__(self, *info):
                raise ValueError("from exit")


        class Falsy:
            def __bool__(self):
                raise RuntimeError("no truth")


        class Answers:
            def __init__(self, answer):
                self.answer = answer

            def __enter__(self):
                return self

            def __exit__(self, *info):
                return self.answer


        def attempt(work, *args):
            try:
                print(work.__name__, work(*args))
            except Exception as error:
                print(work.__name__, type(error).__name__, error, repr(error.__context__))


        def leaves(manager):
            with manager as got:
                return got if isinstance(got, (int, tuple)) else "entered"


        def fails(manager, error):
            with manager:
                raise error
            return "swallowed"


        for manager in (Star(), Defaults(), Wrong(), Raises(), threading.Lock(), threading.RLock(), Answers([])):
            attempt(leaves, manager)
            attempt(fails, manager, KeyError("k"))
            attempt(fails, manager, TypeError("t"))
        attempt(fails, Answers(Falsy()), KeyError("k"))
        attempt(fails, Answers("yes"), KeyError("k"))

        class Frames:
            def __enter__(self):
                return self

            def __exit__(self, kind, value, traceback):
                print(traceback is value.__traceback__, [one.name for one in tb.extract_tb(traceback)])


        def deeper(error):
            raise error


        def frames(error):
            with Frames():
                with Frames(), threading.Lock():
                    deeper(error)


        attempt(frames, KeyError("deep"))

        lock, rlock = threading.Lock(), threading.RLock()
        for one in [lock, rlock]:
            with one as got:
                print(got, one.locked() if one is lock else one._is_owned())
            print(one.acquire(False))
            one.release()
        with rlock:
            with rlock:
                print(rlock._recursion_count())
            print(rlock._recursion_count())


        def released_inside(one):
            with one:
                one.release()


        attempt(released_inside, lock)
        attempt(released_inside, rlock)


        class Later:
            def __enter__(self):
                return "first"

            def __exit__(self, *info):
                print("first exit")


        later = Later()
        later.__enter__ = lambda: "of the instance"
        attempt(leaves, later)
        Later.__exit__ = lambda self, *info: print("second exit", len(info))
        with later as got:
            print(got)
        Later.__exit__ = lambda self, kind, value, traceback: print("third exit", kind)
        with later as got:
            Later.__enter__ = staticmethod(lambda: "static")
            print(got)
        with later as got:
            print(got)
        del Later.__exit__
        attempt(leaves, later)


        class Token:
            def __del__(self):
                print("token ends")


        class Holds:
            def __enter__(self):
                return Token()

            def __exit__(self, *info):
                return None


        def drops():
            with Holds() as token:
                print("inside")
            del token
            print("after")


        drops()
        gc.collect()
        """,
    "identity": """
        class Plain:
            pass


        class Base:
            pass


        class Text(str):
            pass


        class Number(int):
            pass


        class Table(dict):
            pass


        def used(x):
            s = set()
            s.add(x)
            d = {x: 1}
            return x in s, d[x], len(s | {x}), hash(x) == hash(x)


        def attempt(work, *args):
            try:
                print(work(*args))
            except Exception as error:
                print(type(error).__name__, error)


        first, second = Plain(), Plain()
        for _ in range(3):
            attempt(used, first)
        print({first: 1}.get(second), hash(first) == object.__hash__(first))
        Plain.__hash__ = lambda self: 41
        print(hash(first), hash(second), len({first, second}))
        Plain.__eq__ = lambda self, other: True
        print(len({first, second}), {first: "same"}[second])
        del Plain.__hash__
        attempt(used, first)
        del Plain.__eq__
        attempt(used, first)
        Plain.__hash__ = None
        attempt(used, first)
        del Plain.__hash__
        attempt(used, first)


        class Below(Base):
            pass


        below = Below()
        attempt(used, below)
        Base.__eq__ = lambda self, other: self is other
        attempt(used, below)
        Base.__hash__ = lambda self: "text"
        attempt(used, below)
        Base.__hash__ = lambda self: -1
        print(hash(below), used(below))
        Below.__hash__ = lambda self: 2 ** 70
        print(hash(below) == hash(2 ** 70), used(below))

        print(used(Text("abc")), {Text("abc"): 1}["abc"], hash(Text("abc")) == hash("abc"))
        print(used(Number(12)), {Number(12): 1}[12], hash(Number(12)))
        attempt(used, Table(a=1))


        class Equal:
            def __eq__(self, other):
                return True


        attempt(used, Equal())
        """,
    "finalizers": """
        import gc


        class Base:
            pass


        class Below(Base):
            pass


        def ends(kind):
            made = kind()
            made.me = [1]
            del made


        def cycle(kind):
            made = kind()
            made.me = made
            del made
            gc.collect()


        class Watched:
            def __del__(self):
                print("watched")


        for work in (ends, cycle):
            work(Below)
            work(Watched)
            Base.__del__ = lambda self: print("base", type(self).__name__)
            work(Below)
            work(Base)
            Below.__del__ = lambda self: print("below")
            work(Below)
            del Below.__del__
            work(Below)
            del Base.__del__
            work(Below)
            print("round")
        """,
}


@pytest.mark.parametrize("name", PROGRAMS)
def test_selection_follows_the_class(name, tmp_path, python_program_compiler, pcc_runtime_archive):
    source, binary = tmp_path / f"{name}.py", tmp_path / f"{name}.out"
    source.write_text(textwrap.dedent(PROGRAMS[name]), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=pcc_runtime_archive)
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stdout, native.stderr) == (0, expected.stdout, "")
