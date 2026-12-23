"""Random functions compute the same results in every emission route.

On x86-64 the typed route, which emits the runtime archive, is compared with
the frame-slot route, which emits application code. On arm64 macOS the backend
is compared with the system clang.
"""

import subprocess
import sys

import pytest

from tests.python.random_ir_programs import executable, program
from tests.owned_c_execution import run_assembler

TARGETS = ("x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc")


@pytest.mark.parametrize("target", TARGETS)
def test_typed_route_accepts_nearly_every_function(monkeypatch, target):
    from pcc.backend import self_backend_x86_mir_emit as emit
    from pcc.backend.owned_object_emit import emit_owned_object

    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "1")
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR_COMPACT", "1")
    accepted = []
    original = emit.emit_x86_mir_compacted

    def observed(*args, **kwargs):
        result = original(*args, **kwargs)
        accepted.append(result is not None)
        return result

    monkeypatch.setattr(emit, "emit_x86_mir_compacted", observed)
    for seed in range(4):
        assert emit_owned_object(program(seed, target), target)
    # Only byte products and 8- and 16-bit quotients use the other route.
    assert len(accepted) == 4 * 13
    assert sum(accepted) >= len(accepted) - 4


@pytest.mark.pcc_gate(platforms=("linux", "win32"), machines=("x86_64", "amd64"))
@pytest.mark.parametrize("first", range(0, 60, 10))
def test_both_x86_routes_agree(tmp_path, first):
    target = TARGETS[sys.platform == "win32"]
    for seed in range(first, first + 10):
        outputs = []
        for typed in (False, True):
            path = tmp_path / f"{seed}-{int(typed)}.exe"
            path.write_bytes(executable(seed, target, typed))
            path.chmod(0o755)
            ran = subprocess.run([str(path)], capture_output=True, timeout=60)
            assert ran.returncode == 0, (seed, typed)
            # The second word sums the registers a callee must preserve.
            assert int.from_bytes(ran.stdout[8:], "little") == 65, (seed, typed)
            outputs.append(ran.stdout[:8])
        assert outputs[0] == outputs[1], seed


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",), tools=("clang",))
def test_arm64_backend_agrees_with_clang(tmp_path):
    from pcc.backend.owned_object_emit import emit_owned_object

    target = "arm64-apple-darwin"
    main = tmp_path / "main.c"
    main.write_text(
        "#include <stdio.h>\nlong checksum(void);\n"
        'int main(void) { printf("%lx\\n", checksum()); return 0; }\n')
    entry = tmp_path / "main.o"
    run_assembler(["clang", "-c", str(main), "-o", str(entry)], check=True, timeout=120)
    for seed in range(8):
        source = tmp_path / f"{seed}.ll"
        source.write_text(program(seed, target))
        owned = tmp_path / f"{seed}.o"
        owned.write_bytes(emit_owned_object(source.read_text(), target))
        outputs = []
        for kind, unit in (("none", owned), ("ir", source)):
            binary = tmp_path / f"{seed}-{kind}"
            subprocess.run(["clang", "-w", "-O0", "-x", kind, str(unit), "-x", "none", str(entry), "-o", str(binary)],
                           check=True, capture_output=True, timeout=120)
            outputs.append(subprocess.run([str(binary)], capture_output=True, check=True, timeout=60).stdout)
        assert outputs[0] == outputs[1], seed
