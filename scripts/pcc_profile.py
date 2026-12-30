#!/usr/bin/env python3
"""Sample a running pcc binary and attribute self time to its own functions.

Why this exists
---------------
The native PCC compiler carries its text symbols, so attribution needs no DWARF.
What repeatedly produced *confidently wrong* profiles was resolving addresses
against the wrong symbol table.  Two ways that happened here:

* an `nm` dump from a different build of the same day -- two such tables shared
  only their first 3 entries, and the profile claimed `fseek` was 10% of a
  workload that never seeks;
* sampling a `gtimeout`/`sh` wrapper instead of the compiler, then resolving its
  frames against pcc1 -- `__sigsuspend` came out as `_pcc_platform_waitpid` at
  53%, and there was no signal that anything was wrong.

So this script refuses to guess.  It reads the sampled process's own executable,
checks it against the image `sample` actually reports, derives the slide from
that image's load address rather than assuming one, and counts only frames
belonging to that image.  ``--binary`` is a *check*, not an override: a mismatch
is an error, because a mismatch is exactly the bug.

Usage
-----
    scripts/pcc_profile.py <pid> [seconds] [--binary PATH] [--top N]
"""

from __future__ import annotations

import argparse
import bisect
import collections
import mmap
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pcc.backend import macho_spec as macho  # noqa: E402

_ROW = re.compile(
    r"^(?P<lead>[\s+!:|]*)(?P<count>\d+)(?:\s+\((?P<amount>[^)]*)\))?\s+(?P<rest>\S.*)$"
)
_ADDR = re.compile(r"load address 0x(?P<load>[0-9a-f]+) \+ 0x(?P<off>[0-9a-f]+)")
_ABS_ADDRS = re.compile(r"\[(0x[0-9a-fA-F]+(?:,\s*0x[0-9a-fA-F]+)*)\]")
_ABBREVIATED = re.compile(
    r"(?P<name>\S+)\s+\(in [^()]+\)\s+\+\s*"
    r"(?P<offsets>\d{1,20}(?:,\s*\d{1,20})+),\s*\.\.\.\s+"
    r"\[(?P<pcs>0x[0-9a-fA-F]{1,16}(?:,\s*0x[0-9a-fA-F]{1,16})+),\s*\.\.\.\]"
)
_IN_IMAGE = re.compile(r"\(in ([^)]+)\)")
_IMAGE_ROW = re.compile(r"^\s*0x([0-9a-f]+)\s+-\s+0x[0-9a-f]+\s+\+?(\S+)")


def _run(argv: list[str]) -> str:
    return subprocess.run(argv, capture_output=True, text=True, check=False).stdout


def call_graph_section(text: str) -> str:
    """Just the call tree.

    `sample` also prints a FLAT top-of-stack summary whose rows are indented
    about four columns. Folding those together with the tree invents shallow
    call paths -- the heaviest "stack" in one run came out as
    ``Thread;start;pcc_gc_managed_pointer_find_slot``, which cannot happen --
    and it double-counts every sample, because the summary re-reports what the
    tree already contains.
    """
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip().startswith("Call graph:"):
            start = index + 1
            break
    if start is None:
        return text
    end = len(lines)
    for index in range(start, len(lines)):
        stripped = lines[index]
        if stripped and not stripped[0].isspace() and stripped.rstrip().endswith(":"):
            end = index
            break
    return "\n".join(lines[start:end])


def _busiest_leaf(pid: int) -> int:
    """Pick the descendant actually computing.

    A `gtimeout`/`sh` wrapper or a coordinator that only `waitpid`s reports high
    average CPU while doing no work, and its frames resolve to nonsense against
    the compiler's symbol table.  Prefer leaves, and rank by CPU.
    """
    children: dict[int, list[int]] = collections.defaultdict(list)
    cpu: dict[int, float] = {}
    comm: dict[int, str] = {}
    for line in _run(["ps", "-Ao", "pid=,ppid=,pcpu=,comm="]).splitlines():
        parts = line.split(None, 3)
        if len(parts) < 3:
            continue
        try:
            child, parent, share = int(parts[0]), int(parts[1]), float(parts[2])
        except ValueError:
            continue
        children[parent].append(child)
        cpu[child] = share
        comm[child] = parts[3] if len(parts) > 3 else ""
    tree: list[int] = []
    stack = [pid]
    while stack:
        current = stack.pop()
        tree.append(current)
        stack.extend(children.get(current, ()))
    leaves = [node for node in tree if not children.get(node)]
    # A wrapper's tree also contains short-lived helpers (`sh`, `as`, `ar`)
    # that can win on CPU and then exit before the sample starts.  Prefer a
    # descendant running the same program as some member of the tree with the
    # highest CPU, and require it to still be alive.
    def alive(candidate: int) -> bool:
        return bool(_run(["ps", "-o", "pid=", "-p", str(candidate)]).strip())

    for pool in (leaves, tree):
        for candidate in sorted(pool, key=lambda item: -cpu.get(item, 0.0)):
            if cpu.get(candidate, 0.0) <= 0.0:
                continue
            if not alive(candidate):
                continue
            if candidate != pid:
                print(f"pid {pid} is a wrapper or coordinator; sampling "
                      f"{candidate} [{comm.get(candidate, '?')}] "
                      f"({cpu.get(candidate, 0.0):.0f}% cpu)")
            return candidate
    return pid


def _executable(pid: int) -> Path:
    name = _run(["ps", "-o", "comm=", "-p", str(pid)]).strip()
    if not name:
        raise SystemExit(f"pid {pid} is not running")
    return Path(name)


def _text_vmaddr(binary: Path) -> int:
    """Read the preferred __TEXT address for position-independent code."""
    with binary.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        image = macho.parse_object(data)
        bases = [cmd.body["vmaddr"] for cmd in image.commands
                 if cmd.cmd == macho.LC_SEGMENT_64 and cmd.body["segname_str"] == "__TEXT"]
    if len(bases) != 1:
        raise SystemExit(f"cannot read unique __TEXT vmaddr from {binary}")
    return bases[0]


def _symbols(binary: Path) -> list[tuple[int, str]]:
    """Bound nearest-symbol lookup to the section that owns each PC.

    The executable linker interleaves numbered text chunks and *repeated*
    anonymous thunk islands. The last function of a chunk ends at the
    chunk boundary even when the next symbol is several islands away.
    """
    with binary.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        image = macho.parse_object(data)
        ranges = {}
        code_flags = macho.S_ATTR_PURE_INSTRUCTIONS | macho.S_ATTR_SOME_INSTRUCTIONS
        for index, section in enumerate(image.sections(), 1):
            if (section["segname_str"] != "__TEXT" or not section["size"]
                    or not section["flags"] & code_flags):
                continue
            start = section["addr"]
            ranges[index] = (start, start + section["size"], section["sectname_str"])

        # An adjacent section's start supersedes the preceding end. A
        # function at that address supersedes the anonymous section name.
        boundaries = {end: "" for _, end, _ in ranges.values()}
        boundaries.update({start: f"<__TEXT,{name}>" for start, _, name in ranges.values()})
        # Preserve the previous lexical tie-break for aliases at one PC.
        names = {}
        for symbol in image.symbols():
            kind = symbol["n_type"]
            section = ranges.get(symbol["n_sect"])
            if section is None or kind & macho.N_STAB or kind & macho.N_TYPE != macho.N_SECT:
                continue
            pc = symbol["n_value"]
            if section[0] <= pc < section[1] and symbol["name"]:
                names[pc] = max(names.get(pc, ""), symbol["name"])
    if not names:
        return []
    boundaries.update(names)
    return sorted(boundaries.items())


def _resolve(symbols: list[tuple[int, str]], static: int) -> tuple[str, int]:
    index = bisect.bisect_right(symbols, static, key=lambda entry: entry[0]) - 1
    if index >= 0:
        start, name = symbols[index]
        if name:
            return name, static - start
    return "<outside main>", 0


def _sample_rows(text, amount_bytes=None):
    """Charge each direct child once and retain zero-weight ancestors for stacks."""
    rows = []
    parents = []
    children = []
    for line in call_graph_section(text).splitlines():
        match = _ROW.match(line)
        if not match:
            continue
        depth = len(match["lead"])
        count = amount_bytes(match["amount"]) if amount_bytes else int(match["count"])
        while parents and rows[parents[-1]][0] >= depth:
            parents.pop()
        if parents:
            children[parents[-1]] += count
        parents.append(len(rows))
        rows.append((depth, count, match["rest"]))
        children.append(0)
    for (depth, weight, rest), nested in zip(rows, children):
        yield depth, max(0, weight - nested), rest


def _native_addresses(rest, image):
    """None means another image. An empty group has no trustworthy PC."""
    origin = _IN_IMAGE.search(rest)
    if not origin or origin[1] != image:
        return None
    absolute = _ABS_ADDRS.search(rest)
    if absolute:
        return tuple(int(pc, 16) for pc in absolute[1].split(","))
    relative = _ADDR.search(rest)
    if relative:
        return (int(relative["load"], 16) + int(relative["off"], 16),)
    return ()


def _abbreviated_function(row, symbols, slide):
    """Check a Darwin sample function group without guessing its omitted PCs.

    sample prints a function name, decimal offsets and absolute PCs, but
    shortens long lists with an ellipsis. Require independent agreement of
    every visible pair with one entry point in the measured image. The
    group's weight belongs to the function once, never to a particular PC.
    """
    match = _ABBREVIATED.fullmatch(row.rstrip())
    if not match or match["name"] == "???":
        return None
    offsets = match["offsets"].split(",")
    pcs = match["pcs"].split(",")
    if len(offsets) != len(pcs):
        return None
    entry = None
    visible = set()
    for pc, offset in zip(pcs, offsets):
        address = int(pc, 16) - slide
        name, delta = _resolve(symbols, address)
        if (name.startswith("<") or name not in (match["name"], "_" + match["name"])
                or delta != int(offset)):
            return None
        if entry is not None and address - delta != entry:
            return None
        entry = address - delta
        visible.add(address)
    return name if len(visible) >= 2 else None


def _native_label(addresses, symbols, slide, row):
    if not addresses:
        return _abbreviated_function(row, symbols, slide) or "<native frame without complete PCs>"
    # A grouped row has a single weight. Never apportion it to individual
    # functions when the exact program counters span multiple symbols.
    names = sorted({_resolve(symbols, address - slide)[0] for address in addresses})
    return names[0] if len(names) == 1 else "<multiple native symbols: " + " | ".join(names) + ">"


def _self_time(text: str, image_name: str, *, symbols=None, slide=0) -> tuple[collections.Counter, int, int]:
    """Self samples across all call trees, optionally resolved to function names."""
    counts = collections.Counter()
    total = foreign = 0
    for _depth, own, rest in _sample_rows(text):
        if not own:
            continue
        total += own
        pcs = _native_addresses(rest, image_name)
        if pcs is None:
            foreign += own
        elif symbols is not None:
            counts[_native_label(pcs, symbols, slide, rest)] += own
        else:
            counts[pcs[0] if len(pcs) == 1 else pcs] += own
    return counts, total, foreign


def _binary_identity(path: Path) -> tuple[int, int, int, int, int]:
    try:
        info = path.stat()
    except OSError as exc:
        raise SystemExit(f"executable not found: {path}: {exc}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise SystemExit(f"executable is not a regular file: {path}")
    return (
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def _process_load(text: str, pid: int, image: str, *, checked_launch=False) -> int:
    """A short-lived child can exit before sample writes the binary image table."""
    selected = re.findall(r"^Process:\s+(.+?)\s+\[(\d+)\]\s*$", text, re.MULTILINE)
    if selected != [(image, str(pid))]:
        raise ValueError("sampled process or executable differs")
    headers = re.findall(r"^Load Address:\s+(0x[0-9a-fA-F]+)\s*$", text, re.MULTILINE)
    table = [row for line in text.splitlines() if (row := _IMAGE_ROW.match(line))]
    images = [int(row[1], 16) for row in table if row[2] == image]
    if len(headers) != 1 or len(images) > 1:
        raise ValueError("missing or ambiguous sample load address")
    base = int(headers[0], 16)
    if not base or (images != [base] and (table or not checked_launch)):
        raise ValueError("sample image and load address disagree")
    return base


def _capture_launch(binary: Path, directory: Path, env, timeout: int, *, arguments=(), cwd=None):
    """Install the observer before continuing our own stopped child. Never use this as a timer."""
    target = directory / "startup.sample"
    with subprocess.Popen([str(binary), *arguments], cwd=cwd or directory, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, env=env, text=True) as child:
        try:
            os.kill(child.pid, signal.SIGSTOP)
            if _executable(child.pid).resolve() != binary:
                raise ValueError("unexpected application at launch")
            with subprocess.Popen(
                ["/usr/bin/sample", str(child.pid), "1", "1", "-mayDie", "-fullPaths",
                 "-file", str(target)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            ) as observer:
                try:
                    try:
                        observer.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        pass
                    os.kill(child.pid, signal.SIGCONT)
                    answer = child.communicate(timeout=timeout)
                    _, errors = observer.communicate(timeout=timeout)
                finally:
                    if observer.poll() is None:
                        observer.kill()
        finally:
            if child.poll() is None:
                child.kill()
    if child.returncode != 0 or answer[1]:
        raise ValueError(f"sampled program failed ({child.returncode}): {answer[1][-600:]}")
    if not target.is_file() or target.is_symlink():
        raise ValueError(f"missing application sample: {errors[-400:]!r}")
    return child.pid, answer, target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pid", type=int)
    parser.add_argument("seconds", nargs="?", type=int, default=10)
    parser.add_argument("--binary", default=None,
                        help="expected executable; a mismatch is an error")
    parser.add_argument("--top", type=int, default=20)
    args = parser.parse_args()

    pid = _busiest_leaf(args.pid)
    binary = _executable(pid)
    if not binary.is_absolute():
        binary = (Path.cwd() / binary).resolve()
    if args.binary:
        expected = Path(args.binary).resolve()
        if expected != binary:
            raise SystemExit(
                f"refusing to resolve symbols from a different binary:\n"
                f"  sampling  {binary}\n  --binary  {expected}\n"
                f"This mismatch is the bug this tool exists to prevent."
            )
    if not binary.is_file():
        raise SystemExit(f"executable not found: {binary}")

    identity = _binary_identity(binary)
    symbols = _symbols(binary)
    if not symbols:
        raise SystemExit(f"{binary} has no text symbols; attribution is meaningless")
    stamp = _run(["stat", "-f", "%Sm", "-t", "%Y-%m-%d %H:%M:%S", str(binary)]).strip()
    print(f"binary  {binary}")
    print(f"built   {stamp}   code boundaries {len(symbols)}")
    print(f"sampling pid {pid} for {args.seconds}s", flush=True)

    with tempfile.NamedTemporaryFile(suffix=".sample", delete=False) as handle:
        path = handle.name
    try:
        subprocess.run(["sample", str(pid), str(args.seconds), "-f", path],
                       capture_output=True, check=False)
        text = Path(path).read_text(errors="replace")
    finally:
        os.unlink(path)

    image = binary.name
    if _binary_identity(binary) != identity:
        raise SystemExit("sampled executable changed")
    try:
        load = _process_load(text, pid, image)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    slide = load - _text_vmaddr(binary)

    footprint = re.search(r"Physical footprint:\s+(\S+)", text)
    if footprint:
        print(f"footprint {footprint.group(1)}")

    merged, total, foreign = _self_time(text, image, symbols=symbols, slide=slide)
    if not total:
        raise SystemExit(f"no samples collected from pid {pid}")
    print(f"\nself time, {total} samples"
          + (f" ({100.0 * foreign / total:.1f}% outside {image})" if foreign else ""))
    print()
    for name, count in merged.most_common(args.top):
        if count > 0:
            print(f"{count:>6}  {100.0 * count / total:5.1f}%  {name[:78]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
