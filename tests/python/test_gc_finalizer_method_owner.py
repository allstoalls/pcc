"""Class mutation must not retire a running finalizer's owned callable."""
import pytest
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime
PROGRAM='''
import gc
from threading import Thread, Event

gc.disable()
entered = Event()
changed = Event()
events = []

class Victim:
    def __del__(self):
        entered.set()
        while not changed.is_set():
            pass
        gc.collect()
        events.append("original completed")

def replacement(self):
    events.append("replacement completed")

def replace():
    entered.wait()
    Victim.__del__ = replacement
    changed.set()

worker = Thread(target=replace)
worker.start()
v = Victim()
v.cycle = [v]
del v
gc.collect()
worker.join()
w = Victim()
w.cycle = [w]
del w
gc.collect()
print("FINALIZER_METHOD_OWNER", events)
'''
EXPECTED="FINALIZER_METHOD_OWNER ['original completed', 'replacement completed']\n"


@pytest.mark.integration
def test_finalizer_method_owner_survives_class_mutation_and_collection(
    python_program_compiler,request,explicit_owned_runtime,tmp_path,capfd,
):
    assert_owned_program(PROGRAM,EXPECTED,tmp_path,python_program_compiler,
                         request.node.callspec.params['python_program_compiler'],
                         explicit_owned_runtime,capfd)
