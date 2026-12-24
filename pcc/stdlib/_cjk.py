"""What the CJK codec modules share: tables and the two byte shape."""
from _multibytecodec import TOO_FEW, MultibyteCodec, Rules

HOLE = "\ufffd"


def cells(size, *tables):
    """A list of ``size`` characters, holes for the rest, from runs."""
    found = [HOLE] * size
    for table in tables:
        for start, text in table:
            at = start
            for character in text:
                found[at] = character
                at += 1
    return found


def reverse(found, exceptions):
    """The first cell of each character, or what ``exceptions`` says."""
    codes = {}
    at = 0
    for character in found:
        if character != HOLE and character not in codes:
            codes[character] = at
        at += 1
    for character, code in exceptions.items():
        if code < 0:
            codes.pop(character, None)
        else:
            codes[character] = code
    return codes


class Set:
    """One character set, read into lists when it is first used."""

    def __init__(self, size, tables, exceptions):
        self._parts = (size, tables, exceptions)
        self._cells = None
        self._codes = None

    def cells(self):
        found = self._cells
        if found is None:
            size, tables, exceptions = self._parts
            found = self._cells = cells(size, *tables)
        return found

    def codes(self):
        codes = self._codes
        if codes is None:
            codes = self._codes = reverse(self.cells(), self._parts[2])
        return codes


class Window:
    """The rows and columns of a wider set from A1 A1 on."""

    def __init__(self, whole, leads, trails, change=(), exceptions=()):
        self._whole = whole
        self._shape = (leads, trails)
        self._change = change
        self._cells = None
        self._codes = None

    def cells(self):
        found = self._cells
        if found is None:
            leads, trails = self._shape
            whole = self._whole.cells()
            found = []
            for lead in range(0xA1 - leads.start, 0xFF - leads.start):
                start = lead * len(trails) + 0xA1 - trails.start
                found += whole[start : start + 94]
            for start, text in self._change:
                at = start
                for character in text:
                    found[at] = character
                    at += 1
            self._cells = found
        return found

    def codes(self):
        codes = self._codes
        if codes is None:
            codes = self._codes = reverse(self.cells(), {})
        return codes


class TwoBytes(Rules):
    """ASCII, and characters of two bytes, the first above 7F."""

    def __init__(self, name, characters, first_lead, trails):
        self.name = name
        self._characters = characters
        self._first = first_lead
        self._width = len(trails)
        self._trails = trails
        places = [-1] * 256
        at = 0
        for trail in trails:
            places[trail] = at
            at += 1
        self._places = places

    def encode_step(self, state, text, at, end, out, flush):
        codes = self._characters.codes()
        while at < end:
            character = text[at]
            if character < "\x80":
                out.append(ord(character))
            else:
                code = codes.get(character, -1)
                if code < 0:
                    return 1, at
                lead, trail = divmod(code, self._width)
                out.append(self._first + lead)
                out.append(self._trails[trail])
            at += 1
        return 0, at

    def decode_step(self, state, data, at, end, out):
        found = self._characters.cells()
        while at < end:
            lead = data[at]
            if lead < 0x80:
                out.append(chr(lead))
                at += 1
                continue
            if end - at < 2:
                return TOO_FEW, at
            trail = self._places[data[at + 1]]
            code = (lead - self._first) * self._width + trail
            if lead < self._first or trail < 0 or code >= len(found) or found[code] == HOLE:
                return 1, at
            out.append(found[code])
            at += 2
        return 0, at


def getter(rules):
    """The ``getcodec`` of a module with these encodings."""
    known = {rule.name: rule for rule in rules}

    def getcodec(encoding, /):
        if not isinstance(encoding, str):
            raise TypeError("encoding name must be a string.")
        rule = known.get(encoding)
        if rule is None:
            raise LookupError("no such codec is supported.")
        return MultibyteCodec(rule)

    return getcodec
