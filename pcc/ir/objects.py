"""Managed objects whose references the generated code counts itself.

A reference is the address of its object, and an owned one is a count in its
first word. The collector finds the objects that only unreachable objects
still count, so what a frame, a register or a global owns needs no other
record. `managed` gives a language handles instead: cells that the runtime
allocates and registers. Counts are not atomic. Only one thread may use the
objects of a module.

The runtime (pcc/runtime/py/py_counted_objects.py) collects cycles
only when it allocates an object, so between two allocations the words of an
object may be out of step. When one starts, the slots of every object must hold
values.

Words of an object:

    0  its count
    1  the header of the runtime
    2  its descriptor
    3  the number of its elements
    4  fixed words; then the elements

Words of a descriptor: the version, the bytes before the elements, the bytes of
an element, the offset of the first slot, the number of slots, which stand one
after another, and the slots of an element (one or none). What follows belongs
to the language, and starts with a tag. A slot holds a reference, or a word with
one of its two lowest bits set, which the collector passes over.

The runtime supplies three functions:

    object pcc_rt_object_alloc(descriptor, elements)
        a zeroed object with the count 1, or null
    void pcc_rt_object_free(object)
        takes back an object that has the empty descriptor, so no slots
    word pcc_rt_object_pool()
        how many dead objects of one size this code may keep for itself

A kept object is a live one for the collector: its count is still 1, and the
empty descriptor shows no slots. The word of its elements links the next one.
A constant object is static data that owns itself, so its count never ends. Its
header says the same to the runtime, which then leaves the count alone.
"""
from .compat import ir
from .managed import I8, I64, NULL, POINTER, ManagedRuntime, word

COUNT, DESCRIPTOR, ELEMENTS, FIRST = 0, 2, 3, 4
VERSION = 2
PREFIX, STRIDE, START, SLOTS, ELEMENT_SLOTS, TAG, OWN = range(1, 8)
POOLED = 16  # The most fixed words of an object that is kept.
READS = frozenset(("icmp", "and", "or", "xor", "add", "sub", "mul", "shl", "lshr", "ashr", "zext", "sext", "trunc",
                   "ptrtoint", "inttoptr", "bitcast", "getelementptr", "load"))  # These end no object.
CONSTANT = 35 | 1 << 32  # A header: the type of these objects, and the flag of an object that never ends.


class CountedObjects(ManagedRuntime):
    def __init__(self, module, prefix, failures):
        super().__init__(module, prefix, failures)
        self.descriptors = {}
        self.constants = 0
        self.pools = None

    # Words ---------------------------------------------------------------

    def place(self, builder, reference, index):
        """The address of a word of an object or a descriptor."""
        if isinstance(index, int):  # A backend folds an offset in bytes into the access.
            byte = builder.gep(builder.inttoptr(reference, POINTER), [word(8 * index)])
            return builder.bitcast(byte, I64.as_pointer())
        return builder.gep(builder.inttoptr(reference, I64.as_pointer()), [index])

    def read(self, builder, reference, index):
        return builder.load(self.place(builder, reference, index))

    def write(self, builder, reference, index, value):
        builder.store(value, self.place(builder, reference, index))

    def described(self, builder, reference, index):
        """A word of the descriptor of an object."""
        return self.read(builder, self.read(builder, reference, DESCRIPTOR), index)

    def is_reference(self, builder, value):
        return builder.icmp_unsigned("==", builder.and_(value, word(3)), word(0))

    # Static data ---------------------------------------------------------

    def static(self, name, words, writable=False, data=b""):
        """The word of a table of integers and addresses, with `data` after them."""
        kinds, values = [], []
        for item in words:
            address = not isinstance(item, int)
            kinds.append(POINTER if address else I64)
            values.append(item.bitcast(POINTER) if address else word(item))
        if data:
            kinds.append(ir.ArrayType(I8, len(data)))
            values.append(ir.Constant(kinds[-1], bytearray(data)))
        shape = ir.LiteralStructType(kinds)
        return self.constant(self.prefix + name, shape, ir.Constant(shape, values), writable=writable)

    def descriptor(self, tag, raw, slots, element=0, element_slots=0, own=()):
        """`raw` words, then `slots`, then elements of `element` bytes. `own` words follow the tag."""
        key = (tag, raw, slots, element, element_slots, *(getattr(item, "name", item) for item in own))
        if key not in self.descriptors:
            self.descriptors[key] = self.static("type_" + str(len(self.descriptors)), self.description(
                tag, 8 * (FIRST + raw + slots), raw, slots, element, element_slots) + own)
        return self.descriptors[key]

    def describe(self, builder, *key):
        return builder.ptrtoint(self.descriptor(*key), I64)

    @staticmethod
    def description(tag, prefix, raw, slots, element=0, element_slots=0):
        return (VERSION, prefix, element, 8 * (FIRST + raw), slots, element_slots, tag)

    def constant_object(self, descriptor, words=(), elements=0, data=b""):
        """An object in static data. Its slots hold constants or other such objects."""
        self.constants += 1
        return self.static("object_" + str(self.constants), (1, CONSTANT, descriptor, elements, *words), True, data)

    # Objects -------------------------------------------------------------

    def pool(self, builder, index):
        """Two words for each size: the first kept object, and how many more may be kept."""
        if self.pools is None:
            words = [word(0)] * (2 * (POOLED + 1))
            shape = ir.ArrayType(I64, len(words))
            self.pools = self.constant(self.prefix + "pools", shape, ir.Constant(shape, words), writable=True)
        if isinstance(index, int):
            byte = builder.gep(builder.bitcast(self.pools, POINTER), [word(8 * index)])
            return builder.bitcast(byte, I64.as_pointer())
        return builder.gep(builder.bitcast(self.pools, I64.as_pointer()), [index])

    def obtain(self, builder, descriptor, elements):
        """An object from the runtime."""
        return builder.call(self.obtaining(), [descriptor, elements])

    def obtaining(self):
        def emit(function, b):
            allocate = self.external("pcc_rt_object_alloc", POINTER, [POINTER, I64])
            made = b.call(allocate, [b.inttoptr(function.args[0], POINTER), function.args[1]])
            failed, ready = function.append_basic_block("failed"), function.append_basic_block("ready")
            b.cbranch(b.icmp_unsigned("==", made, NULL), failed, ready)
            b.position_at_end(failed)
            self.fatal(b, "allocation")
            b.position_at_end(ready)
            b.ret(b.ptrtoint(made, I64))
        return self.helper("obtain", I64, [I64, I64], emit)

    def fixed(self, builder, tag, raw, slots):
        """An object without elements. The caller stores each of its words at once."""
        return self.shaped(builder, self.descriptor(tag, raw, slots), raw + slots)

    def shaped(self, builder, descriptor, words):
        """An object of `words` fixed words with this descriptor, like `fixed`."""
        descriptor = builder.ptrtoint(descriptor, I64)
        if words > POOLED:
            return self.obtain(builder, descriptor, word(0))

        def emit(function, b):
            descriptor, = function.args
            kept, none = function.append_basic_block("kept"), function.append_basic_block("none")
            head, room = self.pool(b, 2 * words), self.pool(b, 2 * words + 1)
            found = b.load(head)
            b.cbranch(b.icmp_unsigned("!=", found, word(0)), kept, none)
            b.position_at_end(none)
            b.ret_tail_call(self.obtaining(), [descriptor, word(0)])
            b.position_at_end(kept)
            b.store(self.read(b, found, ELEMENTS), head)
            b.store(b.add(b.load(room), word(1)), room)
            self.write(b, found, DESCRIPTOR, descriptor)
            b.ret(found)
        return builder.call(self.helper("fixed_" + str(words), I64, [I64], emit), [descriptor])

    def retain(self, builder, value):
        """One more count for a value that may be a constant."""
        def emit(function, b):
            value, = function.args
            constant = self.when(function, b, self.is_reference(b, value))
            count = self.place(b, value, COUNT)
            b.store(b.add(b.load(count), word(1)), count)
            b.ret_void()
            b.position_at_end(constant)
            b.ret_void()
        if not isinstance(value, ir.Constant):
            builder.call(self.helper("retain", ir.VoidType(), [I64], emit), [value])

    def copy(self, builder, value):
        """A second owned value."""
        self.retain(builder, value)
        return value

    def release(self, builder, value):
        """One count less. The last one ends the object."""
        def emit(function, b):
            value, = function.args
            constant = self.when(function, b, self.is_reference(b, value))
            place = self.place(b, value, COUNT)
            count = b.load(place)
            last = self.when(function, b, b.icmp_unsigned("!=", count, word(1)))
            b.store(b.sub(count, word(1)), place)
            b.ret_void()
            b.position_at_end(last)
            b.ret_tail_call(self.end(), [value])
            b.position_at_end(constant)
            b.ret_void()
        if not isinstance(value, ir.Constant) and not self.take_back(builder.block, value):
            builder.call(self.helper("release", ir.VoidType(), [I64], emit), [value])

    def take_back(self, block, value):
        """Remove the `retain` of a value that the block has only read since. Gives whether there was one.

        Another count kept the value alive before, and nothing that could end it stands in between.
        """
        retain = f"@{self.prefix}retain(i64 "
        harmless = retain, f"@{self.prefix}has_tag("
        records = block._instrs
        for index in range(len(records) - 1, max(-1, len(records) - 25), -1):
            name, text = records[index].opname, records[index].text
            if name == "call":
                if f"{retain}{value})" in text:
                    del records[index], block._text_lines[index]
                    return True
                if not any(item in text for item in harmless):
                    return False
            elif name not in READS:
                return False
        return False

    def end(self):
        """End an object with its last count, and all that ends with it.

        Dead objects wait in a list through their first words, so data of any
        depth needs no stack.
        """
        def emit(function, b):
            value, = function.args
            names = ("object", "elements", "slots", "slot", "inside", "reference", "last", "shared", "next_slot",
                     "done", "again", "finished")
            (start, elements, fixed, slot, inside, reference, last, shared, following, done, again, finished) = (
                function.append_basic_block(name) for name in names)
            entry = b.block
            b.branch(start)
            b.position_at_end(start)
            current, waiting = b.phi(I64), b.phi(I64)
            current.add_incoming(value, entry)
            waiting.add_incoming(word(0), entry)
            descriptor = self.read(b, current, DESCRIPTOR)
            slots, begin = self.read(b, descriptor, SLOTS), b.add(current, self.read(b, descriptor, START))
            b.cbranch(b.icmp_unsigned("==", self.read(b, descriptor, ELEMENT_SLOTS), word(0)), fixed, elements)
            b.position_at_end(elements)
            every = b.add(slots, self.read(b, current, ELEMENTS))
            b.branch(fixed)
            b.position_at_end(fixed)
            total = b.phi(I64)
            total.add_incoming(slots, start)
            total.add_incoming(every, elements)
            limit = b.add(begin, b.shl(total, word(3)))
            b.branch(slot)
            b.position_at_end(slot)
            at, dead = b.phi(I64), b.phi(I64)
            at.add_incoming(begin, fixed)
            dead.add_incoming(waiting, fixed)
            b.cbranch(b.icmp_unsigned("<", at, limit), inside, done)
            b.position_at_end(inside)
            child = self.read(b, at, 0)
            b.cbranch(self.is_reference(b, child), reference, following)
            b.position_at_end(reference)
            count = self.read(b, child, COUNT)
            b.cbranch(b.icmp_unsigned("==", count, word(1)), last, shared)
            b.position_at_end(last)
            self.write(b, child, COUNT, dead)
            b.branch(following)
            b.position_at_end(shared)
            self.write(b, child, COUNT, b.sub(count, word(1)))
            b.branch(following)
            b.position_at_end(following)
            chain = b.phi(I64)
            for origin, source in ((dead, inside), (child, last), (dead, shared)):
                chain.add_incoming(origin, source)
            at.add_incoming(b.add(at, word(8)), following)
            dead.add_incoming(chain, following)
            b.branch(slot)
            b.position_at_end(done)
            self.discard(b, current)
            b.cbranch(b.icmp_unsigned("==", dead, word(0)), finished, again)
            b.position_at_end(again)
            current.add_incoming(dead, again)
            waiting.add_incoming(self.read(b, dead, COUNT), again)
            self.write(b, dead, COUNT, word(1))
            b.branch(start)
            b.position_at_end(finished)
            b.ret_void()
        return self.helper("end", ir.VoidType(), [I64], emit)

    def discard(self, builder, value, words=None):
        """Give up the memory of an object with the count 1 whose slots are given up already.

        `words` is the number of its fixed words, if the caller knows it.
        """
        if words is not None and words > POOLED:
            words = None

        def emit(function, b):
            value, = function.args
            keep, back = function.append_basic_block("keep"), function.append_basic_block("back")
            if words is None:
                small = function.append_basic_block("small")
                descriptor = self.read(b, value, DESCRIPTOR)
                prefix, stride = self.read(b, descriptor, PREFIX), self.read(b, descriptor, STRIDE)
                self.write(b, value, DESCRIPTOR, self.describe(b, 0, 0, 0))
                fits = b.icmp_unsigned("<=", b.or_(prefix, b.shl(stride, word(16))), word(8 * (FIRST + POOLED)))
                b.cbranch(fits, small, back)
                b.position_at_end(small)
                index = b.lshr(b.sub(prefix, word(8 * FIRST)), word(2))
            else:
                self.write(b, value, DESCRIPTOR, self.describe(b, 0, 0, 0))
                index = 2 * words
            head, room = self.pool(b, index), self.pool(b, index + 1 if words is not None else b.add(index, word(1)))
            left = b.load(room)
            b.cbranch(b.icmp_unsigned("==", left, word(0)), back, keep)
            b.position_at_end(keep)
            b.store(b.sub(left, word(1)), room)
            self.write(b, value, ELEMENTS, b.load(head))
            b.store(value, head)
            b.ret_void()
            b.position_at_end(back)
            self.give_back(b, value)
            b.ret_void()
        name = "discard" if words is None else "discard_" + str(words)
        builder.call(self.helper(name, ir.VoidType(), [I64], emit), [value])

    def take(self, builder, value, mask, whole=False, words=None):
        """Own the slots of `mask`, which the caller has read from an object, and release the object.

        When its count is the last one, the slots move and nothing is counted.
        `whole` claims that the object has no other slots, and `words` is the
        number of its fixed words, if the caller knows it.
        """
        if mask.bit_length() > 60:
            for index in range(mask.bit_length()):
                if mask >> index & 1:
                    self.retain(builder, self.read(builder, value, FIRST + index))
            self.release(builder, value)
            return
        def emit(function, b):
            value, = function.args
            last, shared, every = (function.append_basic_block(name) for name in ("last", "shared", "all"))
            count = self.read(b, value, COUNT)
            b.cbranch(b.icmp_unsigned("==", count, word(1)), last, shared)
            b.position_at_end(shared)
            self.write(b, value, COUNT, b.sub(count, word(1)))
            taken = [index for index in range(mask.bit_length()) if mask >> index & 1]
            for index in taken:
                self.retain(b, self.read(b, value, FIRST + index))
            b.ret_void()
            b.position_at_end(last)
            if whole:
                b.branch(every)
                b.position_at_end(every)
                self.discard(b, value, words)
                b.ret_void()
                return
            slots = self.described(b, value, SLOTS)
            if mask & mask + 1 == 0:
                some = function.append_basic_block("some")
                b.cbranch(b.icmp_unsigned("==", slots, word(len(taken))), every, some)
            else:
                some = b.block
            b.position_at_end(every)
            self.discard(b, value)
            b.ret_void()
            b.position_at_end(some)
            enter, elements, check, test, drop, following = (function.append_basic_block(name) for name in (
                "fixed", "elements", "check", "test", "drop", "next"))
            b.cbranch(b.icmp_unsigned("==", self.described(b, value, ELEMENT_SLOTS), word(0)), enter, elements)
            b.position_at_end(elements)
            for index in taken:
                self.retain(b, self.read(b, value, FIRST + index))
            b.ret_tail_call(self.end(), [value])
            b.position_at_end(enter)
            b.branch(check)
            b.position_at_end(check)
            index = b.phi(I64)
            index.add_incoming(word(0), enter)
            b.cbranch(b.icmp_unsigned("<", index, slots), test, every)
            b.position_at_end(test)
            wanted = b.and_(b.lshr(word(mask), index), word(1))
            b.cbranch(b.icmp_unsigned("!=", wanted, word(0)), following, drop)
            b.position_at_end(drop)
            self.release(b, self.read(b, value, b.add(index, word(FIRST))))
            b.branch(following)
            b.position_at_end(following)
            index.add_incoming(b.add(index, word(1)), following)
            b.branch(check)
        name = "take_" + "all_" * whole + str(mask) + ("" if words is None else "_" + str(words))
        builder.call(self.helper(name, ir.VoidType(), [I64], emit), [value])

    def give_back(self, builder, value):
        """Return the memory of an object without slots to the runtime."""
        free = self.external("pcc_rt_object_free", ir.VoidType(), [POINTER])
        builder.call(free, [builder.inttoptr(value, POINTER)])

    # A run of the module -------------------------------------------------

    def open_pools(self, builder):
        """Ask the runtime once how many dead objects may be kept."""
        limit = builder.call(self.external("pcc_rt_object_pool", I64, []), [])
        for size in range(POOLED + 1):
            builder.store(limit, self.pool(builder, 2 * size + 1))

    def close_pools(self, builder):
        """Give back every object that was kept."""
        def emit(function, b):
            sizes, objects, one, following, done = (function.append_basic_block(name) for name in (
                "sizes", "objects", "one", "following", "done"))
            entry = b.block
            b.branch(sizes)
            b.position_at_end(sizes)
            size = b.phi(I64)
            size.add_incoming(word(0), entry)
            head = self.pool(b, size)
            b.store(word(0), self.pool(b, b.add(size, word(1))))
            b.branch(objects)
            b.position_at_end(objects)
            found = b.load(head)
            b.cbranch(b.icmp_unsigned("!=", found, word(0)), one, following)
            b.position_at_end(one)
            b.store(self.read(b, found, ELEMENTS), head)
            self.give_back(b, found)
            b.branch(objects)
            b.position_at_end(following)
            size.add_incoming(b.add(size, word(2)), following)
            b.cbranch(b.icmp_unsigned("<", size, word(2 * POOLED)), sizes, done)
            b.position_at_end(done)
            b.ret_void()
        builder.call(self.helper("close_pools", ir.VoidType(), [], emit), [])
