"""Terminal weakref custody under a running incremental collector.

The program observes ordinary weakref behavior; it does not access private
queue records, invoke internal visitors directly, or manufacture invalid
heap states. Background batches and the exact final verdict are separate
observations.
"""
import subprocess
import textwrap
import pytest

PROGRAM = textwrap.dedent("""
    import gc
    import time
    import weakref
    from pcc.extern import extern, c_int64

    begin = extern("pcc_gc_cycle_full_begin", (), c_int64)
    step = extern("pcc_gc_cycle_full_step", (), c_int64)
    counter = extern("pcc_gc_cycle_full_counter", (c_int64,), c_int64)
    concurrent = extern("pcc_gc_cycle_full_set_concurrent", (c_int64,), c_int64)
    budget = extern("pcc_gc_cycle_full_set_slice_us", (c_int64,), c_int64)

    class Target:
        pass

    events = [[] for _ in range(64)]
    refs = []
    targets = []

    class Callback:
        def __init__(self, i, ordinal):
            self.i = i
            self.ordinal = ordinal

        def __call__(self, ref):
            pair = refs[self.i]
            assert ref() is None
            assert pair[0]() is None and pair[1]() is None
            assert pair[0].__callback__ is None
            assert pair[1].__callback__ is None
            events[self.i].append(self.ordinal)

    def populate():
        for i in range(64):
            target = Target()
            targets.append(target)
            refs.append((weakref.ref(target, Callback(i, 0)),
                         weakref.ref(target, Callback(i, 1))))

    def main():
        gc.disable()
        populate()
        filler = []
        for i in range(12000):
            item = [i, None]
            item[1] = item
            filler.append(item)
        gc.collect()
        gc.enable()
        gc.set_threshold(1000000, 1000000, 1000000)
        concurrent(1)
        budget(0)
        # Let the worker take a batch while the full cycle remains active.
        # A descheduled mutator can miss one cycle entirely; retry admission
        # with the same live heap instead of assuming any timing bound.
        admitted = False
        for attempt in range(10):
            previous = counter(4)
            if counter(3) == 0:
                assert begin() == 1, "full cycle not started"
            for i in range(2000):
                if counter(4) > previous:
                    break
                time.sleep(0.0001)
            if counter(4) > previous and counter(3) != 0:
                admitted = True
                break
        assert admitted, "background active cycle not observed"
        for i in range(64):
            targets[i] = None
            step()
        concurrent(0)
        gc.collect()
        for event in events:
            assert event == [1, 0], event
        assert len(filler) == 12000 and filler[0][0] == 0 and filler[-1][0] == 11999
        for item in filler:
            assert item[1] is item
        print("TERMINAL_WEAKREF_CUSTODY 64 128 worker")

    main()
""").lstrip()
EXPECTED = "TERMINAL_WEAKREF_CUSTODY 64 128 worker\n"

@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=('linux',),machines=('x86_64','amd64'))
def test_terminal_weakref_custody(tmp_path, python_program_compiler, threaded_pcc_runtime_archive, monkeypatch):
    monkeypatch.setenv('PCC_WITH_THREADS','1')
    source=tmp_path/'terminal_weakref_custody.py'
    binary=tmp_path/'terminal_weakref_custody'
    source.write_text(PROGRAM)
    python_program_compiler(str(source),str(binary),backend='self',runtime_archive=str(threaded_pcc_runtime_archive))
    for _ in range(3):
        result=subprocess.run([str(binary)],capture_output=True,text=True,timeout=120)
        assert (result.returncode,result.stdout,result.stderr)==(0,EXPECTED,''), result.stderr
