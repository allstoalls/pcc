"""gc.freeze() keeps objects out of collections, and gc.unfreeze() gives them back.

The programs run next to CPython. pcc/proof/permanent_generation.py says that
only the generation of an object changes.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

FREEZE = r'''
import gc
import json
import weakref


class Node:
    pass


def cycle(name):
    node = Node()
    node.me = node
    weakref.finalize(node, gone.append, name)
    return node


def there(one):
    return any(other is one for other in gc.get_objects())


gone, seen = [], []
kept, dropped, single = cycle("kept"), cycle("dropped"), Node()
weakref.finalize(single, gone.append, "single")
kept.table = {"list": [kept, (1, dropped)]}
seen.append([gc.get_freeze_count(), there(kept)])
gc.freeze()
seen.append([gc.get_freeze_count() > 10, there(kept), gc.is_tracked(kept), gc.is_tracked(kept.table), gc.is_tracked(single)])
# Garbage of the permanent generation stays, and a count still ends an object.
kept.table = None
del dropped
del single
gc.collect()
seen.append([list(gone), there(kept)])
# What a frozen object refers to is used, new garbage goes.
kept.child = cycle("child of a frozen object")
new = cycle("new")
new.kept = kept
del new
gc.collect()
seen.append([list(gone), kept.child.me is kept.child, there(kept.child)])
del kept.child
gc.collect()
seen.append(list(gone))
gc.unfreeze()
seen.append([gc.get_freeze_count(), there(kept), gc.is_tracked(kept)])
gc.collect()
seen.append([list(gone), kept.me is kept])
del kept
gc.collect()
seen.append(sorted(gone))


class Late:
    def __init__(self):
        self.me = self

    def __del__(self):
        gc.freeze()
        gc.unfreeze()
        seen.append("finalized")


Late()
gc.collect()
print(json.dumps(seen))
'''

MIXED = r'''
import gc
import json
import random


class Node:
    count = 0

    def __init__(self, other):
        self.other, self.me = other, self

    def __del__(self):
        Node.count += 1


chance = random.Random(7)
gc.set_threshold(500, 2, 2)
made, living = 0, []
for turn in range(400):
    for _ in range(chance.randrange(200)):
        living.append(Node(chance.choice(living) if living else None))
        made += 1
    chance.shuffle(living)
    del living[chance.randrange(len(living) + 1):]
    what = chance.randrange(6)
    if what == 0:
        gc.freeze()
    elif what == 1:
        gc.unfreeze()
    elif what == 2:
        gc.collect(chance.randrange(3))
    assert all(node.me is node for node in living)
living.clear()
gc.unfreeze()
gc.collect()
print(json.dumps([made, Node.count, gc.get_freeze_count()]))
'''


@pytest.mark.parametrize("program", [FREEZE, MIXED], ids=["freeze", "mixed"])
def test_freeze_does_what_cpython_does(tmp_path, pcc_runtime_archive, program):
    source, binary = tmp_path / "frozen.py", tmp_path / "frozen"
    source.write_text(program, encoding="utf-8")
    compile_python(str(source), str(binary), runtime_archive=pcc_runtime_archive)
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    host = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=60, check=True)
    assert json.loads(ran.stdout) == json.loads(host.stdout)
