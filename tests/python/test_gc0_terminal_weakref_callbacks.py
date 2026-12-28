"""Terminal weakref callbacks clear siblings before reentrant user code.

Specification: weakref.ref callback ordering and PEP 442 disposal step 1.
CPython 3.15.3 clears callback attributes in PyObject_ClearWeakRefs and
preserves them in cyclic collection.
"""

import textwrap

import pytest

from tests.python.owned_regression_support import (
    assert_owned_program,
    explicit_owned_runtime,
)


PROGRAM = textwrap.dedent("""\
    import gc
    import threading
    import weakref

    events = []
    refs = []
    keep = []

    class Item:
        pass

    class Handler:
        def __init__(self, name):
            self.name = name

        def __call__(self, ref):
            events.append('call ' + self.name)
            refs.clear()

        def __del__(self):
            events.append('release ' + self.name)

    def make_last_owners():
        target = Item()
        refs.append(weakref.ref(target, Handler('old')))
        refs.append(weakref.ref(target, Handler('new')))

    def older_callback(ref):
        events.append('older')
        events.append(ref() is None)

    def unrelated_callback(ref):
        events.append('unrelated')

    def newer_callback(ref):
        events.append('newer')
        events.append(refs[0]() is None)
        events.append(refs[0].__callback__ is None)
        events.append(ref.__callback__ is None)
        events.append(refs[1].__callback__ is unrelated_callback)
        # The global chain's next node refers to a different, live target.
        # Its final owner disappears here, as do both same-target owners.
        refs.clear()
        gc.collect()

    def produce():
        target = Item()
        unrelated = Item()
        keep.append(unrelated)
        refs.append(weakref.ref(target, older_callback))
        refs.append(weakref.ref(unrelated, unrelated_callback))
        refs.append(weakref.ref(target, newer_callback))

    def cyclic_callback(ref):
        events.append((ref is refs[0], refs[0].__callback__ is cyclic_callback,
                       refs[1].__callback__ is cyclic_callback))

    def make_cycle():
        target = Item()
        target.self = target
        refs.append(weakref.ref(target, cyclic_callback))
        refs.append(weakref.ref(target, cyclic_callback))

    def main():
        worker = threading.Thread(target=produce)
        worker.start()
        worker.join()
        expected = ['newer', True, True, True, True, 'older', True]
        for attempt in range(8):
            gc.collect()
            if len(events) == len(expected):
                break
        assert events == expected, events
        assert refs == []
        keep.clear()
        gc.collect()
        assert events == expected, events
        events.clear()
        make_last_owners()
        assert events == ['call new', 'call old', 'release old', 'release new'], events
        assert refs == []
        events.clear()
        make_cycle()
        gc.collect()
        assert events == [(False, True, True), (True, True, True)], events
        print('TERMINAL_WEAKREF_CALLBACKS_OK')

    main()
""")


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_terminal_weakref_callback_mutation_native_five_gc(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        PROGRAM, "TERMINAL_WEAKREF_CALLBACKS_OK\n", tmp_path,
        python_program_compiler, mode, explicit_owned_runtime, capfd,
        provenance_probe="2",
    )
    assert (tmp_path / "compiler-wrapper.stderr").read_text() == ""
