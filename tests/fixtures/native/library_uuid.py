import uuid, copy, pickle
u = uuid.UUID("{12345678-1234-5678-1234-567812345678}"); print(repr(u), u.hex, u.int, u.urn, u.fields, u.bytes, u.bytes_le, u.variant, u.version, u.is_safe, u.time_low, u.clock_seq, u.node)
print(uuid.UUID(bytes=b"\x12\x34\x56\x78" * 4) == u, uuid.UUID(int=5), uuid.UUID(fields=(1, 2, 3, 4, 5, 6)), uuid.UUID(hex="0" * 32, version=4), uuid.UUID(bytes_le=u.bytes_le))
print(uuid.uuid3(uuid.NAMESPACE_DNS, "python.org"), uuid.uuid5(uuid.NAMESPACE_URL, "http://python.org/"), uuid.uuid5(uuid.NAMESPACE_OID, b"x"), uuid.uuid8(1, 2, 3), uuid.NIL, uuid.MAX)
for f in (uuid.uuid1, uuid.uuid4, uuid.uuid6, uuid.uuid7, uuid.uuid8): x = f(); print(x.version, x.variant, len(str(x)), x != f(), f.__doc__.splitlines()[0])
print(sorted([uuid.UUID(int=3), uuid.UUID(int=1)]), u < uuid.MAX, hash(u) == hash(uuid.UUID(int=u.int)), copy.copy(u) == u, copy.deepcopy(u) == u, pickle.loads(pickle.dumps(u)) == u, list(uuid.SafeUUID), uuid.uuid1(node=5, clock_seq=9).node, uuid.uuid1(node=5, clock_seq=9).clock_seq, 0 < uuid.getnode() < 1 << 48)
for c in (lambda: uuid.UUID("x"), lambda: uuid.UUID(), lambda: uuid.UUID(int=-1), lambda: uuid.UUID(bytes=b"1"), lambda: uuid.UUID(hex="0" * 32, version=9), lambda: setattr(u, "int", 3)):
    try: print(c())
    except (TypeError, ValueError) as e: print(type(e).__name__, e)
