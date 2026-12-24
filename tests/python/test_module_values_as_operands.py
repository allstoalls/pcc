"""Values and results of natively lowered modules can be call operands."""

import os

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime
from tests.python.test_slot_call_operand_roots import _emit


@pytest.mark.parametrize("operand", [
    "math.pi", "math.inf", "[1.0, math.nan]", "getattr(math, value)", "getattr(math, value, None)",
    "gc.garbage", "gc.callbacks", "gc.isenabled()", "gc.is_tracked(value)", "gc.is_finalized(value)",
    "os.remove(value)", "os.rmdir(value)", "os.rename(value, value)", "os.chmod(value, 384)",
    "os.makedirs(value)", "os.putenv(value, value)", "os.unsetenv(value)",
    "shutil.rmtree(value)", "subprocess.check_call(value)", "super",
])
def test_operand_has_an_owner(operand):
    _emit("import gc, math, os, shutil, subprocess\n"
          "def probe(obj, value):\n    return obj.use(" + operand + ")\n")


PROGRAM = '''
import gc
import math
import os
import shutil
import string
import sys
import tempfile

class Recorder:
    def __init__(self):
        self.seen = []

    def use(self, *values):
        self.seen.extend(values)
        return values[0]

recorder = Recorder()
print(recorder.use(math.pi), recorder.use(math.inf, math.e, math.tau), recorder.use(math.nan) == math.nan)
print(recorder.seen[0] is not None, recorder.seen[1:4])

print(recorder.use(gc.garbage), recorder.use(gc.callbacks) is gc.callbacks)
print(recorder.use(gc.isenabled()), recorder.use(gc.is_tracked([])), recorder.use(gc.is_tracked(1)))

base = tempfile.mkdtemp()
nested = os.path.join(base, "a", "b")
print(recorder.use(os.makedirs(nested)), recorder.use(os.path.isdir(nested)))
print(recorder.use(os.rename(nested, nested + "2")), recorder.use(os.rmdir(nested + "2")))
print(recorder.use(shutil.rmtree(base)), os.path.exists(base))
for remove in (lambda: recorder.use(os.remove(base)), lambda: recorder.use(os.rmdir(base))):
    try:
        remove()
    except FileNotFoundError as error:
        print("missing", error.filename == base)

def each(name):
    return [recorder.use(getattr(module, name, "none")) for module in (math, string, os)] + [
        recorder.use(getattr(math, name, "none")), recorder.use(getattr(string, name, "none"))]

for name in ("pi", "digits", "sep", "absent"):
    print(name, each(name))
print(recorder.use(getattr(sys, "max" + "size")) == sys.maxsize)
for take in (lambda name: recorder.use(getattr(math, name)), lambda name: recorder.use(getattr(sys, name))):
    try:
        take("absent")
    except AttributeError as error:
        print(error)
print(recorder.use(super) is super, recorder.use(super).__name__)

for _ in range(2000):
    recorder.seen.clear()
    recorder.use(math.pi, gc.callbacks, getattr(math, "p" + "i"), super)
print(len(recorder.seen), recorder.seen[0] == recorder.seen[2])
'''

EXPECTED = '''3.141592653589793 inf False
True [inf, 2.718281828459045, 6.283185307179586]
[] True
True True False
None True
None None
None False
missing True
missing True
pi [3.141592653589793, 'none', 'none', 3.141592653589793, 'none']
digits ['none', '0123456789', 'none', 'none', '0123456789']
sep ['none', 'none', SEP, 'none', 'none']
absent ['none', 'none', 'none', 'none', 'none']
True
module 'math' has no attribute 'absent'
module 'sys' has no attribute 'absent'
True super
4 True
'''.replace("SEP", repr(os.sep))


@pytest.mark.integration
def test_operands_match_cpython(tmp_path, python_program_compiler, explicit_owned_runtime, capfd, request):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path, python_program_compiler, mode, explicit_owned_runtime, capfd)
