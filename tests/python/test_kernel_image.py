"""Bootable AArch64 kernels compiled from Python, without an assembly source."""
import functools
from pathlib import Path
import re
import shutil
import struct
import subprocess

import pytest

from pcc.backend.elf_x86_64 import ElfError, _unpack_elf_header, parse_static_executable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.cli_bootstrap import bootstrap_cli_main
from pcc.driver.cli_kernel_image import KernelImageError, build_kernel_image
from pcc.frontends.python.pipeline import PyPipelineError, compile_python

# A kernel image is linked from freestanding units held in this process.
pytestmark = pytest.mark.usefixtures("host_compiler")

KERNEL = Path(__file__).parent / "fixtures" / "kernel_image" / "kernel.py"
AARCH64 = "aarch64-unknown-linux-gnu"
X86_64 = "x86_64-unknown-linux-gnu"
QEMU = shutil.which("qemu-system-aarch64")
_needs_qemu = pytest.mark.pcc_gate(unavailable=None if QEMU else "needs qemu-system-aarch64")

_HEADER = """
from pcc import i64
from pcc.extern import c_abi_export, c_ptr
from pcc.unsafe import (
    aarch64_barrier, aarch64_hypervisor_call, aarch64_secure_monitor_call, aarch64_sysreg_read,
    aarch64_sysreg_write, volatile_load_i8, volatile_load_i16, volatile_load_i32,
    volatile_load_i64, volatile_store_i8, volatile_store_i16, volatile_store_i32,
    volatile_store_i64,
)

__pcc_freestanding__ = True
"""
_TRAP = """
@c_abi_export("kernel_trap")
def kernel_trap(frame: c_ptr, vector: i64) -> c_ptr:
    return frame
"""
_MAIN = """
@c_abi_export("kernel_main")
def kernel_main(boot_argument: c_ptr, image_end: i64) -> None:
    {body}
"""


def _write(tmp_path, *parts):
    path = tmp_path / "kernel.py"
    path.write_text(_HEADER + "".join(parts))
    return str(path)


def _assembly(tmp_path, source, target):
    from pcc.backend.self_backend_dispatch import emit_self_asm

    output = tmp_path / "module.ll"
    compile_python(_write(tmp_path, source), str(output), emit_llvm_only=True,
                   python_library=True, backend="self", target_triple=target)
    return emit_self_asm(output.read_text(), target)


@functools.cache
def _acceptance_image(load_address=0x40200000):
    return build_kernel_image(str(KERNEL), load_address=load_address)


def _segments(image):
    header = _unpack_elf_header(image)
    offset, count = header[5], header[10]
    return [struct.unpack_from("<IIQQQQQQ", image, offset + index * 56) for index in range(count)]


def _boot(tmp_path, image, *options):
    path = tmp_path / "kernel.elf"
    path.write_bytes(image)
    # PSCI SYSTEM_OFF ends the run, so a timeout is a kernel failure.
    return subprocess.run(
        [QEMU, "-M", "virt", "-cpu", "cortex-a72", "-m", "256M", "-display", "none",
         "-serial", "stdio", "-monitor", "none", *options, "-kernel", str(path)],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90,
    )


def _worker_status(seed):
    checksum, halves = seed, float(seed)
    for count in range(4000000):
        checksum = (checksum * 31 + count) & 0xFFFFFFFF
        halves += 0.5
    return checksum * 10000000 + int(halves)


@_needs_qemu
def test_python_kernel_boots_and_isolates_preempted_tasks(tmp_path):
    result = _boot(tmp_path, _acceptance_image())
    assert result.returncode == 0, result.stderr
    lines = result.stdout.replace("\r", "").splitlines()
    end = max(segment[3] + segment[6] for segment in _segments(_acceptance_image()))
    assert lines[:6] == [
        "EL1 image_end=" + str(end),
        "paging=1 remap=1122",
        "a system call from EL1",
        "timer interrupt taken at EL1",
        "intruder reads kernel memory",
        lines[5],
    ]
    assert re.fullmatch(r"task 2 stopped: no access to \d+", lines[5])
    # Both workers finish with CPython's results although each was suspended
    # many times with live integer and floating-point registers.
    assert sorted(lines[6:8]) == [
        "task 0 exit=" + str(_worker_status(1)), "task 1 exit=" + str(_worker_status(2)),
    ]
    done = re.fullmatch(r"done kernel_calls=1 ticks=(\d+) switches=(\d+)", lines[8])
    assert done and int(done.group(1)) >= 10 and int(done.group(2)) >= 10
    assert len(lines) == 9


@_needs_qemu
def test_kernel_runs_at_the_requested_load_address(tmp_path):
    source = _write(tmp_path, "\nfrom pcc.unsafe import int_to_ptr\n", _TRAP, _MAIN.format(body="""
    volatile_store_i32(int_to_ptr(0x09000000), 0, 79)
    volatile_store_i32(int_to_ptr(0x09000000), 0, 75)
    aarch64_hypervisor_call(0x84000008, 0, 0, 0)""".strip()))
    for address in (0x40400000, 0x48000000):
        image = build_kernel_image(source, load_address=address)
        assert _boot(tmp_path, image).stdout == "OK"


@_needs_qemu
def test_documented_kernel_boots(tmp_path):
    page = Path(__file__).parents[2] / "docs" / "kernel-images.md"
    source = tmp_path / "documented.py"
    source.write_text(re.search(r"```python\n(.*?)```", page.read_text(), re.DOTALL).group(1))
    assert _boot(tmp_path, build_kernel_image(str(source))).stdout.splitlines() == ["hello from Python"]


@pytest.mark.parametrize("address", [0x40200000, 0x48001000])
def test_image_layout(address):
    image = _acceptance_image(address)
    parse_static_executable(image)
    segments = [segment for segment in _segments(image) if segment[0] == 1]
    assert segments[0][3] == address
    # Physical and virtual addresses agree: the kernel starts without paging.
    assert all(segment[3] == segment[4] for segment in segments)
    # No segment is both writable and executable.
    assert all(segment[1] & 3 != 3 for segment in segments)
    assert address < _unpack_elf_header(image)[4] < address + segments[0][5]


def test_generated_vectors_are_aligned_and_complete():
    from pcc.backend.aarch64_kernel_image import _aligned_vectors, _vector_assembly
    from pcc.backend.arm64_elf_driver import assemble_file

    text = next(s for s in _aligned_vectors(assemble_file(_vector_assembly())).sections if s.name == ".text")
    assert text.align == len(text.data) == 2048
    words = struct.unpack("<512I", text.data)
    assert [words[slot * 32 + 2] for slot in range(16)] == [0xD2800001 | slot << 5 for slot in range(16)]


@pytest.mark.parametrize("target", [AARCH64, X86_64])
def test_volatile_accesses_keep_count_width_and_order(tmp_path, target):
    assembly = _assembly(tmp_path, """
@c_abi_export("probe")
def probe(device: c_ptr) -> i64:
    volatile_store_i32(device, 0, 1)
    volatile_store_i32(device, 0, 1)
    volatile_load_i32(device, 4)
    first: i64 = volatile_load_i32(device, 4)
    second: i64 = volatile_load_i32(device, 4)
    volatile_store_i8(device, 8, 2)
    volatile_store_i16(device, 10, 3)
    volatile_store_i64(device, 16, 4)
    volatile_store_i64(device, 24, 5)
    return first + second + volatile_load_i8(device, 8) + volatile_load_i16(device, 10) + volatile_load_i64(device, 16)
""", target)
    body = assembly[assembly.index("probe:"):]
    if target == AARCH64:
        pattern = r"^\s+(strb|strh|str|ldrsb|ldrsh|ldrsw|ldrb|ldrh|ldr|stp|ldp)\s+([wx])\w+, \[x"
        found = [(name.replace("s", "", 1) if name.startswith("ldrs") else name)[:3]
                 + {"b": "8", "h": "16"}.get(name[-1], "32" if name == "ldrsw" or width == "w" else "64")
                 for name, width in re.findall(pattern, body, re.MULTILINE)]
        assert found == ["str32"] * 2 + ["ldr32"] * 3 + ["str8", "str16", "str64", "str64", "ldr8", "ldr16", "ldr64"]
    else:
        widths = re.findall(r"(BYTE|DWORD|QWORD|WORD) PTR \[(?!r[bs]p)", body)
        assert widths == ["DWORD"] * 5 + ["BYTE", "WORD", "QWORD", "QWORD", "BYTE", "WORD", "QWORD"]


def test_only_referenced_routines_are_linked(tmp_path):
    source = _write(tmp_path, _TRAP, _MAIN.format(body='aarch64_sysreg_write("tpidr_el1", 1)'))
    image = build_kernel_image(source)
    assert struct.pack("<I", 0xD518D080) in image  # msr tpidr_el1, x0
    assert struct.pack("<I", 0xD4000003) not in image  # smc #0


@pytest.mark.parametrize("body,message", [
    ('aarch64_sysreg_read("hcr_el2")', "does not support 'hcr_el2'"),
    ('aarch64_sysreg_write("currentel", 1)', "does not support 'currentel'"),
    ('aarch64_barrier("dsb_nsh")', "does not support 'dsb_nsh'"),
    ("aarch64_sysreg_read(image_end)", "needs a string literal"),
    ("aarch64_barrier()", "expects 1 positional"),
])
def test_unlisted_operation_is_a_compile_error(tmp_path, body, message):
    with pytest.raises(NotImplementedError, match=re.escape(message)):
        build_kernel_image(_write(tmp_path, _TRAP, _MAIN.format(body=body)))


def test_privileged_intrinsics_need_an_aarch64_target(tmp_path):
    source = '\n@c_abi_export("probe")\ndef probe() -> None:\n    aarch64_barrier("isb")\n'
    with pytest.raises(NotImplementedError, match="requires an AArch64 kernel image"):
        _assembly(tmp_path, source, X86_64)


def test_hosted_program_cannot_link_a_privileged_operation(tmp_path):
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable

    output = tmp_path / "module.ll"
    source = '\n@c_abi_export("entry")\ndef entry() -> None:\n    aarch64_barrier("isb")\n'
    compile_python(_write(tmp_path, source), str(output), emit_llvm_only=True,
                   python_library=True, backend="self", target_triple=AARCH64)
    obj = parse_relocatable(emit_owned_object(output.read_text(), AARCH64))
    with pytest.raises(ElfError, match="pcc_aarch64_barrier_isb"):
        link_static_executable([obj], entry="entry")


@pytest.mark.parametrize("parts,message", [
    ((_TRAP,), 'must define @c_abi_export("kernel_main")'),
    ((_MAIN.format(body="pass"),), 'must define @c_abi_export("kernel_trap")'),
    ((_MAIN.format(body="pass"), _TRAP.replace("-> c_ptr", "-> i64").replace("return frame", "return vector")),
     "kernel_trap must have the signature"),
    ((_MAIN.format(body="pass").replace(", image_end: i64", ""), _TRAP), "kernel_main must have the signature"),
])
def test_entry_functions_are_checked(tmp_path, parts, message):
    with pytest.raises(KernelImageError, match=re.escape(message)):
        build_kernel_image(_write(tmp_path, *parts))


def test_generated_symbols_and_bad_layout_are_rejected(tmp_path):
    source = _write(tmp_path, _TRAP, _MAIN.format(body="pass"))
    for options, message in (
        ({"load_address": 0x40200001}, "base"), ({"stack_size": 100}, "boot stack"),
    ):
        with pytest.raises(ElfError, match=message):
            build_kernel_image(source, **options)
    for symbol in ("_start", "pcc_aarch64_vectors"):
        clash = _write(tmp_path, _TRAP, _MAIN.format(body="pass"),
                       '\n@c_abi_export("' + symbol + '")\ndef clash(stack: c_ptr) -> None:\n    pass\n')
        with pytest.raises(KernelImageError, match="redefines the generated symbol " + symbol):
            build_kernel_image(clash)


def test_hosted_source_is_rejected(tmp_path):
    path = tmp_path / "hosted.py"
    path.write_text("print('hello')\n")
    with pytest.raises(PyPipelineError, match="hosted.py: module must declare __pcc_freestanding__"):
        build_kernel_image(str(path))


def test_command_line(tmp_path, capsys):
    source = _write(tmp_path, _TRAP, _MAIN.format(body="pass"))
    output = tmp_path / "kernel.elf"
    request = ["kernel-image", source, "-o", str(output)]
    # Both command entries, the native one included, reach the same tool.
    assert bootstrap_cli_main(request + ["--load-address", "0x48000000"]) == 0
    assert [s[3] for s in _segments(output.read_bytes()) if s[0] == 1][0] == 0x48000000
    before = output.read_bytes()
    for arguments, status, message in (
        (request + ["--load-address=here"], 2, "needs a decimal or 0x-prefixed number"),
        (request + ["--load-address", "0x48000001"], 1, "base"),
        (request + ["--bogus"], 2, "unknown option"),
        (request + ["other.py"], 2, "name only the entry module"),
        (["kernel-image", source], 2, "missing -o"),
        (["kernel-image", source, "-o", source], 1, "would replace the kernel source"),
        (["kernel-image", str(tmp_path / "none.py"), "-o", str(output)], 1, "not found"),
        (["kernel-image", source, "-o", str(tmp_path / "none" / "out")], 1, "cannot write"),
    ):
        assert bootstrap_cli_main(arguments) == status
        assert message in capsys.readouterr().err
    assert output.read_bytes() == before
    assert sorted(path.name for path in tmp_path.iterdir()) == ["kernel.elf", "kernel.py"]


def test_both_command_entries_describe_the_tool(capsys):
    from pcc.driver.cli_core import cli_main

    for entry in (bootstrap_cli_main, cli_main):
        assert entry(["--help"]) == 0
        assert "kernel-image FILE.py -o PATH" in capsys.readouterr().out
        assert entry(["kernel-image", "--help"]) == 0
        assert "--load-address ADDRESS" in capsys.readouterr().out


@pytest.mark.parametrize("body,message", [
    ("value: i64 = image_end + (1 << 70)", "kernel.py:"),
    ("value: i64 = )", "expected"),
    ("print(image_end)", "managed-runtime reference"),
    ("names = ['a', 'b']", "freestanding"),
    ("missing_function(image_end)", "missing_function"),
])
def test_source_errors_are_reported_without_a_traceback(tmp_path, capsys, body, message):
    source = _write(tmp_path, _TRAP, _MAIN.format(body=body))
    assert bootstrap_cli_main(["kernel-image", source, "-o", str(tmp_path / "out")]) == 1
    error = capsys.readouterr().err
    assert error.startswith("Error: ") and message in error
    assert not (tmp_path / "out").exists()
