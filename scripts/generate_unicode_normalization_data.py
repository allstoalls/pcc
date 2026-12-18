"""Generate the owned Unicode 17 normalization data of pcc's unicodedata.

The data comes from CPython 3.15's unicodedata (Unicode 17.0.0), as
scripts/generate_unicode_identifier_data.py's does; a compiled program reads
only the packed bytes written into pcc/stdlib/unicodedata.py, never a host
Unicode API. Unicode Standard Annex #15; data license:
https://www.unicode.org/license.txt

Tables, little-endian, code points in three bytes:

* combining classes: sorted (code point, class) records;
* decomposition mappings (UnicodeData.txt field 5, one level, Hangul
  syllables excluded as they are algorithmic): sorted keys, a tag byte each
  (0 canonical, else 1 + the index of the compatibility tag), two-byte
  offsets into the mapped code points;
* primary composites: sorted six-byte (first << 21 | second) keys and the
  composite, for canonical pairs that NFC recomposes (no exclusions);
* quick check: for NFC, NFD, NFKC and NFKD, sorted ranges of the code points
  whose quick-check property is not Yes, checked against CPython returning
  its input unchanged. A string of only Yes code points in
  canonical order is already normalized, and normalize() returns it.
"""
from __future__ import annotations

import argparse
import sys
import unicodedata
from pathlib import Path

BEGIN = "# BEGIN GENERATED NORMALIZATION DATA"
END = "# END GENERATED NORMALIZATION DATA"
FORMS = ("NFC", "NFD", "NFKC", "NFKD")
HANGUL_FIRST = 0xAC00
HANGUL_COUNT = 11172


def _u24(values) -> bytes:
    result = bytearray()
    for value in values:
        result.extend(value.to_bytes(3, "little"))
    return bytes(result)


def _ranges(codes) -> list[int]:
    result: list[int] = []
    for code in codes:
        if result and result[-1] + 1 == code:
            result[-1] = code
        else:
            result.extend((code, code))
    return result


def tables() -> dict[str, bytes | tuple[str, ...]]:
    if sys.version_info[:2] != (3, 15) or unicodedata.unidata_version != "17.0.0":
        raise SystemExit("requires CPython 3.15 with Unicode 17.0.0")
    combining: list[tuple[int, int]] = []
    decompositions: dict[int, tuple[int, tuple[int, ...]]] = {}
    tags: list[str] = []
    compositions: dict[int, int] = {}
    for code in range(0x110000):
        char = chr(code)
        klass = unicodedata.combining(char)
        if klass:
            combining.append((code, klass))
        if HANGUL_FIRST <= code < HANGUL_FIRST + HANGUL_COUNT:
            continue
        raw = unicodedata.decomposition(char)
        if not raw:
            continue
        fields = raw.split()
        tag = 0
        if fields[0].startswith("<"):
            if fields[0] not in tags:
                tags.append(fields[0])
            tag = 1 + tags.index(fields[0])
            fields = fields[1:]
        parts = tuple(int(field, 16) for field in fields)
        decompositions[code] = (tag, parts)
        if tag == 0 and len(parts) == 2:
            if unicodedata.normalize("NFC", chr(parts[0]) + chr(parts[1])) == char:
                compositions[(parts[0] << 21) | parts[1]] = code
    # Number the tags in sorted order, not in the order the scan met them.
    first_seen = list(tags)
    tags.sort()
    for code, (tag, parts) in list(decompositions.items()):
        if tag:
            decompositions[code] = (1 + tags.index(first_seen[tag - 1]), parts)
    # Code points that combine with a preceding one: NFC_QC and NFKC_QC Maybe.
    backward = {key & 0x1FFFFF for key in compositions}
    backward.update(range(0x1161, 0x1176))
    backward.update(range(0x11A8, 0x11C3))
    # Since Unicode 16 a primary composite whose decomposition starts with such
    # a code point is Maybe as well (U+113C5, U+16121): it can also compose
    # differently with what precedes it.
    while True:
        extra = {composite for key, composite in compositions.items()
                 if key >> 21 in backward and composite not in backward}
        if not extra:
            break
        backward.update(extra)
    quick: dict[str, list[int]] = {}
    for form in FORMS:
        codes = []
        for code in range(0x110000):
            if 0xD800 <= code < 0xE000:
                continue
            char = chr(code)
            not_yes = unicodedata.normalize(form, char) != char or (
                form in ("NFC", "NFKC") and code in backward
            )
            # CPython returns its input exactly when every code point is Yes.
            probe = "".join((char, ""))
            if (unicodedata.normalize(form, probe) is not probe) != not_yes:
                raise SystemExit(f"quick check of U+{code:04X} for {form} disagrees")
            if not_yes:
                codes.append(code)
        quick[form] = _ranges(codes)
    keys = sorted(decompositions)
    offsets = [0]
    values: list[int] = []
    for key in keys:
        values.extend(decompositions[key][1])
        offsets.append(len(values))
    if offsets[-1] >= 1 << 16:
        raise SystemExit("decomposition values overflow two-byte offsets")
    offset_bytes = bytearray()
    for offset in offsets:
        offset_bytes.extend(offset.to_bytes(2, "little"))
    composition_keys = sorted(compositions)
    key_bytes = bytearray()
    for key in composition_keys:
        key_bytes.extend(key.to_bytes(6, "little"))
    combining_bytes = bytearray()
    for code, klass in combining:
        combining_bytes.extend(code.to_bytes(3, "little"))
        combining_bytes.append(klass)
    result: dict[str, bytes | tuple[str, ...]] = {
        "_DECOMPOSITION_TAGS": tuple(tags),
        "_COMBINING": bytes(combining_bytes),
        "_DECOMPOSITION_KEYS": _u24(keys),
        "_DECOMPOSITION_KINDS": bytes(decompositions[key][0] for key in keys),
        "_DECOMPOSITION_OFFSETS": bytes(offset_bytes),
        "_DECOMPOSITION_VALUES": _u24(values),
        "_COMPOSITION_KEYS": bytes(key_bytes),
        "_COMPOSITION_VALUES": _u24(compositions[key] for key in composition_keys),
    }
    for form in FORMS:
        result["_QUICK_CHECK_" + form] = _u24(quick[form])
    return result


def generated_block() -> str:
    lines = [
        BEGIN,
        "# Generated by scripts/generate_unicode_normalization_data.py; do not edit.",
        "# CPython 3.15 unicodedata, Unicode 17.0.0; https://www.unicode.org/license.txt",
    ]
    for name, payload in tables().items():
        if isinstance(payload, tuple):
            lines.append(name + " = " + repr(payload))
            continue
        lines.append(name + " = (")
        for offset in range(0, len(payload), 32):
            lines.append("    " + repr(payload[offset:offset + 32]))
        lines.append(")")
    lines.append(END)
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--target", type=Path, default=(
        Path(__file__).resolve().parents[1] / "pcc/stdlib/unicodedata.py"))
    args = parser.parse_args()
    original = args.target.read_text(encoding="utf-8")
    if original.count(BEGIN) != 1 or original.count(END) != 1:
        raise ValueError("expected exactly one generated normalization block")
    before, remainder = original.split(BEGIN, 1)
    _, after = remainder.split(END, 1)
    updated = before + generated_block() + after
    if args.check:
        if original != updated:
            raise SystemExit("generated Unicode normalization tables are stale")
    else:
        args.target.write_text(updated, encoding="utf-8")


if __name__ == "__main__":
    main()
