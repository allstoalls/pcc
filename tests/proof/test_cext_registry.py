"""Check the extension type membership theorem against the runtime and altered walks."""
import ast
import subprocess
import sys

import pytest

from pcc.proof import extract_cext_registry as source
from pcc.proof.session import CheckError, Session


CLAIM = '''
from __future__ import annotations
from pcc.proof.cext_registry import exact, registered, still_present
from pcc.proof.cext_registry_source import chain, lookup
from pcc.proof.lists import append
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Fn, Nat


def agrees(types: list[Nat], f: Fn[Nat, Nat], key: Nat) -> Eq[
    lookup(chain(types, f, f(key)), key), registered(types, key)
]:
    return exact(types, f, key)


def remains(newer: list[Nat], older: list[Nat], f: Fn[Nat, Nat], key: Nat) -> Eq[
    lookup(chain(append(newer, [key, *older]), f, f(key)), key), True
]:
    return still_present(newer, older, f, key)
'''


def check(text):
    session = Session()
    session._check_source("<extracted>", "pcc.proof.cext_registry_source", text)
    proof = source.OUTPUT.with_name("cext_registry.py")
    session._check_source(str(proof), "pcc.proof.cext_registry", proof.read_text())
    session._check_source("<claim>", "registry_claim", CLAIM)


def test_lookup_agrees_with_membership_for_any_bucket_function():
    text = source.translate()
    assert text == source.OUTPUT.read_text()
    check(text)


def altered(tmp_path, old, new):
    path = tmp_path / source.SOURCE.name
    text = source.SOURCE.read_text()
    assert text.count(old) == 1
    path.write_text(text.replace(old, new))
    return path


@pytest.mark.parametrize("old,new", [
    ('store_ptr(slot, 8192, int_to_ptr(atomic_load_i64(head, 0, "acquire")))',
     "store_ptr(slot, 8192, null())"),
    ("if ptr_eq(load_ptr(slot, 0), o):\n            return 1",
     "if ptr_eq(load_ptr(slot, 0), o):\n            return 0"),
])
def test_proof_rejects_losing_an_older_key_or_ignoring_a_match(tmp_path, old, new):
    translated = source.translate(altered(tmp_path, old, new))
    assert translated != source.OUTPUT.read_text()
    with pytest.raises(CheckError):
        check(translated)


@pytest.mark.parametrize("old,new", [
    ('ptr_add(global_addr("pcc_capi_cext_types"), index * 8)',
     'ptr_add(global_addr("pcc_capi_cext_types"), index * 4)'),
    ("chunk = calloc_c(words, 8)", "chunk = calloc_c(words, 4)"),
    ("pcc_py_gc_minor_graph_lock()\n        existing", "pass\n        existing"),
    ('if atomic_load_i32(limit, 0, "acquire") == count:', "if True:"),
    ("return _cext_registered(o)", "return 1\n    return _cext_registered(o)"),
    ("return _cext_registered(o)", "alias = pcc_capi_cext_type_slot\n    return _cext_registered(o)"),
    ("slot = load_ptr(slot, 8192)", "slot = load_ptr(slot, 0)"),
    ('atomic_store_i32(limit, 0, count + 1, "release")',
     'atomic_store_i32(limit, 0, count + 1, "relaxed")'),
    ('atomic_store_i32(type_ptr, 392, tag, "release")',
     'atomic_store_i32(type_ptr, 392, tag, "relaxed")'),
    ('atomic_load_i64(_cext_bucket(o), 0, "acquire")',
     'atomic_load_i64(_cext_bucket(o), 0, "relaxed")'),
    ("ptr_eq(load_ptr(slot, 0), o)", "ptr_eq(load_ptr(o, 0), slot)"),
    ("head = _cext_bucket(type_ptr)", "head = _cext_bucket(slot)"),
    ('atomic_store_i64(head, 0, ptr_to_int(slot), "release")',
     'atomic_store_i64(head, 0, ptr_to_int(slot), "relaxed")'),
    ('_cext_chunk(global_addr("pcc_capi_cext_type_chunks"), offset, 2048)',
     '_cext_chunk(global_addr("pcc_capi_cext_type_chunks"), offset, 1024)'),
])
def test_unknown_storage_or_publication_is_not_modelled(tmp_path, old, new):
    with pytest.raises(ValueError, match="extension type index"):
        source.translate(altered(tmp_path, old, new))


@pytest.mark.parametrize("old,new", [
    ("def _cext_registered(o) -> int:", "def _cext_registered(o, ptr_eq=None) -> int:"),
    ("def _cext_bucket(o) -> c_ptr:", "@replace_bucket\ndef _cext_bucket(o) -> c_ptr:"),
    ("def _cext_registry_reserve(index: int)", "def _cext_registry_reserve(index: c_int32)"),
    ('extern("pcc_py_gc_minor_graph_lock", (), c_void)',
     'extern("pcc_py_gc_minor_graph_unlock", (), c_void)'),
    ('define_global_i32("pcc_capi_cext_type_count", 0)',
     'define_global_i32("pcc_capi_cext_type_count", 1)'),
    ("    ptr_eq,", "    ptr_is_null as ptr_eq,"),
    ('@c_abi_typed_export("pcc_capi_is_type_object", "i32", ("ptr",))',
     '@c_abi_typed_export("pcc_capi_is_type_object", "i64", ("ptr",))'),
    ("return _is_type_object(value)", "return 1"),
])
def test_a_changed_reader_or_writer_binding_is_not_proved(tmp_path, old, new):
    with pytest.raises(ValueError, match="extension type index"):
        source.translate(altered(tmp_path, old, new))


@pytest.mark.parametrize("extra", [
    "_cext_registered = lambda o: 0",
    "def indirect():\n    global _cext_bucket\n    _cext_bucket = None",
    "def f(arg=(ptr_eq := None)):\n    pass",
    "def _cext_registered(o):\n    return 1",
    "alias = pcc_capi_cext_type_slot",
    'define_global_null_ptr_array("pcc_capi_cext_type_buckets", 2048)',
    'store_i32(global_addr("pcc_capi_cext_type_count"), 0, 99)',
    'alias = global_addr("pcc_capi_cext_type_chunks")',
])
def test_unmodelled_access_cannot_hide_outside_the_walk(tmp_path, extra):
    path = tmp_path / source.SOURCE.name
    path.write_text(source.SOURCE.read_text() + "\n" + extra + "\n")
    with pytest.raises(ValueError, match="extension type index"):
        source.translate(path)


@pytest.mark.parametrize("old,new", [
    ("index * 8", "index * 16"),
    ("index >> 10", "index >> 11"),
    ("index & 1023", "index & 511"),
    ('"acquire"', '"relaxed"'),
])
def test_module_table_must_have_the_same_slot_geometry(tmp_path, old, new):
    text = source.SOURCE.read_text()
    begin = text.index("def pcc_capi_cext_type_module_slot(")
    end = text.index('@c_abi_typed_export("pcc_capi_cext_type_at"', begin)
    section = text[begin:end]
    assert section.count(old) == 1
    path = tmp_path / source.SOURCE.name
    path.write_text(text[:begin] + section.replace(old, new) + text[end:])
    with pytest.raises(ValueError, match="extension type index"):
        source.translate(path)


def test_slot_address_model_matches_both_runtime_readers():
    tree = ast.parse(source.SOURCE.read_text())
    for extra in ("", "module_"):
        name = f"pcc_capi_cext_type_{extra}slot"
        keys = f"pcc_capi_cext_type_{extra}chunks"
        base = "pcc_capi_cext_type_modules" if extra else "pcc_capi_cext_types"
        stride = 8192 if extra else 16384
        fn, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
        fn.decorator_list = []

        def chunk(table, offset, order):
            assert table == keys and order == "acquire"
            assert 8 <= offset < 256 * 8 and offset % 8 == 0
            return (1 + offset // 8) * stride

        ns = dict(c_ptr=int, ptr_is_null=lambda p: not p, int_to_ptr=int,
                  ptr_add=lambda p, n: p + n, global_addr=lambda g: stride if g == base else g,
                  atomic_load_i64=chunk, null=lambda: 0)
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(source.SOURCE), "exec"), ns)
        slot = ns[name]
        assert slot(-1) == slot(262144) == 0
        for index in range(262144):
            block, column = divmod(index, 1024)
            assert slot(index) == (block + 1) * stride + column * 8
        ns["atomic_load_i64"] = lambda *_: 0
        assert slot(1024) == slot(262143) == 0


@pytest.mark.parametrize("old,new", [
    ("index // 1024", "index // 512"),
    ("index % 1024", "index % 512"),
    ("slot_offset(index) + 8192", "slot_offset(index) + 8184"),
])
def test_proof_rejects_an_overflow_or_a_slot_alias(old, new):
    text = source.translate()
    assert text.count(old) == 1
    with pytest.raises(CheckError, match="linear arithmetic"):
        check(text.replace(old, new))


def test_registry_certificate_rechecks_independently(tmp_path):
    cert = tmp_path / "registry.certificate"
    for command in (
        ["-m", "pcc.proof", "export", str(cert), str(source.OUTPUT.with_name("cext_registry.py"))],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *command], cwd=source.ROOT.parent,
                                capture_output=True, text=True, timeout=600)
        assert result.returncode == 0, (result.stdout, result.stderr)
    assert cert.stat().st_size
