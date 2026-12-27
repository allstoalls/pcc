"""Native mutable-container hashability and error propagation.

Mutable builtin containers are never valid hash keys.  The runtime hash API
uses the CPython convention: ``-1`` plus a pending ``TypeError`` signals a
hash failure, while a legitimate hash value of ``-1`` is normalized to
``-2``.  Dict/set callers must inspect the pending exception before lookup or
mutation so APIs such as ``dict.get`` do not turn an unhashable key into a
default value or ``KeyError``.
"""

from __future__ import annotations

import re
import subprocess
import sys
import textwrap
from pathlib import Path


REPO = Path(__file__).resolve().parents[2]


def test_hash_runtime_mirrors_reject_mutable_builtins_and_guard_callers():
    compare_py = (
        REPO / "pcc" / "runtime" / "py" / "py_obj_ops_compare.py"
    ).read_text(encoding="utf-8")
    dict_py = (REPO / "pcc" / "runtime" / "py" / "py_dict.py").read_text(
        encoding="utf-8"
    )
    set_py = (REPO / "pcc" / "runtime" / "py" / "py_set.py").read_text(
        encoding="utf-8"
    )

    for source in (compare_py,):
        for type_name in ("list", "dict", "set", "bytearray"):
            assert f"unhashable type: '{type_name}'" in source
        assert "PY_TYPE_LIST" in source
        assert "PY_TYPE_DICT" in source
        assert "PY_TYPE_SET" in source
        assert "PY_TYPE_BYTEARRAY" in source
        assert "py_err_occurred()" in source

    # Every hash computed for a probe or mutation is followed by the pending
    # exception check before the table is touched. The GC0 fast paths of dict
    # and set hash only tagged ints and exact str, which cannot fail.
    fast0 = "def _dict_fast0_hash(" + dict_py.split("def _dict_fast0_hash(", 1)[1].split("\n\n\n", 1)[0]
    assert "py_str_hash(key)" in fast0 and "kind == 1" in fast0
    scalar = "def _set_scalar_hash(" + set_py.split("def _set_scalar_hash(", 1)[1].split("\n\n\n", 1)[0]
    assert "py_str_hash(key)" in scalar and "kind == 1" in scalar
    # Each caller hashes a key whose kind _set_scalar_key_kind admitted.
    callers = [body for body in re.split(r"\n\n\n", set_py.replace(scalar, "")) if "_set_scalar_hash(" in body]
    assert len(callers) == 3
    for body, admitted in zip(callers, (
        "if kind == 0 or not _ptr_is_set(s):\n        return",
        "if kind == 0:\n            return",
        "if kind != 0:\n",
    )):
        before, after = body.split("_set_scalar_hash(")
        assert "kind: int = _set_scalar_key_kind(" in before or "kind = _set_scalar_key_kind(" in before
        assert admitted in before.rsplit("_set_scalar_key_kind(", 1)[1] and after.split(")")[0].endswith(", kind")
    # The other hashes run no code of the program and raise nothing.
    plain = "def py_obj_plain_hash(" + compare_py.split("def py_obj_plain_hash(", 1)[1].split("\n\n\n", 1)[0]
    assert not any("PY_TYPE_" + name in plain for name in ("LIST", "DICT", "SET", "BYTEARRAY"))
    for source, expected in ((dict_py.replace(fast0, ""), 3), (set_py.replace(scalar, ""), 4)):
        sites = [match.start() for match in re.finditer(r"py_obj_hash\(", source)]
        assert len(sites) == expected
        for site in sites:
            following = "\n".join(source[site:].splitlines()[:6])
            assert "py_err_occurred()" in following, following

    # d.get(key, default) gives no default after an error, and an operation
    # that ran code of the program makes no KeyError of one.
    assert dict_py.count(
        "if ptr_is_null(v) == 0:\n        return v\n"
        "    if py_err_occurred() != 0:\n        return null()"
    ) == 1
    operation = dict_py.split("def _dict_rooted_op(", 1)[1].split("\n\n\n", 1)[0]
    assert "if needed != 0 and py_err_occurred() == 0:\n        _dict_key_needed(" in operation.split("py_obj_hash(key)", 1)[1]


def test_mutable_builtin_hash_failures_match_cpython_without_mutation(
    tmp_path,
    monkeypatch,
    pcc_runtime_archive,
):
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    from pcc.frontends.python.pipeline import compile_python

    source = textwrap.dedent(
        """
        def main() -> None:
            try:
                hash([])
                print("hash-list-missed")
            except TypeError:
                print("hash-list")
            try:
                hash({})
                print("hash-dict-missed")
            except TypeError:
                print("hash-dict")
            try:
                hash(set())
                print("hash-set-missed")
            except TypeError:
                print("hash-set")
            try:
                hash(bytearray(b"x"))
                print("hash-bytearray-missed")
            except TypeError:
                print("hash-bytearray")
            try:
                hash(([],))
                print("hash-nested-tuple-missed")
            except TypeError:
                print("hash-nested-tuple")

            values = {"ok": 1}
            try:
                values[[]] = 2
                print("dict-set-missed")
            except TypeError:
                print("dict-set")
            try:
                values.get([], 9)
                print("dict-get-missed")
            except TypeError:
                print("dict-get")
            try:
                values[[]]
                print("dict-getitem-missed")
            except TypeError:
                print("dict-getitem")
            try:
                del values[[]]
                print("dict-delitem-missed")
            except TypeError:
                print("dict-delitem")
            try:
                values.pop([])
                print("dict-pop-missed")
            except TypeError:
                print("dict-pop")
            try:
                values.pop([], 9)
                print("dict-pop-default-missed")
            except TypeError:
                print("dict-pop-default")
            try:
                values.setdefault([], 9)
                print("dict-setdefault-missed")
            except TypeError:
                print("dict-setdefault")
            try:
                [] in values
                print("dict-contains-missed")
            except TypeError:
                print("dict-contains")
            print(len(values), values["ok"])

            members = {1}
            try:
                members.add([])
                print("set-add-missed")
            except TypeError:
                print("set-add")
            try:
                [] in members
                print("set-contains-missed")
            except TypeError:
                print("set-contains")
            try:
                members.remove([])
                print("set-remove-missed")
            except TypeError:
                print("set-remove")
            try:
                members.discard([])
                print("set-discard-missed")
            except TypeError:
                print("set-discard")
            try:
                set([[]])
                print("set-constructor-missed")
            except TypeError:
                print("set-constructor")
            try:
                members.update([[]])
                print("set-update-missed")
            except TypeError:
                print("set-update")
            print(len(members), 1 in members)

            try:
                {item for item in [[]]}
                print("set-comprehension-missed")
            except TypeError:
                print("set-comprehension")
            try:
                {item: 1 for item in [[]]}
                print("dict-comprehension-missed")
            except TypeError:
                print("dict-comprehension")

            try:
                dict.fromkeys([[1]])
                print("fromkeys-missed")
            except TypeError:
                print("fromkeys")

        main()
        """
    ).lstrip()
    expected = subprocess.run(
        [sys.executable, "-c", source],
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    ).stdout

    src = tmp_path / "hashability.py"
    exe = tmp_path / "hashability.out"
    src.write_text(source, encoding="utf-8")
    compile_python(
        str(src),
        str(exe),
        backend="self",
        ir_scaffold_mode="on",
    )
    result = subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=20
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == expected
