"""Read-only effect census for PCC runtime IR and arm64 Mach-O input objects.

Count static call sites, not invocations. Only unique external runtime bodies
with an acyclic scalar, read-only transitive closure are candidates. The
analysis assumes valid operands and the emitted IR dialect. It does not prove
the absence of machine-level instrumentation, an earlier pending exception or
an implicit poll. It never changes compiler contracts or stack maps.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
import hashlib
import json
from pathlib import Path
import re
import struct

from pcc.backend import macho_spec
from pcc.backend.native_object import decode_packed_native_object


_NAME = r"[a-zA-Z_.$][a-zA-Z_.$0-9]*"
_SCALAR = r"(?:void|i1|i8|i16|i32|i64|float|double)"
_HEADER = re.compile(rf"define external ({_SCALAR}) @({_NAME})\(")
_DEFINITION = re.compile(rf"^define .*?@({_NAME})\(", re.MULTILINE)
_DIRECT = re.compile(rf"call ({_SCALAR}) (?:\([^()]*\) )?@({_NAME})\([^()]*\)$")
_BRANCH = re.compile(rf"br (?:i1 [^,]+, )?label %({_NAME})(?:, label %({_NAME}))?$")
_READS = frozenset("""
    icmp fcmp select phi getelementptr ptrtoint inttoptr bitcast trunc zext sext
    add sub and or xor shl lshr ashr
""".split())


def scalar_body(lines, result):
    """Return direct callees or reject the entire body, including cold edges."""
    labels = set()
    targets = set()
    calls = set()
    terminated = True
    for raw in lines:
        text = raw.strip()
        if not text or text.startswith(";"):
            continue
        if text.endswith(":"):
            label = text[:-1]
            if not terminated or label in labels or not re.fullmatch(_NAME, label):
                return None
            labels.add(label)
            terminated = False
            continue
        if terminated:
            return None
        if text.startswith("%") and " = " in text:
            text = text.split(" = ", 1)[1]
        op = text.partition(" ")[0]
        if op in _READS:
            continue
        if op == "load" and re.match(r"load (?:i1|i8|i16|i32|i64|float|double|ptr), ptr ", text):
            continue
        if op == "ret" and text.split()[1:2] == [result]:
            terminated = True
            continue
        if op == "br":
            branch = _BRANCH.fullmatch(text)
            if branch is None:
                return None
            for label in branch.groups():
                if label is not None:
                    if label in labels:
                        return None
                    targets.add(label)
            terminated = True
            continue
        if op == "call":
            direct = _DIRECT.fullmatch(text)
            if direct is not None:
                calls.add(direct.groups())
                continue
        return None
    if not labels or not terminated or not targets.issubset(labels):
        return None
    return calls


def runtime_candidates(sources, *, shadowed=()):
    """Bottom-up fixed point. Unknown targets and recursive SCCs never enter."""
    definitions = Counter()
    edges = {}
    for source in sources:
        definitions.update(_DEFINITION.findall(source))
        for body in re.finditer(r"^define [^\n]+\{\n(.*?)^\}$", source, re.MULTILINE | re.DOTALL):
            header = _HEADER.match(body[0])
            if header:
                result, name = header.groups()
                calls = scalar_body(body[1].splitlines(), result)
                if calls is not None:
                    edges[result, name] = calls
    remaining = {}
    parents = defaultdict(list)
    ready = deque()
    for key, calls in edges.items():
        if definitions[key[1]] != 1 or key[1] in shadowed:
            continue
        remaining[key] = len(calls)
        if not calls:
            ready.append(key)
        for child in calls:
            parents[child].append(key)
    proven = {}
    while ready:
        key = ready.popleft()
        proven[key[1]] = sorted(name for _, name in edges[key])
        for parent in parents[key]:
            remaining[parent] -= 1
            if remaining[parent] == 0:
                ready.append(parent)
    return sum(definitions.values()), proven


def object_calls(packed):
    """Match only external, zero-addend BL instructions, never B or BLR."""
    sites = Counter()
    direct = indirect = 0
    for i, section in enumerate(packed.sections):
        if (section.segname, section.sectname) != ("__TEXT", "__text"):
            continue
        if section.data_in_code or section.data_size % 4:
            raise ValueError("requires aligned arm64 instruction-only text")
        data = packed.section_data(i)
        for (word,) in struct.iter_unpack("<I", data):
            if word >> 26 == 0b100101:
                direct += 1
            elif word & 0xFFFFFC1F == 0xD63F0000:
                indirect += 1
        for offset, target, kind, pc, size, addend, other, local, pair in packed.decoded_relocations(i):
            if (kind != macho_spec.ARM64_RELOC_BRANCH26 or target is None
                    or not pc or size != 2 or addend or other is not None
                    or local is not None or pair is not None or offset % 4):
                continue
            symbol = packed.symbols[target]
            if (symbol.section_index == 0 and symbol.external and not symbol.weak_reference
                    and symbol.name.startswith("_")
                    and struct.unpack_from("<I", data, offset)[0] == 0x94000000):
                sites[symbol.name[1:]] += 1
    return direct, indirect, sites


def runtime_sources(runtime, read):
    """Admit only a complete set of IR inputs from the runtime archive receipt."""
    receipt = json.loads(read(runtime))
    triple = "arm64-apple-darwin"
    if (receipt["schema"] != "pcc.runtime-archive-provenance.v2"
            or receipt["target_triple"] != triple or not receipt["members"]
            or len(receipt["members"]) != receipt["member_count"]):
        raise ValueError("invalid runtime provenance or target")
    archive = receipt["archive"]
    if runtime.name != archive + ".provenance.json":
        raise ValueError("mismatched runtime archive")
    directory = runtime.with_name(archive + ".objects")
    members = {m["member"]: m for m in receipt["members"]}
    if (len(members) != receipt["member_count"]
            or {p.with_suffix(".o").name for p in directory.glob("*.ll")} != members.keys()):
        raise ValueError("missing, repeated or extra runtime IR")
    for name, member in sorted(members.items()):
        ir = read((directory / name).with_suffix(".ll"))
        if (member["target_triple"] != triple or member["uses_host_cc"] is not False
                or hashlib.sha256(ir).hexdigest() != member["ir_sha256"]):
            raise ValueError(f"runtime IR provenance mismatch for {name}")
        yield ir.decode()


def census(objects, runtime, count):
    expected = {f"module_{i}.direct.pco" for i in range(count)}
    if count < 1 or {p.name for p in objects.glob("*.direct.pco")} != expected:
        raise ValueError("missing or extra indexed objects")
    inputs = {}

    def read(path):
        data = path.read_bytes()
        if not data:
            raise ValueError(f"empty input: {path}")
        inputs[path.name] = hashlib.sha256(data).hexdigest()
        return data

    direct = indirect = 0
    shadowed = set()
    sites = Counter()
    for name in sorted(expected):
        obj = decode_packed_native_object(read(objects / name))
        for symbol in obj.symbols:
            if symbol.external and symbol.section_index and symbol.name.startswith("_"):
                shadowed.add(symbol.name[1:])
        bl, blr, external = object_calls(obj)
        sites.update(external)
        direct += bl
        indirect += blr
    functions, candidates = runtime_candidates(runtime_sources(runtime, read), shadowed=shadowed)
    selected = {k: sites[k] for k in candidates if sites[k]}
    if sum(selected.values()) > direct:
        raise ValueError("relocation count exceeds BL count")
    return {
        "format": "pcc.arm64.runtime-effect-census.v1",
        "scope": "static BL and BLR in __TEXT,__text before linking",
        "modules": count, "runtime_modules": len(inputs) - count - 1, "definitions": functions,
        "bl": direct, "blr": indirect, "external_bl": sum(sites.values()),
        "candidate_sites": sum(selected.values()), "by_target": selected,
        "candidate_dependencies": candidates, "sha256": inputs,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("objects", type=Path)
    parser.add_argument("runtime", type=Path, help="matching .a.provenance.json next to the .a.objects directory")
    parser.add_argument("--modules", type=int, required=True)
    args = parser.parse_args(argv)
    print(json.dumps(census(args.objects, args.runtime, args.modules), sort_keys=True))


if __name__ == "__main__":
    main()
