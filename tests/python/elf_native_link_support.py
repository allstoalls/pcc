"""Run the kernels of ``elf_native_link`` on CPython with checked memory.

Every load and store names an object or an allocated block, and an access
outside of it fails the test.
"""

import struct

from pcc.backend import elf_native_link

_OFFSETS = {
    "object.bytes.data_offset": 32,
    "object.bytearray.data_offset": 48,
    "object.bytearray.block_offset": 24,
}
_BLOCK_SHIFT = 40


class Memory:
    def __init__(self):
        self.blocks = {}
        self.count = 0

    def calloc(self, count, size):
        self.count += 1
        self.blocks[self.count] = bytearray(count * size)
        return self.count << _BLOCK_SHIFT

    def free(self, block):
        if block:
            del self.blocks[block >> _BLOCK_SHIFT]

    def _place(self, base, offset, size):
        if type(base) is int:
            offset += base
            data = self.blocks[offset >> _BLOCK_SHIFT]
            offset &= (1 << _BLOCK_SHIFT) - 1
        else:
            data = base
            offset -= _OFFSETS["object." + type(base).__name__ + ".data_offset"]
        assert 0 <= offset <= len(data) - size, "access outside its object"
        return data, offset

    def _load(self, code):
        row = struct.Struct("<" + code)

        def load(base, offset):
            return row.unpack_from(*self._place(base, offset, row.size))[0]
        return load

    def _store(self, size):
        def store(base, offset, value):
            data, offset = self._place(base, offset, size)
            data[offset:offset + size] = (value & ((1 << size * 8) - 1)).to_bytes(size, "little")
        return store

    def install(self, monkeypatch):
        for name, value in dict(
            abi_constant=_OFFSETS.__getitem__, calloc=self.calloc, free=self.free,
            load_i32=self._load("i"), load_i64=self._load("q"),
            store_i32=self._store(4), store_i64=self._store(8),
            ptr_to_int=int, int_to_ptr=int, null=lambda: 0,
            ptr_is_null=lambda pointer: int(not pointer), load_ptr=lambda base, offset: 0,
            _NATIVE_WORDS=True,
        ).items():
            monkeypatch.setattr(elf_native_link, name, value)
