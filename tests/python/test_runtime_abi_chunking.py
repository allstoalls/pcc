from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python.codegen import runtime_abi
from pcc.frontends.python.codegen.runtime_abi import (
    FREESTANDING_GC_CROSS_OBJECT_SIGNATURES,
    RUNTIME_SIGNATURES,
)


SOURCE = (
    Path(__file__).resolve().parents[2]
    / "pcc" / "frontends" / "python"
    / "codegen"
    / "runtime_abi.py"
)


def _chunk_literals(prefix: str) -> list[ast.Dict]:
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    literals: list[ast.Dict] = []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or not node.name.startswith(prefix):
            continue
        returns = [stmt for stmt in node.body if isinstance(stmt, ast.Return)]
        assert len(returns) == 1
        value = returns[0].value
        assert isinstance(value, ast.Dict)
        literals.append(value)
    return literals


def _chunk_keys(prefix: str) -> tuple[list[str], list[int]]:
    keys: list[str] = []
    sizes: list[int] = []
    for value in _chunk_literals(prefix):
        sizes.append(len(value.keys))
        for key in value.keys:
            assert isinstance(key, ast.Constant) and isinstance(key.value, str)
            keys.append(key.value)
    return keys, sizes


def _assemble_chunks(prefix: str) -> dict:
    parts = []
    for name, value in vars(runtime_abi).items():
        if name.startswith(prefix):
            parts.append((int(name.rsplit("_", 1)[1]), value))
    assembled = {}
    for _index, part in sorted(parts):
        assembled.update(part())
    return assembled


def test_runtime_signature_chunks_preserve_unique_keys_and_order() -> None:
    keys, sizes = _chunk_keys("_runtime_signatures_part_")

    assert sizes
    assert all(sizes)
    assert len(keys) == len(set(keys))
    assert _assemble_chunks("_runtime_signatures_part_") == RUNTIME_SIGNATURES
    assert keys == list(RUNTIME_SIGNATURES)


def test_cross_object_signature_chunks_preserve_mapping_and_order() -> None:
    keys, sizes = _chunk_keys("_cross_object_signatures_part_")

    assert sizes
    assert all(sizes)
    assembled = _assemble_chunks("_cross_object_signatures_part_")
    assert assembled == FREESTANDING_GC_CROSS_OBJECT_SIGNATURES
    assert list(assembled) == list(FREESTANDING_GC_CROSS_OBJECT_SIGNATURES)


def test_checked_frame_signature_is_raw_only() -> None:
    symbol = "pcc_gc_note_frame_enter_checked"
    expected = (("c_ptr", "c_ptr"), "c_int64")
    keys, _sizes = _chunk_keys("_cross_object_signatures_part_")

    assert keys.count(symbol) == 1
    assert FREESTANDING_GC_CROSS_OBJECT_SIGNATURES[symbol] == expected
    assert symbol not in RUNTIME_SIGNATURES


@pytest.mark.parametrize(
    ("prefix", "signatures"),
    [
        ("_runtime_signatures_part_", RUNTIME_SIGNATURES),
        ("_cross_object_signatures_part_", FREESTANDING_GC_CROSS_OBJECT_SIGNATURES),
    ],
    ids=["runtime", "cross_object"],
)
def test_signature_chunks_preserve_flat_literal_values_and_order(
    prefix: str, signatures: dict
) -> None:
    # A single literal supplies the reference semantics independently of the
    # chunk calls and update sequence, including last-write-wins values and
    # first-insertion positions for duplicate names in the cross-object table.
    literals = _chunk_literals(prefix)
    flattened = ast.Dict(
        keys=[key for literal in literals for key in literal.keys],
        values=[value for literal in literals for value in literal.values],
    )
    expression = ast.fix_missing_locations(ast.Expression(body=flattened))
    expected = eval(compile(expression, str(SOURCE), "eval"), vars(runtime_abi))

    assert list(signatures.items()) == list(expected.items())


def test_cross_object_chunks_are_applied_once_in_declaration_order() -> None:
    # Both table collectors must preserve their literal declaration order.
    for prefix, table, signatures in (
        ("_runtime_signatures_part_", "RUNTIME_SIGNATURES", RUNTIME_SIGNATURES),
        (
            "_cross_object_signatures_part_",
            "FREESTANDING_GC_CROSS_OBJECT_SIGNATURES",
            FREESTANDING_GC_CROSS_OBJECT_SIGNATURES,
        ),
    ):
        # Specification: docs/project-intent.md, ordinary Python dictionary semantics.
        # Duplicate declarations currently agree, so mapping equality alone cannot
        # detect reversed updates. Check the real assembly order, then call the
        # imported production helpers to verify last-write-wins and insertion order.
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        declared = [
            node.name for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name.startswith(prefix)
        ]
        applied = []
        constructors = 0
        for node in tree.body:
            if (
                isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name) and node.target.id == table
            ):
                constructors += 1
                applied.append(ast.unparse(node.value))
            elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                call = node.value
                function = call.func
                if (
                    isinstance(function, ast.Attribute)
                    and isinstance(function.value, ast.Name) and function.value.id == table
                ):
                    assert function.attr == "update" and len(call.args) == 1 and not call.keywords
                    applied.append(ast.unparse(call.args[0]))

        assert constructors == 1
        assert len(declared) == len(set(declared))
        assert applied == [name + "()" for name in declared]
        pairs = [item for name in declared for item in getattr(runtime_abi, name)().items()]
        expected = dict(pairs)
        if prefix == "_cross_object_signatures_part_":
            assert len(pairs) > len(expected)  # Exercise existing duplicate declarations.
        assert list(signatures.items()) == list(expected.items())


# Discover every helper family, including newly added families.
_CHUNK_FAMILIES = tuple(sorted({
    name.rsplit("_", 1)[0] + "_"
    for name, value in vars(runtime_abi).items()
    if name.startswith("_") and "_part_" in name
    and name.rsplit("_", 1)[1].isdigit() and callable(value)
}))


@pytest.mark.parametrize("prefix", _CHUNK_FAMILIES)
def test_every_abi_chunk_family_has_nonempty_literal_helpers(prefix: str) -> None:
    assert {"_runtime_signatures_part_", "_cross_object_signatures_part_"} <= set(_CHUNK_FAMILIES)
    _keys, sizes = _chunk_keys(prefix)
    assert sizes
    assert all(sizes)


@pytest.mark.integration
def test_large_abi_signature_literals_compile_and_preserve_values(
    tmp_path, python_program_compiler, pcc_runtime_archive,
) -> None:
    # Exercise the compiler itself, not an arbitrary maximum helper size.
    # Use actual ABI key/value expressions with distinct, named objects in
    # place of the compiler IR types, avoiding compiler imports in a user
    # executable. The full production tables above independently check
    # exact IR-type values and insertion order.
    runtime = _chunk_literals("_runtime_signatures_part_")
    cross = _chunk_literals("_cross_object_signatures_part_")
    def pairs(literals):
        return [(k, v) for literal in literals
                for k, v in zip(literal.keys, literal.values)]
    managed = pairs(runtime)[:128]
    raw = pairs(cross)[:128]
    assert len(managed) == len(raw) == 128
    # Overwrite the first raw key without moving its insertion position.
    raw.append((raw[0][0], ast.parse("(('c_ptr',), 'c_void')", mode="eval").body))
    names = sorted({
        n.id for _, value in managed for n in ast.walk(value)
        if isinstance(n, ast.Name)
    })
    source = tmp_path / "abi_literals.py"
    output = tmp_path / ("abi_literals.exe" if sys.platform == "win32" else "abi_literals")
    def literal(rows):
        return "{\n" + ",\n".join(
            "    " + ast.unparse(k) + ": " + ast.unparse(v) for k, v in rows
        ) + "\n}"
    source.write_text(
        "class Type:\n    def __init__(self, name):\n        self.name = name\n"
        + "".join(f"{name} = Type({name!r})\n" for name in names)
        + "def managed_signatures():\n    return " + literal(managed) + "\n"
        + "def raw_signatures():\n    return " + literal(raw) + "\n"
        + """d = managed_signatures()
print(len(d))
for k, v in d.items():
    print(k, v[0].name, len(v[1]), v[2], [x.name for x in v[1]])
d = raw_signatures()
print(len(d))
for k, v in d.items():
    print(k, v[0], v[1])
""",
        encoding="utf-8",
    )
    expected = subprocess.run(
        [sys.executable, str(source)], capture_output=True, text=True, check=True, timeout=60,
    ).stdout
    python_program_compiler(
        str(source), str(output), backend="self",
        runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode="on",
    )
    actual = subprocess.run(
        [str(output)], capture_output=True, text=True, check=True, timeout=60,
    ).stdout
    assert actual == expected
