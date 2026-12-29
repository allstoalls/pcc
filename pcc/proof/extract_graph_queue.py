"""Bind graph wait queue tail exchange, deferred link publication and exit."""
import ast
import hashlib
from pathlib import Path
import sys

from pcc.proof import extract
from pcc.proof import extract_lock_handoff as lock
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(extract.RUNTIME)
EXIT = "d41854097e1f9ba1d19ca0bc40d1115f74b20d3715583125f89838230f52bcd3"
ABI_GLOBALS = {
    "pcc_graph_wait_context_head_py": {
        ("freestanding_thread_kernel_pthread.py", "_graph_wait_context"),
    },
    "pcc_tls_graph_wait_node_py": {
        ("freestanding_thread_kernel_pthread.py", "_graph_wait_node"),
        ("freestanding_thread_kernel_pthread.py", "_graph_wait_release"),
        ("freestanding_thread_kernel_pthread.py", "pcc_thread_unregister_current"),
    },
}


def translate(root=ROOT):
    root = Path(root)
    lock.translate(root)
    tree = ast.parse((root / "freestanding_thread_kernel_pthread.py").read_text())
    validate_bindings(tree, {"pcc_thread_unregister_current": ("function", "pcc_thread_unregister_current")})
    if hashlib.sha256(normalized(function(tree, "pcc_thread_unregister_current")).encode()).hexdigest() != EXIT:
        raise ValueError("unsupported waiter retirement")
    observed = {name: set() for name in ABI_GLOBALS}
    for path in root.glob("*.py"):
        for f in ast.parse(path.read_text()).body:
            if not isinstance(f, ast.FunctionDef):
                continue
            for n in ast.walk(f):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in observed:
                    observed[n.value].add((path.name, f.name))
    if observed != ABI_GLOBALS:
        raise ValueError("unexpected graph queue pointer access")
    return '''"""Actual queue tail and publication cuts.

One context per lock word: immutable prefix search, then CAS on the exact
observed head. Successful publication prepends only a new key. Waiter
exchange appends, returning the former tail or null. Each predecessor
has at most one immediate successor waiting for NEXT publication; a
singleton head can clear tail by CAS. If the tail exchanged first, that
CAS fails and the head remains live until NEXT becomes visible. A follower
with READY=OWNER inherits word=1; an ASLEEP follower returns to head CAS
only after its predecessor leaves the condition mutex. The actual TLS
retirement refuses a linked node and checks no-park/thread admission.
These projections require fresh live node identities and atomic ordering,
proved in the respective ownership and memory-order modules.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Bool
from pcc.proof.prelude import Maybe, Just, Nothing
from pcc.proof.lists import append


def last(head: Nat,rest: list[Nat]) -> Nat:
    match rest:
        case []:
            return head
        case [next,*more]:
            return last(next,more)


def predecessor(queue: list[Nat]) -> Maybe[Nat]:
    match queue:
        case []:
            return Nothing()
        case [head,*rest]:
            return Just(last(head,rest))


def exchange(queue: list[Nat],new: Nat) -> list[Nat]:
    return append(queue,[new])


def tail_cas_may_detach(head: Nat,rest: list[Nat]) -> Bool:
    return last(head,rest)==head


def next_word(rest: list[Nat],published: Bool) -> Maybe[Nat]:
    match rest:
        case []:
            return Nothing()
        case [next,*_]:
            return Just(next) if published else Nothing()


def dequeued(head: Nat,rest: list[Nat]) -> list[Nat]:
    return rest
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
