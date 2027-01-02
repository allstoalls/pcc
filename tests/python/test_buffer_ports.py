"""Compare PCC's actual library classes with CPython using host buffer objects."""
import array
import gc
import io
import operator
import types
import weakref

import pytest

from tests.host_stdlib_ports import _execute


def ports(exporters=None):
    # Model just the native export counter. The runtime's lock and counter
    # transitions have their own checks in test_bytearray_container_lock.
    held = set()

    def member_view(owner, storage):
        assert owner._pin.obj is storage
        if exporters is not None:
            # The host puts a private _buffer_wrapper in view.obj for a
            # Python __buffer__ method. PCC projects the owner's exporter.
            exporters.append(owner.__pcc_exporter__)
        return memoryview(owner._pin)

    bindings = {
        "py_obj_index": operator.index,
        "py_file_unsupported_class": lambda: io.UnsupportedOperation,
        "py_file_publish_class": lambda *args: 0,
        "py_file_publish_no_fileno": lambda *args: 0,
        "pcc_bytearray_exports": lambda buf: int(id(buf) in held),
        # Host memoryview owns the Python exporter through PEP 688.
        "py_bytearray_member_view": member_view,
    }
    extern = types.SimpleNamespace(c_int64=int, c_obj=object, c_void=None, c_rawptr=int,
                                   extern=lambda name, args, result: bindings.get(name))
    visible = {"pcc.extern": extern, "_pcc_type_alias": types}
    return _execute("_io", visible).BytesIO, _execute("array", visible).array, held


def test_derived_views_keep_the_stream_until_the_last_release():
    stream, _, _ = ports()
    for factory in (stream, io.BytesIO):
        file = factory(b"abcdef")
        ref = weakref.ref(file)
        first = file.getbuffer()
        child = first[1:].toreadonly()
        other = file.getbuffer().cast("H")
        assert child.obj is first.obj and other.obj is not first.obj
        first.release()
        del file
        gc.collect()
        assert ref() is not None and child.tobytes() == b"bcdef"
        other.release()
        assert ref() is not None
        child.release()
        gc.collect()
        assert ref() is None


def test_saved_exporter_can_be_used_again_after_a_resize():
    exporters = []
    stream, _, _ = ports(exporters)
    for factory in (stream, io.BytesIO):
        file = factory(b"abc")
        with file.getbuffer() as view:
            exporter = exporters.pop() if factory is stream else view.obj
        file.seek(0, 2)
        file.write(b"def")
        with memoryview(exporter) as fresh:
            assert fresh.tobytes() == b"abcdef"
            fresh[1] = 120
        assert file.getvalue() == b"axcdef"
        file.close()


def test_exported_bytesio_reads_and_errors_match_cpython():
    stream, _, held = ports()

    def observe(factory):
        result = []
        file = factory(b"abcdef")
        file.seek(1)
        view = file.getbuffer()
        alias = view[2:]
        view.release()
        if factory is stream:
            held.add(id(file._buf))
        bad = alias[::2]
        for name, args in [
            ("write", (b"x",)), ("write", (b"",)), ("close", ()), ("truncate", (-1,)),
            ("truncate", (6,)), ("__init__", (b"new",)), ("__setstate__", ((b"new", 1, None),)),
            ("readinto", (b"",)), ("readinto1", (bad,)), ("write", (bad,)),
        ]:
            with pytest.raises((TypeError, BufferError)) as error:
                getattr(file, name)(*args)
            result.append((type(error.value), str(error.value), file.tell(), file.getvalue()))
        bad.release()
        result.append((file.readinto(alias), file.tell(), file.getvalue()))
        alias[0] = 90
        alias.release()
        held.clear()
        data = array.array("H", [0, 0])
        result.append((file.readinto1(data), data.tobytes(), file.tell()))
        file.seek(20)
        result.append((file.readinto(data), file.tell()))
        file.seek(0)
        result.append((file.write(b"x"), file.getvalue()))
        file.close()
        return result

    assert observe(stream) == observe(io.BytesIO)


@pytest.mark.parametrize("code", ["b", "H", "I", "q", "e", "f", "d", "Zf", "Zd", "w"])
def test_extended_array_slices_preserve_storage_bits(code):
    _, own, _ = ports()
    unit = array.array(code).itemsize
    raw = bytes((53 * i + 17) & 255 for i in range(unit * 13))
    actual, reference = own(code, raw), array.array(code, raw)
    for key in (slice(None, None, -1), slice(1, 12, 3), slice(11, 0, -3),
                slice(500, -500, -2), slice(-99, None, -1), slice(5, 5, 3)):
        assert actual[key].tobytes() == reference[key].tobytes()
        actual[key] = actual[key][::-1]
        reference[key] = reference[key][::-1]
        assert actual.tobytes() == reference.tobytes()
    actual[::-1] = actual
    reference[::-1] = reference
    assert actual.tobytes() == reference.tobytes()
