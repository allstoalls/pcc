"""What a display or a subscript store read from a name stays when a later operand binds the name again."""

from tests.python.cpython_comparison import run_both

SOURCE = '''
import gc
class Item:
    def __init__(self, name): self.name = name
    def __del__(self): print("gone", self.name)
    def __repr__(self): return "Item(" + self.name + ")"
shared = None
def bind_again():
    global shared
    shared = Item("second")
    gc.collect()
    return "bound"
def of_a_global(kind):
    global shared
    shared = Item("first")
    if kind == "list": made = [shared, bind_again(), shared]
    elif kind == "tuple": made = (shared, bind_again(), shared)
    elif kind == "long list": made = [shared, bind_again(), 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17]
    else: made = (shared, bind_again(), 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17)
    print(kind, made)
def of_a_captured_name(kind):
    held = Item("captured")
    def let_go():
        nonlocal held
        held = None
        gc.collect()
        return "let go"
    made = [held, let_go(), held] if kind == "list" else (held, let_go(), held)
    print(kind, made)
def of_a_local(kind):
    held = Item("local")
    made = [held, (held := 5), held] if kind == "list" else (held, (held := 5), held)
    print(kind, made)
class Box:
    def __setitem__(self, key, value): print("set", key, value)
    def __del__(self): print("gone", "box")
def of_a_splat():
    global shared
    shared = Item("before the splat")
    made = (shared, *[bind_again()])
    print("splat", made)
def of_a_store():
    global shared
    shared = Box()
    shared[bind_again()] = 1
    boxed = Box()
    shared = Item("stored")
    boxed[bind_again()] = shared
    shared = Item("sliced")
    boxed[bind_again():2] = shared
def that_fails():
    raise KeyError("no")
def of_a_failure(kind):
    global shared
    shared = Item("before")
    try:
        made = [shared, bind_again(), that_fails()] if kind == "list" else (shared, bind_again(), that_fails())
    except KeyError as error:
        print(kind, error)
for kind in ("list", "tuple", "long list", "long tuple"):
    of_a_global(kind)
for kind in ("list", "tuple"):
    of_a_captured_name(kind)
    of_a_local(kind)
    of_a_failure(kind)
of_a_splat()
of_a_store()
shared = None
print("end")
'''


def test_operands_keep_an_owner(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, SOURCE)
