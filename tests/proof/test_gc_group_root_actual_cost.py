"""Check cost on the same physical memory walk as the production grouping source."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import collector_groups_source as source, extract, gc_group_root_actual_cost as model
from pcc.proof.memory import At, Done, Gone, Link, Mem, Null, Tables, load_ptr, store
from pcc.proof.prelude import Nil, Refl


def _walk(memory, node, parent):
    if node == parent:
        return model.AtRoot(Refl()), memory, node
    above = load_ptr(memory, parent, 8).value
    changed = store(memory, node, 8, Link(above)).memory
    following = load_ptr(changed, above, 8).value
    rest, end, root = _walk(changed, above, following)
    return model.Halve(above, changed, following, Refl(), Refl(), Refl(), Refl(), rest), end, root


def test_group_root_model_is_actual_source():
    assert Path(source.__file__).read_text() == extract.translate_groups()


def test_root_walk_counts_and_changes():
    world = Tables(lambda _: Null(), lambda _: Nil(), lambda _: True, Nil(), True, lambda _: lambda _: False)
    for depth in range(33):
        memory = Mem(lambda b: lambda o: Link(At(min(b+1, depth), 0)) if o == 8 else Gone(), lambda _: Gone(), depth+1)
        start = At(0, 0)
        parent = load_ptr(memory, start, 8).value
        trace, end, root = _walk(memory, start, parent)
        fuel = depth+1
        result = source.group_root(fuel, world, memory, start)
        assert isinstance(result, Done) and root == result.value == At(depth, 0)
        args = (world, fuel, memory, start, parent, end, root, trace)
        rounds = (depth+1)//2
        assert model.iterations(*args) == rounds
        assert 1+model.reads(*args) == 1+2*rounds
        assert model.writes(*args) == rounds
        for i in range(depth+1):
            expect = At(i+2 if i%2 == 0 and i < depth-1 else min(i+1, depth), 0)
            assert load_ptr(result.memory, At(i, 0), 8).value == expect
            assert load_ptr(end, At(i, 0), 8).value == expect


def test_independent_group_root_cost(tmp_path):
    cert = tmp_path / 'group-root-cost.cert'
    for args in (["-m", "pcc.proof", "export", str(cert), str(Path(model.__file__))],
                 ["-m", "pcc.proof.recheck", str(cert)]):
        result = subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=1500)
        assert result.returncode == 0, (result.stdout, result.stderr)
