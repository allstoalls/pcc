"""The word-wise byte helpers of py_str_accessors over a model's own memory.

The models that execute runtime bodies keep payloads in Python objects;
test_bytes_by_words.py compares the helpers themselves with CPython.
"""


def byte_words(load_i8, store_i8):
    def read(pointer, count):
        return bytes(load_i8(pointer, at) & 255 for at in range(count))

    def ascii_run(data, count):
        return next((at for at, byte in enumerate(read(data, count)) if byte > 127), count)

    def compare(left, right, count):
        one, two = read(left, count), read(right, count)
        return (one > two) - (one < two)

    def copy(target, source, count):
        for at, byte in enumerate(read(source, count)):
            store_i8(target, at, byte)
        return target

    return {
        "pcc_ascii_run": ascii_run,
        "pcc_byte_find": lambda hay, size, need, count: read(hay, size).find(read(need, count)),
        "pcc_byte_rfind": lambda hay, size, need, count: read(hay, size).rfind(read(need, count)),
        "_memcmp": compare,
        "memcpy": copy,
    }
