"""The runtime's own finalizer of files, over real descriptors.

The bodies of the collector's finalizer round, of ``py_file``, of its layers
and of the deallocator run unchanged in the host model of the owned stdio.
"""

from __future__ import annotations

from itertools import permutations
import os
from pathlib import Path

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.test_owned_fdopen_provider import POSIX_HOST, FileRuntime

RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime/py"
LOWER = 56
pytestmark = POSIX_HOST


class Collected(FileRuntime):
    """Files with counted references, and what the finalizer needs beside them."""

    def __init__(self):
        super().__init__()
        self.closed_descriptors, self.reported, self.freed = [], [], []
        self.ns.update({
            "py_incref": self.incref, "py_decref": self.decref, "pcc_refcount_incref": self.incref,
            "pcc_refcount_decref": self.count_down, "pcc_gc_store_ptr": self.store_owned,
            "py_err_report_unraisable": self.report, "pcc_gc_free_object_memory": self.freed.append,
            "pcc_runtime_tripwire_fail": lambda text, *_: pytest.fail(self.raw(text).decode()),
            "py_gen_finalize_pending": lambda _: 0, "pcc_capi_object_finalize_pending": lambda _: 0,
        })
        self.load_selected(RUNTIME / "py_obj_dealloc.py", {"py_dealloc_file"})
        self.load_selected(RUNTIME / "py_dunder.py", {"py_user_del_pending", "py_user_del_dispatch"})
        self.load_selected(RUNTIME / "freestanding_gc_cycle_collector.py", {"_maybe_finalize_unreachable"}, ("_CALLBACK",))
        # The two file modules use some names for different things.
        files, self.ns = self.ns, dict(self.ns)
        self.load_selected(RUNTIME / "py_file_layers.py", {"_fail", "_lower_slot", "_new_lower", "pcc_file_layer", "_detach", "_native_layer_open_locked", "_tag"}, ("_",))
        self.layers, self.ns = self.ns, files
        self.ns["pcc_file_layer"] = self.layers["pcc_file_layer"]

    @staticmethod
    def is_file(value):
        return hasattr(value, "memory") and 8 in value.memory.cells and value.memory.cells[8] == abi.PY_TYPE_FILE

    def incref(self, value):
        if self.is_file(value):
            value.memory.cells[0] += 1

    def count_down(self, value):
        value.memory.cells[0] -= 1
        return value.memory.cells[0]

    def decref(self, value):
        if self.is_file(value) and self.count_down(value) == 0:
            flags = self.read(value, abi.PYOBJECTHEADER_FLAGS_OFFSET)
            self.write(value, abi.PYOBJECTHEADER_FLAGS_OFFSET, flags | abi.PY_FLAG_GC_DEALLOCATING)
            self.ns["py_dealloc_file"](value)

    def store_owned(self, _owner, slot, value):
        old = self.read(slot, 0)
        self.incref(value)
        self.write(slot, 0, value)
        self.decref(old)

    def close(self, fd):
        self.closed_descriptors.append(fd)
        return super().close(fd)

    def report(self, message, file):
        """py_err_report_unraisable: tells the exception, if there is one, and clears it."""
        if self.error is not None:
            self.reported.append((self.raw(message).decode(), file.memory, self.error))
            self.error = None

    def text_over_buffer_over_raw(self, path, *, closefd=True):
        """A text file with something still to write, and the two files under it."""
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        text = self.fdopen(fd, closefd=closefd)
        assert self.ns["py_file_write"](text, self.string("kept")) == 4 and path.read_bytes() == b""
        buffer = self.layers["pcc_file_layer"](text)
        raw = self.layers["pcc_file_layer"](buffer)
        assert self.error is None and [file.memory for file in self.tracked] == [text.memory, buffer.memory, raw.memory]
        return fd, [text, buffer, raw]

    def finalize(self, files):
        """The collector's round for a batch: how many finalizers ran."""
        size = self.ns["_CALLBACK_RECORD_BYTES"]
        holds = self.alloc(size * len(files))
        for index, file in enumerate(files):
            self.write(holds, size * index + self.ns["_CALLBACK_OBJECT"], file)
            self.write(holds, size * index + self.ns["_CALLBACK_STATE"], 0)
        return self.ns["_maybe_finalize_unreachable"](holds, len(files))

    def pending(self, files):
        return [self.ns["py_user_del_pending"](file) for file in files]


@pytest.mark.parametrize("order", permutations(range(3)))
def test_one_finalizer_closes_the_stream_of_the_layers(tmp_path, order):
    runtime, path = Collected(), tmp_path / "file"
    fd, files = runtime.text_over_buffer_over_raw(path)
    assert runtime.pending(files) == [1, 1, 1]

    runtime.finalize([files[index] for index in order])

    assert path.read_bytes() == b"kept" and runtime.closed_descriptors == [fd]
    assert runtime.pending(files) == [0, 0, 0]
    assert runtime.error is None and runtime.reported == []
    # The descriptor can belong to another file by now: freeing must not close it.
    again = os.open(tmp_path / "other", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        assert again == fd
        for file in files:  # the sweep empties the slots, then the files are freed
            runtime.write(file, LOWER, None)
        for file in files:
            runtime.ns["py_dealloc_file"](file)
        assert runtime.closed_descriptors == [fd] and os.fstat(again)
        assert [file.memory for file in runtime.freed] == [file.memory for file in files]
    finally:
        os.close(again)


def test_a_second_round_finds_nothing_to_finalize(tmp_path):
    runtime = Collected()
    fd, files = runtime.text_over_buffer_over_raw(tmp_path / "file")
    runtime.finalize(files)
    runtime.finalize(files)
    assert runtime.closed_descriptors == [fd]


def test_the_last_release_closes_and_frees_the_layers(tmp_path):
    runtime, path = Collected(), tmp_path / "file"
    fd, files = runtime.text_over_buffer_over_raw(path)
    for file in reversed(files[1:]):
        runtime.decref(file)  # the names that the test had; the file above still owns each
    assert runtime.closed_descriptors == []
    runtime.decref(files[0])
    assert path.read_bytes() == b"kept" and runtime.closed_descriptors == [fd]
    assert {id(file.memory) for file in runtime.freed} == {id(file.memory) for file in files} and len(runtime.freed) == 3


@pytest.mark.parametrize("released", [False, True], ids=["collected", "released"])
def test_an_error_of_the_close_is_reported_and_the_exception_stays(tmp_path, released):
    runtime = Collected()
    fd, files = runtime.text_over_buffer_over_raw(tmp_path / "file")
    os.close(fd)  # behind the back of the file
    on_its_way = runtime.error = object()
    if released:
        for file in reversed(files):
            runtime.decref(file)
    else:
        runtime.finalize(files)
    assert runtime.error is on_its_way
    assert [message for message, _, _ in runtime.reported] == ["Exception ignored while finalizing file"]


def test_a_file_that_is_closed_or_given_away_has_no_finalizer(tmp_path):
    runtime = Collected()
    fd, files = runtime.text_over_buffer_over_raw(tmp_path / "closed")
    runtime.ns["py_file_close_checked"](files[0])
    assert runtime.pending(files) == [0, 0, 0] and runtime.closed_descriptors == [fd]

    runtime = Collected()
    runtime.ns["pcc_file_forget"] = runtime.layers["pcc_file_forget"] = lambda _: None
    fd, (text, buffer, _) = runtime.text_over_buffer_over_raw(tmp_path / "detached")
    given = runtime.layers["_detach"](text)
    assert given.memory is buffer.memory and runtime.pending([text, buffer]) == [0, 1]
    runtime.finalize([text])
    assert os.fstat(fd) and runtime.closed_descriptors == []
    runtime.finalize([buffer])
    assert runtime.closed_descriptors == [fd]


def test_a_borrowed_descriptor_stays_open(tmp_path):
    runtime, path = Collected(), tmp_path / "file"
    fd, files = runtime.text_over_buffer_over_raw(path, closefd=False)
    try:
        runtime.finalize(files)
        assert path.read_bytes() == b"kept" and runtime.closed_descriptors == [] and os.fstat(fd)
        assert runtime.pending(files) == [0, 0, 0]
    finally:
        os.close(fd)


def test_provisional_layer_does_not_inherit_retired_stream(tmp_path):
    runtime, path = Collected(), tmp_path / 'publication'
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    text = runtime.fdopen(fd)
    assert runtime.ns['py_file_write'](text,runtime.string('kept')) == 4
    original=runtime.layers['_new_lower']
    def close_before_publish(file):
        made=original(file)
        # Unpublished allocations are closed and name no underlying stream.
        assert runtime.read(made,24)==1 and runtime.read(made,16) is None
        runtime.ns['py_file_close_checked'](file)
        return made
    runtime.layers['_new_lower']=close_before_publish
    lower=runtime.layers['pcc_file_layer'](text)
    assert lower is not None and runtime.read(lower,24)==1 and runtime.read(lower,16) is None
    assert runtime.closed_descriptors==[fd] and path.read_bytes()==b'kept'
    runtime.decref(lower);runtime.decref(text)
    assert runtime.closed_descriptors==[fd]


def test_close_winner_cannot_transfer_a_retired_layer(tmp_path):
    runtime, path = Collected(), tmp_path / 'detach-close'
    fd,(text,buffer,raw)=runtime.text_over_buffer_over_raw(path)
    original=runtime.layers['pcc_file_layer']
    def close_before_detach(file):
        lower=original(file)
        runtime.ns['py_file_close_checked'](file)
        return lower
    runtime.layers['pcc_file_layer']=close_before_detach
    assert runtime.layers['_detach'](text) is None and runtime.error is not None
    assert runtime.read(text,LOWER) is buffer
    assert runtime.pending([text, buffer, raw])==[0,0,0]
    assert runtime.closed_descriptors==[fd] and path.read_bytes()==b'kept'


def test_losing_provisional_layer_owns_no_close_right(tmp_path):
    runtime,path=Collected(),tmp_path/'publication-loss'
    fd=os.open(path,os.O_CREAT|os.O_RDWR,0o600)
    text=runtime.fdopen(fd)
    original=runtime.layers['_new_lower']
    winners=[]
    def rival_publication(file):
        loser=original(file)
        assert runtime.read(loser,24)==1 and runtime.read(loser,16) is None
        runtime.layers['_new_lower']=original
        winners.append(runtime.layers['pcc_file_layer'](file))
        return loser
    runtime.layers['_new_lower']=rival_publication
    lower=runtime.layers['pcc_file_layer'](text)
    assert lower is winners[0] and runtime.closed_descriptors==[]
    assert runtime.ns['py_file_write'](text,runtime.string('kept'))==4
    runtime.ns['py_file_close_checked'](text)
    assert runtime.closed_descriptors==[fd] and path.read_bytes()==b'kept'
    runtime.decref(lower);runtime.decref(winners[0]);runtime.decref(text)
    assert runtime.closed_descriptors==[fd]


def test_raw_close_winner_cannot_detach_the_buffer(tmp_path):
    runtime,path=Collected(),tmp_path/'raw-close'
    fd,(text,buffer,raw)=runtime.text_over_buffer_over_raw(path)
    original=runtime.layers['pcc_file_layer']
    def close_raw_before_detach(file):
        lower=original(file)
        runtime.ns['py_file_close_checked'](raw)
        return lower
    runtime.layers['pcc_file_layer']=close_raw_before_detach
    assert runtime.layers['_detach'](text) is None and runtime.error is not None
    assert runtime.read(text,LOWER) is buffer
    assert runtime.closed_descriptors==[fd] and path.read_bytes()==b'kept'
