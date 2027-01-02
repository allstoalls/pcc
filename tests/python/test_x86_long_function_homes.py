"""The register allocator of pcc1 reads points beyond 64 bits as the one under CPython does."""

import inspect
import subprocess

import pytest

from pcc.backend import self_backend_x86_mir as mir

# The import gives the program the integers of the compiler's own modules: a
# function whose signature names no int keeps them in 64 bits.
HEAD = "from pcc.unsafe import ptr_is_null\n"
USE = '''
class Plan:
    def __init__(self, values, pinned) -> None:
        self.values = values
        self.pinned = pinned
        self.pair_values = ()


# Six values of 8 bytes in three homes of the frame.
VALUES = tuple([X86MIRValue(i, 0, 8, False, 8 * (i % 3) + 8, False, True) for i in range(6)])
LATE = 3 << 90


def homes(points, pinned=()):
    return _values_apart(Plan(VALUES, pinned), (-1,) * 6, lambda value: points[value])


print(homes([LATE] * 6), homes([1, 2, 4, 8, 16, 32]), homes([LATE] * 6, (0, 3)))
print(homes([LATE, LATE, LATE, LATE, LATE << 2, 1 << 91]), homes([1 << 200 * i for i in range(6)]))
held = [0, LATE, 0]
print(_first_free((0, 1, 2), 6, held, 1 << 91), _first_free((0, 1, 2), 6, held, 1 << 92))
'''
EXPECTED = """((3, 0), (4, 1), (5, 2)) () None
((3, 0), (5, 1)) ()
2 1
"""


@pytest.mark.integration
def test_points_of_a_long_function(tmp_path, pcc_runtime_archive, python_program_compiler):
    parts = (mir.X86MIRValue, mir._first_free, mir._take_home, mir._values_apart)
    source, binary = tmp_path / "homes.py", tmp_path / "homes"
    source.write_text(HEAD + "\n\n".join(inspect.getsource(part).replace("X86MIRFunction", "object") for part in parts) + USE)
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, EXPECTED, "")
