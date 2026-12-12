"""Exercise the staged immutable RELA cursor and its generator fallback."""
import pytest

from pcc.backend import elf_x86_64 as elf
from pcc.backend.owned_elf_inputs import ElfInputStore
from tests.python.test_elf_x86_packed_classification import TARGET, _outcome, _packed_objects


@pytest.mark.parametrize("kind,addend", [
    (elf.R_X86_64_NONE, -(1 << 63)),
    (elf.R_X86_64_64, 3),
    (elf.R_X86_64_64, -(1 << 63)),
    (elf.R_X86_64_64, (1 << 63) - 1),
    (elf.R_X86_64_PC32, -7),
    (elf.R_X86_64_32S, (1 << 63) - 1),
])
def test_staged_rela_cursor_matches_same_inputs_with_original_generator(tmp_path, monkeypatch, kind, addend):
    paths = []
    for index, obj in enumerate(_packed_objects(((0, 3, kind, addend),))):
        path = tmp_path / f"{index}.o"
        path.write_bytes(elf.emit_relocatable(obj))
        paths.append(str(path))

    def link_staged():
        store = ElfInputStore(TARGET)
        objects = [store.stage(path) for path in paths]
        result = _outcome(elf._link_static_executable_image, objects, _input_store=store)
        store.verify()
        return result

    observed = []
    guard = elf._staged_direct_packed_relocations_owned

    def observe(*args):
        allowed = guard(*args)
        if allowed and len(args[-1]):
            observed.append(len(args[-1]))
        return allowed

    monkeypatch.setattr(elf, "_staged_direct_packed_relocations_owned", observe)
    actual = link_staged()
    assert observed
    monkeypatch.setattr(elf, "_staged_direct_packed_relocations_owned", lambda *args: False)
    assert link_staged() == actual
