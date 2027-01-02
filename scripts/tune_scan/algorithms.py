"""Generate complete implementations of the two-pool scan from trusted edits.

The only input to source construction is a validated tuple of choices.
External files, module names, timings and interval values never supply code.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields, replace
import inspect
from textwrap import indent

from pcc.backend import self_backend_aarch64_darwin_regalloc as owner
from scripts.pcc_optimization_opportunities import require

ORIGINAL = owner._linear_scan_assign_pools
NAME = ORIGINAL.__name__
SOURCE = inspect.getsource(ORIGINAL)
HEADER = SOURCE[:SOURCE.index("    intervals.sort(")]
PUBLISH = SOURCE[SOURCE.index("    used = [False]"):].rstrip()


@dataclass(frozen=True)
class Scan:
    active: str = "copy"
    free: str = "sort"
    fixed: str = "walk"
    saved: str = "reread"
    order: str = "key"
    expiry: str = "always"
    victim: str = "index"


CHOICES = {
    "active": ("copy", "compact", "ordered"),
    "free": ("sort", "dirty", "mask"),
    "fixed": ("walk", "until"),
    "saved": ("reread", "track"),
    "order": ("key", "natural"),
    "expiry": ("always", "minimum"),
    "victim": ("index", "enumerate"),
}


def legal(scan):
    return (all(value in CHOICES[name] for name, value in asdict(scan).items())
            and (scan.active != "ordered" or
                 (scan.expiry == "always" and scan.victim == "index")))


def neighbors(scan):
    """One change in lifetime storage, pool management, or allocation logic."""
    for field in fields(scan):
        for value in CHOICES[field.name]:
            other = replace(scan, **{field.name: value})
            if other != scan and legal(other):
                yield other


def _release(s):
    if s.free == "mask":
        return "free |= 1 << reg"
    return """if reg >= _CALLEE_SAVED_POOL[0]:
    free_callee.append(reg)
elif reg != 0:
    free_caller.append(reg)"""


def _expire(s):
    release = _release(s)
    if s.active == "ordered":
        body = """while active and active[-1][0] <= start:
    reg = active.pop()[2]
""" + indent(release, "    ")
    else:
        body = "keep = []" if s.active == "copy" else "write = 0"
        body += """
for item in active:
    if item[0] <= start:
        reg = item[2]
""" + indent(release, "        ") + """
    else:
"""
        if s.active == "copy":
            body += "        keep.append(item)"
        else:
            body += "        active[write] = item\n        write += 1"
        if s.expiry == "minimum":
            body += """
        if item[0] < earliest:
            earliest = item[0]"""
        body += "\nactive = keep" if s.active == "copy" else "\nwhile len(active) > write:\n    active.pop()"
    if s.free == "dirty":
        body = "before = len(free_caller) + len(free_callee)\n" + body
        body += """
if before != len(free_caller) + len(free_callee):
    free_caller.sort()
    free_callee.sort()"""
    if s.expiry == "minimum":
        body = "if start >= earliest:\n    earliest = infinity\n" + indent(body, "    ")
    if s.free == "sort":
        body += "\nfree_caller.sort()\nfree_callee.sort()"
    return body


def _spill(s):
    # Keep the first insertion on equal farthest ends, even with ordered expiry.
    body = "victim = -1\nlongest = end\n"
    if s.victim == "enumerate":
        body += "for index, item in enumerate(active):"
    else:
        body += "index = 0\nwhile index < len(active):\n    item = active[index]"
    body += """
    if item[0] > longest and item[2] != 0 and (not saved or item[2] >= _CALLEE_SAVED_POOL[0]):
        victim = index
        longest = item[0]"""
    if s.active == "ordered":
        body += "\n        break"
    if s.victim == "index":
        body += "\n    index += 1"
    return body + """
if victim < 0:
    continue
displaced = active.pop(victim)
kernel.clear_value_register(displaced[1])
reg = displaced[2]"""


def _choose(s):
    body = "hint = fixed_registers.get(value_id, -1)\n"
    if s.fixed == "walk":
        body += """taken = False
for item in active:
    if item[2] == 0:
        taken = True
if hint == 0 and not saved and not taken:
    reg = 0
"""
    else:
        body += """if hint == 0 and not saved and start >= zero_until:
    zero_until = end
    kernel.set_value_register(value_id, 0)
    continue
"""
    if s.free == "mask":
        # Bit 0 is not part of either pool. Mask it out even if x0 just expired.
        body = "available = free & (callee if saved else pools)\n" + body + """elif available:
    if not saved and 0 < hint <= 8 and available & (1 << hint):
        reg = hint
    else:
        reg = (available & -available).bit_length() - 1
    free &= ~(1 << reg)
else:
"""
    else:
        body += """elif hint > 0 and not saved and hint in free_caller:
    free_caller.remove(hint)
    reg = hint
elif not saved and free_caller:
    reg = free_caller.pop(0)
elif free_callee:
    reg = free_callee.pop(0)
else:
"""
    return body + indent(_spill(s), "    ")


def source(s):
    require(isinstance(s, Scan) and legal(s), "unsupported scan edit")
    if s == Scan():
        return SOURCE
    init = ["intervals.sort()" if s.order == "natural" else
            "intervals.sort(key=lambda interval: (interval[0], interval[1], interval[2]))",
            "active: list[tuple[int, int, int]] = []"]
    if s.free == "mask":
        init.append("""callee = 0
for register in callee_pool:
    callee |= 1 << register
pools = callee
for register in _REGISTER_POOL:
    pools |= 1 << register
free = pools""")
    else:
        init.extend(("free_caller = list(_REGISTER_POOL)", "free_callee = list(callee_pool)"))
    if s.fixed == "until":
        init.append("zero_until = intervals[0][0] if intervals else 0")
    if s.expiry == "minimum":
        init.extend(("infinity = 1 << 62", "earliest = infinity"))
    if s.saved == "track":
        init.append("assigned = 0")
    loop = [_expire(s), _choose(s), "kernel.set_value_register(value_id, reg)"]
    if s.active == "ordered":
        loop.append("""index = len(active)
while index and active[index - 1][0] < end:
    index -= 1
active.insert(index, (end, value_id, reg))""")
    else:
        loop.append("active.append((end, value_id, reg))")
    if s.expiry == "minimum":
        loop.append("if end < earliest:\n    earliest = end")
    if s.saved == "track":
        # An eviction gives the displaced register to the current interval.
        # Expiration frees a register but leaves its previous mapping intact.
        loop.append("if reg >= _CALLEE_SAVED_POOL[0]:\n    assigned |= 1 << reg")
    tail = PUBLISH if s.saved == "reread" else (
        "    return [reg for reg in _CALLEE_SAVED_POOL if assigned & (1 << reg)]")
    return (HEADER + indent("\n".join(init), "    ") +
            "\n    for start, end, value_id, saved in intervals:\n" +
            indent("\n".join(loop), "        ") + "\n" + tail + "\n")


def materialize(scan):
    """Compile only a recipe constructed above, without evaluating external text."""
    namespace = {"_REGISTER_POOL": owner._REGISTER_POOL, "_CALLEE_SAVED_POOL": owner._CALLEE_SAVED_POOL}
    exec(compile(source(scan), "<checked scan>", "exec"), namespace)
    return namespace[NAME]
