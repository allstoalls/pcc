"""Emit the same preemptible AArch64 ELF object under each Python execution owner."""
import os
import subprocess
import sys

import pytest

from pcc.backend import elf_aarch64_relocations as arm
from pcc.backend import elf_x86_64 as elf
from pcc.backend.owned_object_emit import assemble_pic_object
from scripts.verify_nolibpython import check_native_linkage


TARGET = "aarch64-unknown-linux-gnu"
IR = f'''target triple = "{TARGET}"
@total = global i64 3
@address = constant ptr @total
declare i64 @adjust(i64)
define i64 @compute() {{
entry:
  %value = load i64, ptr @total
  %answer = call i64 @adjust(i64 %value)
  ret i64 %answer
}}
'''


@pytest.mark.integration
def test_native_arm64_pic_producer(tmp_path, pcc_runtime_archive, compiler_program_compiler):
    source = tmp_path / "producer.py"
    source.write_text(f'''import sys
from pcc.backend.elf_x86_64 import emit_relocatable
from pcc.backend.owned_object_emit import assemble_pic_object


def produce(path):
    obj = assemble_pic_object({IR!r}, {TARGET!r})
    with open(path, "wb") as stream:
        stream.write(emit_relocatable(obj))


produce(sys.argv[1])
''', encoding="utf-8")
    binary = tmp_path / ("producer.exe" if sys.platform == "win32" else "producer")
    compiler_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    check_native_linkage(binary)
    output = tmp_path / "result.o"
    env = dict(os.environ, PATH="/nonexistent", CC="/nonexistent", CXX="/nonexistent",
               PCC_HOST_PYTHON="/nonexistent", PCC_HOST_PCC="/nonexistent")
    run = subprocess.run([str(binary), str(output)], cwd=tmp_path, env=env,
                         capture_output=True, text=True, timeout=60)
    assert (run.returncode, run.stdout, run.stderr) == (0, "", "")
    expected = elf.emit_relocatable(assemble_pic_object(IR, TARGET))
    assert output.read_bytes() == expected
    obj = elf.parse_relocatable(expected)
    assert obj.machine == elf.EM_AARCH64
    relocations = {(row.type, obj.symbols[row.symbol_index].name)
                   for section in obj.sections for row in section.relocations}
    assert relocations == {
        (arm.R_AARCH64_ABS64, "total"),
        (arm.R_AARCH64_ADR_GOT_PAGE, "total"),
        (arm.R_AARCH64_LD64_GOT_LO12_NC, "total"),
        (arm.R_AARCH64_CALL26, "adjust"),
    }
