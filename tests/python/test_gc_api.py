"""GC module API contract — `gc.collect / disable / enable / is_tracked
/ is_finalized / get_count / get_objects / get_referents / get_referrers
/ freeze / unfreeze`.

Modeled after CPython's `Lib/test/test_gc.py` (52 tests). The native pcc
surface is intentionally smaller, but every test in this file is now a live
regression gate for implemented Phase G5 behavior.
"""
from __future__ import annotations

import subprocess
import textwrap

def _compile_and_run(tmp_path, source: str) -> subprocess.CompletedProcess[str]:
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
    compile_python(str(src), str(exe), ir_scaffold_mode="on")
    return subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=60,
    )


# ---------------------------------------------------------------------------
# gc.collect / gc.disable / gc.enable
# ---------------------------------------------------------------------------


def test_gc_collect_returns_int(tmp_path):
    """`gc.collect()` returns the number of unreachable objects found."""
    result = _compile_and_run(tmp_path, """
        import gc
        def main() -> None:
            n = gc.collect()
            print(type(n).__name__)   # 'int'
            print(n >= 0)
        if __name__ == "__main__":
            main()
        """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().split("\n") == ["int", "True"]


def test_gc_disable_isenabled(tmp_path):
    result = _compile_and_run(tmp_path, """
        import gc
        def main() -> None:
            gc.disable()
            print(gc.isenabled())     # False
            gc.enable()
            print(gc.isenabled())     # True
        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip().split("\n") == ["False", "True"]


def test_gc_collect_works_when_disabled(tmp_path):
    """When auto-GC is disabled, manual `gc.collect()` still works."""
    result = _compile_and_run(tmp_path, """
        import gc
        class N:
            pass
        def make_cycle():
            a = N(); b = N()
            a.peer = b; b.peer = a
            return None
        def main() -> None:
            gc.disable()
            make_cycle()
            n = gc.collect()
            print(n >= 2)
            gc.enable()
        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip() == "True"


# ---------------------------------------------------------------------------
# gc.get_count / gc.get_threshold / gc.set_threshold
# ---------------------------------------------------------------------------


def test_get_count_returns_3tuple(tmp_path):
    """CPython contract: `gc.get_count()` returns `(gen0, gen1, gen2)`.
    pcc may not have generations but must return some 3-tuple."""
    result = _compile_and_run(tmp_path, """
        import gc
        def main() -> None:
            c = gc.get_count()
            print(type(c).__name__)
            print(len(c))
            print(all(type(x).__name__ == 'int' for x in c))
        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip().split("\n") == ["tuple", "3", "True"]


def test_get_set_threshold(tmp_path):
    result = _compile_and_run(tmp_path, """
        import gc
        def main() -> None:
            t = gc.get_threshold()
            print(len(t) == 3)
            gc.set_threshold(700, 10, 10)
            print(gc.get_threshold() == (700, 10, 10))
        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip().split("\n") == ["True", "True"]


# ---------------------------------------------------------------------------
# gc.is_tracked
# ---------------------------------------------------------------------------


def test_is_tracked_atomic_types_false(tmp_path):
    """Atomic immutable types are NOT tracked. CPython contract."""
    result = _compile_and_run(tmp_path, """
        import gc
        def main() -> None:
            print(gc.is_tracked(None))
            print(gc.is_tracked(1))
            print(gc.is_tracked(1.0))
            print(gc.is_tracked(True))
            print(gc.is_tracked("a"))
            print(gc.is_tracked(b"a"))
        if __name__ == "__main__":
            main()
        """)
    out = result.stdout.strip().split("\n")
    assert out == ["False"] * 6


def test_is_tracked_containers_true(tmp_path):
    """Mutable containers + user instances ARE tracked."""
    result = _compile_and_run(tmp_path, """
        import gc
        class C: pass
        def main() -> None:
            print(gc.is_tracked([1, 2]))
            print(gc.is_tracked({"a": 1}))
            print(gc.is_tracked(C()))
            # Flat atomic tuples and the canonical empty tuple stay untracked.
            # Nonempty nested tuples are conservatively tracked until a
            # construction seal can justify immutability across all stores.
            print(gc.is_tracked((1, 2)))
            print(gc.is_tracked(((),)))
            print(gc.is_tracked(((1, 2), (3, 4))))
            t = (1,)
            i: int = 0
            while i < 20:
                t = (t,)
                i = i + 1
            print(gc.is_tracked(t))
        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip().split("\n") == [
        "True", "True", "True", "False", "False", "True", "True"
    ]


# ---------------------------------------------------------------------------
# gc.is_finalized
# ---------------------------------------------------------------------------


def test_is_finalized_atomic_false(tmp_path):
    result = _compile_and_run(tmp_path, """
        import gc
        def main() -> None:
            print(gc.is_finalized(3))   # not even tracked
            print(gc.is_finalized(None))
        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip().split("\n") == ["False", "False"]


# ---------------------------------------------------------------------------
# gc.get_objects / gc.get_referents / gc.get_referrers
# ---------------------------------------------------------------------------


def test_get_objects_finds_self_referential_list(tmp_path):
    result = _compile_and_run(tmp_path, """
        import gc
        def main() -> None:
            gc.collect()
            L = []
            L.append(L)
            seen = False
            self_seen = False
            objs = gc.get_objects()
            for o in objs:
                if o is L:
                    seen = True
                if o is objs:
                    self_seen = True
            print(seen)
            print(self_seen)
        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip().split("\n") == ["True", "False"]


def test_get_referents_returns_outgoing(tmp_path):
    """For container `c`, `gc.get_referents(c)` returns objects c
    points to."""
    result = _compile_and_run(tmp_path, """
        import gc
        def main() -> None:
            target = "hello"
            xs = [target, 1, 2]
            refs = gc.get_referents(xs)
            print(any(r is target for r in refs))
        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip() == "True"


def test_get_referrers_finds_holder(tmp_path):
    """For object `obj`, `gc.get_referrers(obj)` returns containers
    that reference it."""
    result = _compile_and_run(tmp_path, """
        import gc
        def main() -> None:
            target = []
            holder = [target]
            gc.collect()    # stabilize
            refs = gc.get_referrers(target)
            print(any(r is holder for r in refs))
        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip() == "True"


# ---------------------------------------------------------------------------
# gc.get_stats
# ---------------------------------------------------------------------------


def test_get_stats_has_required_keys(tmp_path):
    """CPython's `gc.get_stats()` returns one dict per generation, three,
    each with the same five keys; 'duration' is a float."""
    result = _compile_and_run(tmp_path, """
        import gc
        def main() -> None:
            stats = gc.get_stats()
            print(type(stats).__name__)         # 'list'
            print(len(stats))
            for d in stats:
                print(sorted(d))
                print(type(d['duration']).__name__, type(d['candidates']).__name__)
        if __name__ == "__main__":
            main()
        """)
    keys = "['candidates', 'collected', 'collections', 'duration', 'uncollectable']"
    assert result.stdout.strip().split("\n") == [
        "list", "3", *([keys, "float int"] * 3),
    ]


def test_get_stats_counts_collections_by_generation(tmp_path):
    """gc.collect(n) counts for generation n and automatic collections for
    the generation they examine, with what they collected and how long."""
    result = _compile_and_run(tmp_path, """
        import gc

        class Node:
            pass

        def cycles(count):
            for _ in range(count):
                node = Node()
                node.me = node

        def change(before):
            return [
                {key: new[key] - old[key] for key in old}
                for old, new in zip(before, gc.get_stats())
            ]

        def main() -> None:
            gc.collect()
            gc.disable()
            for generation in (0, 1, 2):
                before = gc.get_stats()
                cycles(100)
                collected = gc.collect(generation)
                rows = change(before)
                print([row["collections"] for row in rows], collected >= 100,
                      rows[generation]["collected"] == collected,
                      rows[generation]["candidates"] >= collected,
                      rows[generation]["duration"] > 0.0,
                      sum(row["uncollectable"] for row in rows))
            gc.enable()
            before = gc.get_stats()
            cycles(100000)
            rows = change(before)
            print(rows[0]["collections"] > 10, rows[0]["duration"] > 0.0,
                  sum(row["collected"] for row in rows) > 80000)

        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip().split("\n") == [
        "[1, 0, 0] True True True True 0",
        "[0, 1, 0] True True True True 0",
        "[0, 0, 1] True True True True 0",
        "True True True",
    ], result.stderr


def test_gc_results_are_operands_directly(tmp_path):
    """Each gc.* result can be compared or passed on without a name."""
    result = _compile_and_run(tmp_path, """
        import gc
        def main() -> None:
            print(len(gc.get_count()), type(gc.get_count()).__name__)
            print(gc.get_threshold() == gc.get_threshold())
            print(len(gc.get_stats()), gc.get_stats() == gc.get_stats())
            print(sorted(gc.get_stats()[2]) == sorted(gc.get_stats()[0]))
        if __name__ == "__main__":
            main()
        """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().split("\n") == [
        "3 tuple", "True", "3 True", "True",
    ]


def test_questions_about_a_temporary_keep_nothing(tmp_path):
    """An argument that only the call holds dies with it."""
    result = _compile_and_run(tmp_path, """
        import gc

        class Asked:
            def __init__(self, name):
                self.name = name

            def __del__(self):
                print("gone", self.name)

        def main() -> None:
            print(gc.is_tracked(Asked("is_tracked")))
            print(gc.is_finalized(Asked("is_finalized")))
            print("get_referents" in gc.get_referents(Asked("get_referents")))
            print(len(gc.get_referrers(Asked("get_referrers"))))
            holder = [Asked("held")]
            print(gc.is_tracked(holder[0]), holder[0].name)
        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip().split("\n") == [
        "gone is_tracked", "True", "gone is_finalized", "False", "gone get_referents", "True",
        "gone get_referrers", "0", "True held", "gone held",
    ]


# ---------------------------------------------------------------------------
# gc.freeze / gc.unfreeze (CPython 3.7+)
# ---------------------------------------------------------------------------


def test_freeze_unfreeze(tmp_path):
    result = _compile_and_run(tmp_path, """
        import gc
        def main() -> None:
            gc.freeze()
            print(gc.get_freeze_count() > 0)
            gc.unfreeze()
            print(gc.get_freeze_count() == 0)
        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip().split("\n") == ["True", "True"]


# ---------------------------------------------------------------------------
# gc.garbage — uncollectable list
# ---------------------------------------------------------------------------


def test_garbage_starts_empty(tmp_path):
    result = _compile_and_run(tmp_path, """
        import gc
        def main() -> None:
            print(type(gc.garbage).__name__)    # 'list'
            print(len(gc.garbage) == 0)         # nothing uncollectable yet
        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip().split("\n") == ["list", "True"]


# ---------------------------------------------------------------------------
# gc.collect(generation) — generational interface (may be no-op for pcc)
# ---------------------------------------------------------------------------


def test_collect_generation_arg(tmp_path):
    """`gc.collect(0)` collects only generation 0; pcc without
    generations should accept the arg as a no-op or treat as
    full-collect."""
    result = _compile_and_run(tmp_path, """
        import gc
        def main() -> None:
            n0 = gc.collect(0)
            n1 = gc.collect(1)
            n2 = gc.collect(2)
            print(n0 >= 0)
            print(n1 >= 0)
            print(n2 >= 0)
        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip().split("\n") == ["True", "True", "True"]


# ---------------------------------------------------------------------------
# gc callbacks
# ---------------------------------------------------------------------------


def test_callbacks_fire_on_collect(tmp_path):
    """Callbacks registered in `gc.callbacks` fire with phase="start"
    and phase="stop" around each collection."""
    result = _compile_and_run(tmp_path, """
        import gc

        observed = []
        def cb(phase, info):
            observed.append(phase)

        def main() -> None:
            gc.callbacks.append(cb)
            gc.collect()
            gc.callbacks.remove(cb)
            gc.collect()
            print("start" in observed)
            print("stop" in observed)
            print(len(observed))
        if __name__ == "__main__":
            main()
        """)
    assert result.stdout.strip().split("\n") == ["True", "True", "2"]
