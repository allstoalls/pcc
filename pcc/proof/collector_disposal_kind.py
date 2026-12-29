"""Direct disposal versus an actual counted hold returned after the world runs.

The source binding for the tag predicate is in extract.translate_disposal.
Classes (tag 10), native Thread (tag 27) and the registered C-extension tag range (65536 and
above) use deferred counted release. Valid graph entries carry a valid
type tag; unknown high tags are also conservatively not forcibly freed.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Int, nonneg


def deferred_kind(tag: Int) -> Bool:
    return tag==nonneg(10) or tag==nonneg(27) or not (tag<nonneg(65536))
