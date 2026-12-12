"""Private conservative necessary-window history over validated live event IDs.

A set bit means a pass might match; only absence can skip a pass. Deletions
never clear bits. Selected rewrites report dirty coordinates in their *final
output* so newly adjacent instructions, including cross-boundary windows, are
reconsidered without scanning unchanged runs.
"""
from .self_backend_aarch64_semantics import semantic_opcode_id
from .self_backend_value_arena import CompilerIntArena

ZERO_TEST = 1
CSET_BRANCH = 2
SIGN_LOAD = 4
TLV_CALL = 8
_ALL = 15

_MOVZ = semantic_opcode_id("movz")
_CBZ = semantic_opcode_id("cbz")
_CBNZ = semantic_opcode_id("cbnz")
_CMP = semantic_opcode_id("cmp")
_FCMP = semantic_opcode_id("fcmp")
_CSET = semantic_opcode_id("cset")
_STURB = semantic_opcode_id("sturb")
_LDR = semantic_opcode_id("ldr")
_LDUR = semantic_opcode_id("ldur")
_SXTW = semantic_opcode_id("sxtw")
_ADRP = semantic_opcode_id("adrp")
_ADD = semantic_opcode_id("add")
_BLR = semantic_opcode_id("blr")


class NecessaryWindowMask:
    def __init__(self) -> None:
        self.valid: bool = True
        self.ready: bool = False
        self.possible: int = 0
        self.prior1: int = -1
        self.prior2: int = -1
        self.prior3: int = -1
        self.dirty: list[int] = []

    def revoke(self) -> None:
        self.valid = False
        self.ready = False
        self.possible = _ALL
        self.dirty.clear()

    def absent(self, bit: int) -> bool:
        return self.valid and self.ready and self.possible & bit == 0

    def observe_initial(self, code: int) -> None:
        if not self.valid:
            return
        self.observe(code)

    def observe(self, code: int) -> None:
        a: int = self.prior1
        b: int = self.prior2
        c: int = self.prior3
        if code == _CBZ or code == _CBNZ:
            if a == _MOVZ:
                self.possible |= ZERO_TEST
            if a == _STURB and b == _CSET and (c == _CMP or c == _FCMP):
                self.possible |= CSET_BRANCH
        elif code == _SXTW and (a == _LDR or a == _LDUR):
            self.possible |= SIGN_LOAD
        elif code == _BLR and a == _LDR and b == _ADD and c == _ADRP:
            self.possible |= TLV_CALL
        self.prior3 = b
        self.prior2 = a
        self.prior1 = code

    def finish_initial(self) -> None:
        if self.valid:
            self.ready = True

    def observe_host_initial(self, sequence: bytes) -> None:
        # Existing host opcode projection is a complete live sequence.
        # C-level bytes.find avoids a second Python record traversal.
        if not self.valid or self.ready:
            return
        if sequence.find(bytes((_MOVZ, _CBZ))) >= 0 or sequence.find(bytes((_MOVZ, _CBNZ))) >= 0:
            self.possible |= ZERO_TEST
        if (sequence.find(bytes((_CMP, _CSET, _STURB, _CBZ))) >= 0
                or sequence.find(bytes((_CMP, _CSET, _STURB, _CBNZ))) >= 0
                or sequence.find(bytes((_FCMP, _CSET, _STURB, _CBZ))) >= 0
                or sequence.find(bytes((_FCMP, _CSET, _STURB, _CBNZ))) >= 0):
            self.possible |= CSET_BRANCH
        if sequence.find(bytes((_LDR, _SXTW))) >= 0 or sequence.find(bytes((_LDUR, _SXTW))) >= 0:
            self.possible |= SIGN_LOAD
        if sequence.find(bytes((_ADRP, _ADD, _LDR, _BLR))) >= 0:
            self.possible |= TLV_CALL
        self.finish_initial()

    def note_edit(self, start: int, end: int) -> None:
        if not self.valid or not self.ready or self.possible == _ALL:
            return
        if start < 0 or end < start:
            self.revoke()
            return
        self.dirty.append(start)
        self.dirty.append(end)

    def finish_edits(self, ids: CompilerIntArena, headers: CompilerIntArena) -> None:
        if self.valid and self.ready:
            n: int = len(ids)
            index: int = 0
            while index < len(self.dirty) and self.possible != _ALL:
                # A previous selected mode9 tail can later be truncated. The
                # surviving endpoint is still covered after clamping.
                start: int = max(0, min(n, self.dirty[index]) - 3)
                stop: int = min(n, self.dirty[index + 1] + 3)
                self.prior1 = -1
                self.prior2 = -1
                self.prior3 = -1
                while start < stop:
                    rid: int = ids.get_unchecked(start)
                    if rid < 0 or rid >= len(headers) // 4:
                        self.revoke()
                        return
                    self.observe(headers.get_unchecked(rid * 4))
                    start += 1
                index += 2
        self.dirty.clear()
