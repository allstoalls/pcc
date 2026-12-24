"""The observer of the tests notices what counted objects forbid."""
import subprocess

import pytest

from pcc.ir.compat import ir
from pcc.ir.managed import I32, word
from pcc.ir.objects import FIRST, CountedObjects

from .execution import HOST, UNAVAILABLE, link

pytestmark = pytest.mark.pcc_gate(unavailable=UNAVAILABLE)


def pair(objects, builder):
    made = objects.fixed(builder, 1, 0, 2)
    objects.write(builder, made, FIRST, word(1))
    objects.write(builder, made, FIRST + 1, word(1))
    return made


def balanced(objects, builder):
    objects.release(builder, pair(objects, builder))


def kept(objects, builder):
    pair(objects, builder)


def released_twice(objects, builder):
    made = pair(objects, builder)
    objects.release(builder, made)
    objects.release(builder, made)


def written_after_its_end(objects, builder):
    made = pair(objects, builder)
    objects.release(builder, made)
    objects.write(builder, made, FIRST, word(9))


def field_without_a_count(objects, builder):
    inner, outer = pair(objects, builder), pair(objects, builder)
    objects.write(builder, outer, FIRST, inner)
    objects.release(builder, inner)
    objects.release(builder, outer)


CHANGED = "observer: changed a freed object\n"


@pytest.mark.parametrize("body, status, report", [
    (balanced, 0, "observed allocations 1 growth 0 0\n"), (kept, 0, "observed allocations 1 growth 0 1\n"),
    (released_twice, 99, CHANGED), (written_after_its_end, 99, CHANGED), (field_without_a_count, 99, CHANGED)])
def test_the_observer_reports(tmp_path, body, status, report):
    module = ir.Module(name="objects")
    module.triple = HOST
    objects = CountedObjects(module, "objects_", {"allocation": b"no memory\0"})
    function = ir.Function(module, ir.FunctionType(ir.VoidType(), [I32]), "run")
    builder = ir.IRBuilder(function.append_basic_block("entry"))
    objects.open_pools(builder)
    body(objects, builder)
    objects.close_pools(builder)
    builder.ret_void()
    path = tmp_path / "program"
    path.write_bytes(link(module))
    path.chmod(0o755)
    process = subprocess.run([str(path), "0", "1", "0"], capture_output=True, timeout=20)
    assert (process.returncode, process.stderr.decode()) == (status, report)
