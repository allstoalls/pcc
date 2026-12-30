"""Re-admit initializer selection after an allocator starts a native thread."""
import pytest
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime

PROGRAM='''
import gc
from threading import Thread, Event

gc.disable()
ready = Event()
done = Event()
marks = []

class Marker:
    def __init__(self):
        self.loop = [self]
    def __del__(self):
        marks.append(1)

def updated(self, value):
    # A real unrelated cycle must collect while the competing mutator is
    # still live. The initializer must not run while a graph lease is held.
    temp = Marker()
    del temp
    gc.collect()
    assert len(marks) == 1
    self.answer = value + 1
    done.set()

def replace(cls):
    cls.__init__ = updated
    ready.set()
    done.wait()

class Number(int):
    def __new__(cls, value):
        result = super().__new__(cls, value)
        worker = Thread(target=replace, args=(cls,))
        result.worker = worker
        worker.start()
        while not ready.is_set():
            pass
        return result
    def __init__(self, value):
        done.set()
        raise AssertionError("obsolete initializer")

def make(value):
    return Number(value)

a = make(9)
a.worker.join()
print("NUMERIC_INIT_THREAD", int(a), a.answer, len(marks))
'''
EXPECTED='NUMERIC_INIT_THREAD 9 10 1\n'


@pytest.mark.integration
def test_allocator_started_thread_requires_initializer_ownership_handoff(
    python_program_compiler,request,explicit_owned_runtime,tmp_path,capfd,
):
    # This threaded program is larger than the bounded indexed dump
    # capture. The separate numeric-root regression retains the checked
    # executable IR; this test is the collection-capable native call.
    assert_owned_program(PROGRAM,EXPECTED,tmp_path,python_program_compiler,
                         request.node.callspec.params['python_program_compiler'],
                         explicit_owned_runtime,capfd)
