"""Function-local pointer identity checks for emitted ownership IR."""
import re


def function_bodies(text):
    """Yield definitions, excluding declarations and keeping SSA scopes apart."""
    for match in re.finditer(r'^define [^\n]*@([\w.$]+)\([^\n]*\).*?^}', text, re.M | re.S):
        yield match[1], match[0]


def pointer_bitcast_aliases(body):
    """Recognize only ptr-to-ptr bitcasts in one function body.

    GEPs (including zero offsets) and address-space casts keep their own
    identities. Following either requires a separate proof.
    """
    assert len(re.findall(r'^define\b', body, re.M)) <= 1, 'multiple SSA scopes'
    return dict(re.findall(
        r'^\s*(%[\w.$]+) = bitcast ptr (%[\w.$]+) to ptr\s*$', body, re.M,
    ))


def canonical_pointer(value, aliases):
    visited = set()
    while value in aliases:
        assert value not in visited, ('cyclic pointer alias', value)
        visited.add(value)
        value = aliases[value]
    return value


_FRAME_ENTRY = re.compile(
    r'call void[^\n@]*@pcc_gc_frame_enter(?:_lifo)?(?:_local)?(?:_mapped)?\([^\n]*ptr (%[\w.$]+)\)')


def registered_frame_slot(body, pointer, aliases, end):
    """POINTER is a frame-registered stack slot before offset END of BODY.

    A slot is its own `alloca ptr` registered by a frame entry, or element k
    of a function-scope `alloca [n x ptr]` (the borrowed parameters) whose
    array a frame entry registered. Registration is any pcc_gc_frame_enter
    form: LIFO or function scope, plain, local or mapped.
    """
    registered = {canonical_pointer(match[1], aliases) for match in _FRAME_ENTRY.finditer(body[:end])}
    if re.search(re.escape(pointer) + r' = alloca ptr\b', body):
        return pointer in registered
    element = re.search(re.escape(pointer) + r' = getelementptr \[\d+ x ptr\], ptr (%[\w.$]+), i32 0, i32 \d+', body)
    if element is None:
        return False
    base = canonical_pointer(element[1], aliases)
    return bool(re.search(re.escape(base) + r' = alloca \[\d+ x ptr\]', body)) and base in registered


def tagged_word_slot(body, pointer):
    """POINTER is an `alloca ptr` that only ever holds tagged small ints.

    A tagged int (an odd word) is no object, so its operand slot needs no
    frame root.
    """
    if not re.search(re.escape(pointer) + r' = alloca ptr\b', body):
        return False
    stored = re.findall(r'store ptr (%[\w.$]+|inttoptr \(i64 -?\d+ to ptr\)), ptr ' + re.escape(pointer) + r'\b', body)
    if not stored or len(stored) != len(re.findall(r', ptr ' + re.escape(pointer) + r'$', body, re.M)):
        return False
    for value in stored:
        constant = re.search(r'\(i64 (-?\d+) to ptr\)', value) or re.search(
            re.escape(value) + r' = inttoptr i64 (-?\d+) to ptr', body)
        if constant is None or int(constant[1]) & 1 == 0:
            return False
    return True
