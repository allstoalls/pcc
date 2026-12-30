"""Mutable LLVM-IR layer for pcc's IR passes.

Upstream reference:

- ``/tmp/llvm-src/llvm-20.1.8.src/include/llvm/IR/Instructions.h`` /
  ``/tmp/llvm-src/llvm-20.1.8.src/include/llvm/IR/BasicBlock.h`` /
  ``/tmp/llvm-src/llvm-20.1.8.src/include/llvm/IR/Function.h`` define
  the mutable C++ IR graph. llvmlite's ``binding`` layer exposes
  that graph read-only; llvmlite's ``ir`` layer is construction-only.
  For passes that need to clone blocks, rewire CFG, rename SSA
  values, or rewrite function signatures (argpromotion, loop-
  distribute, loop-vectorize, simple-loop-unswitch, slp-vectorize),
  this module fills the gap.

Design:

- :class:`MutableModule` parses an LLVM-IR text module into a
  line-oriented but block-structured representation:

    Module
      header_lines:   list[str]           # pre-function lines
      functions:      list[Function]
      tail_lines:     list[str]           # post-function lines

    Function
      header_line:    str                 # the ``define ...`` line
      arg_list:       list[Argument]
      blocks:         list[BasicBlock]

    BasicBlock
      name:           str
      label_line:     str                 # ``name:`` line verbatim
      instructions:   list[Instruction]
      terminator:     Instruction | None  # last instruction if
                                          # opcode ∈ terminator set

    Instruction
      text:           str                 # full text with trailing \n
      result_name:    str | None
      opcode:         str

- Mutation primitives:

  - :meth:`MutableModule.clone_blocks`: copy a set of blocks together
    with internal def-use remapped.
  - :meth:`MutableModule.serialize`: emit back a valid IR text.

The representation is intentionally text-oriented — we do not build
a full SSA graph. The legacy pcc.ir_passes adapter provides external
LLVM verification for reference tests; this owned layer does not import it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .text_tokens import replace_local_names



# ---------------------------------------------------------------------------
# Regex toolkit
# ---------------------------------------------------------------------------


_DEFINE_HEADER_RE = re.compile(
    r"""
    ^(?P<prefix>\s*define\s+.+?\s+@)
    (?P<name>[\w.$-]+)\s*
    \((?P<args>[^)]*)\)
    (?P<trailing>[^{\n]*)
    \s*\{\s*$
    """,
    re.VERBOSE,
)

_DECLARE_RE = re.compile(r"^\s*declare\s+")
_BLOCK_LABEL_RE = re.compile(r"^\s*([\w.$-]+):\s*(?:;.*)?$")

_TERMINATORS = {
    "ret", "br", "switch", "indirectbr", "invoke",
    "unreachable", "resume", "catchret", "catchswitch",
    "cleanupret",
}


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass
class Argument:
    """One function argument: its type and SSA name."""

    ty: str
    name: str

    def serialize(self) -> str:
        # An unnamed parameter is legal IR and carries no SSA name: `...` in a
        # variadic signature, and a `define` whose body never refers to the
        # argument.  Inventing a name here rewrote `@Py_BuildValue(ptr %format,
        # ...)` as `(ptr %format, ... %anon1)`, which LLVM refuses to parse, so
        # a plain parse/serialize round trip corrupted every module holding a
        # variadic definition.
        if not self.name:
            return self.ty
        return f"{self.ty} %{self.name}"


def _ssa_name_end(text: str, start: int) -> int:
    r"""End of the ``[\w.$-]+`` run of an SSA name starting at ``start``."""
    end = start
    n = len(text)
    while end < n:
        ch = text[end]
        if ch.isalnum() or ch == "_" or ch == "." or ch == "$" or ch == "-":
            end += 1
        else:
            break
    return end


@dataclass
class Instruction:
    """A single LLVM IR instruction."""

    text: str          # full line, including leading whitespace
    result_name: str | None = None
    opcode: str = ""

    @classmethod
    def from_text(cls, text: str) -> "Instruction":
        # Hand-scanned _ASSIGN_RE / _OPCODE_RE (``\w`` is isalnum() or "_",
        # ``\s`` is isspace()).  This runs for every instruction line of every
        # text pass; a regex match per line (match object, spans, bound
        # methods) was a top allocation site of a self-hosted compile.
        n = len(text)
        start = 0
        while start < n and text[start].isspace():
            start += 1
        result = None
        word = start
        if start < n and text[start] == "%":
            name_end = _ssa_name_end(text, start + 1)
            eq = name_end
            while eq < n and text[eq].isspace():
                eq += 1
            if name_end > start + 1 and eq < n and text[eq] == "=":
                result = text[start + 1 : name_end]
                word = eq + 1
                while word < n and text[word].isspace():
                    word += 1
        word_end = word
        while word_end < n and (text[word_end].isalnum() or text[word_end] == "_"):
            word_end += 1
        return cls(text=text, result_name=result, opcode=text[word:word_end])

    def is_terminator(self) -> bool:
        return self.opcode in _TERMINATORS

    def operand_names(self) -> list[str]:
        """Return %SSA operand names referenced by this instruction.

        Skips the defined result's name so we only get true operands.
        """
        out: list[str] = []
        seen_result = False
        for name in re.findall(r"%([\w.$-]+)", self.text):
            if not seen_result and name == self.result_name:
                seen_result = True
                continue
            out.append(name)
        return out


@dataclass
class BasicBlock:
    """A basic block: header line + instructions + terminator."""

    name: str
    label_line: str            # ``name:   ; preds = ...`` (if any)
    instructions: list[Instruction] = field(default_factory=list)

    @property
    def terminator(self) -> Instruction | None:
        return self.instructions[-1] if self.instructions else None

    def serialize(self) -> str:
        return self.label_line + "".join(i.text for i in self.instructions)


@dataclass
class Function:
    """A single function: define line, args, blocks."""

    header_line: str
    name: str
    args: list[Argument] = field(default_factory=list)
    trailing: str = ""         # text between ')' and '{' (attributes etc.)
    blocks: list[BasicBlock] = field(default_factory=list)
    footer_line: str = "}\n"

    def block(self, name: str) -> BasicBlock | None:
        for b in self.blocks:
            if b.name == name:
                return b
        return None

    def defined_names(self) -> set[str]:
        out: set[str] = set()
        for arg in self.args:
            if arg.name:
                out.add(arg.name)
        for b in self.blocks:
            for inst in b.instructions:
                if inst.result_name:
                    out.add(inst.result_name)
        return out

    def serialize(self) -> str:
        arg_text = ", ".join(a.serialize() for a in self.args)
        start = self.header_line.find("(")
        end = self.header_line.find(")", start + 1)
        header = self.header_line
        if start >= 0 and end >= 0:
            header = header[:start + 1] + arg_text + header[end:]
        parts = [header]
        for b in self.blocks:
            parts.append(b.serialize())
        parts.append(self.footer_line)
        return "".join(parts)


def _terminated(text: str) -> str:
    """Keep a line-oriented chunk on its own line.

    A module whose final line carries no trailing newline -- `declare i64
    @strlen(ptr)` at end of file, which is exactly how a lazily emitted libc
    declaration lands -- was stored without one and re-emitted *before* the
    functions, gluing it to the next define:

        declare i64 @strlen(ptr)define i32 @fib(...)

    The function then no longer existed for anything downstream, so a C
    program calling `strlen` linked against an undefined `_fib` and died in
    dyld.  Terminate every chunk instead of trusting the input's last line.
    """
    if not text or text.endswith("\n"):
        return text
    return text + "\n"


@dataclass
class MutableModule:
    """Mutable representation of an LLVM-IR module."""

    header_lines: list[str] = field(default_factory=list)
    functions: list[Function] = field(default_factory=list)
    declarations: list[str] = field(default_factory=list)
    globals_: list[str] = field(default_factory=list)
    tail_lines: list[str] = field(default_factory=list)

    @classmethod
    def parse(cls, ir_text: str) -> "MutableModule":
        return _parse_module(ir_text)

    def function(self, name: str) -> Function | None:
        for fn in self.functions:
            if fn.name == name:
                return fn
        return None

    def serialize(self) -> str:
        parts = []
        parts.extend(_terminated(line) for line in self.header_lines)
        parts.extend(_terminated(line) for line in self.globals_)
        parts.extend(_terminated(line) for line in self.declarations)
        for fn in self.functions:
            parts.append(_terminated(fn.serialize()))
        parts.extend(self.tail_lines)
        return "".join(parts)

    # -------------------------------------------------------------
    # Mutation primitives
    # -------------------------------------------------------------


    def clone_blocks(
        self,
        fn: Function,
        blocks: list[BasicBlock],
        prefix: str,
    ) -> list[BasicBlock]:
        """Clone a set of blocks together.

        Intra-set references (both CFG label targets and SSA use-def)
        are remapped to the prefixed clones. References to values /
        blocks outside the set are left alone.
        """
        # Compute full renames.
        block_renames: dict[str, str] = {b.name: f"{prefix}.{b.name}" for b in blocks}
        value_renames: dict[str, str] = {}
        for b in blocks:
            for inst in b.instructions:
                if inst.result_name:
                    value_renames[inst.result_name] = f"{prefix}.{inst.result_name}"

        replacements = {old: "%" + new for old, new in value_renames.items()}
        for old, new in block_renames.items():
            replacements[old] = "%" + new
        cloned: list[BasicBlock] = []
        for b in blocks:
            new_insts: list[Instruction] = []
            for inst in b.instructions:
                new_text = replace_local_names(inst.text, replacements)
                new_inst = Instruction(
                    text=new_text,
                    result_name=(
                        value_renames.get(inst.result_name)
                        if inst.result_name else None
                    ),
                    opcode=inst.opcode,
                )
                new_insts.append(new_inst)
            new_label = f"{block_renames[b.name]}:\n"
            cloned.append(BasicBlock(
                name=block_renames[b.name],
                label_line=new_label,
                instructions=new_insts,
            ))
        return cloned


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------


def _parse_module(ir_text: str) -> MutableModule:
    module = MutableModule()
    lines = ir_text.splitlines(keepends=True)
    i = 0
    n = len(lines)

    # Header: everything before the first define / declare / @.
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("define "):
            break
        if _DECLARE_RE.match(line):
            module.declarations.append(line)
            i += 1
            continue
        if stripped.startswith("@"):
            module.globals_.append(line)
            i += 1
            continue
        module.header_lines.append(line)
        i += 1

    # Functions.
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("define "):
            fn, consumed = _parse_function(lines, i)
            module.functions.append(fn)
            i += consumed
            continue
        if _DECLARE_RE.match(line):
            module.declarations.append(line)
            i += 1
            continue
        if stripped.startswith("@"):
            module.globals_.append(line)
            i += 1
            continue
        if not stripped:
            module.tail_lines.append(line)
            i += 1
            continue
        module.tail_lines.append(line)
        i += 1

    return module


def _parse_function(lines: list[str], start: int) -> tuple[Function, int]:
    """Parse one function starting at ``lines[start]``.

    Returns (function, lines_consumed).
    """
    header_line = lines[start]
    m = _DEFINE_HEADER_RE.match(header_line.rstrip("\n"))
    if not m:
        # Attempt a looser match — the header may span multiple lines.
        # For now treat the one-line form as the only supported case.
        raise ValueError(f"unrecognized define line: {header_line!r}")
    name = m.group("name")
    arg_text = m.group("args")
    trailing = m.group("trailing") or ""
    args: list[Argument] = []
    if arg_text.strip():
        for piece in _split_args(arg_text):
            piece = piece.strip()
            if not piece:
                continue
            # Normalize: find last `%name` as arg name, rest as type.
            mm = re.match(r"(.+?)\s+%([\w.$-]+)\s*$", piece)
            if mm:
                args.append(Argument(ty=mm.group(1).strip(), name=mm.group(2)))
            else:
                # Unnamed argument (`...`, or a type with no `%name`): keep it
                # verbatim so serialization reproduces the signature.
                args.append(Argument(ty=piece, name=""))
    fn = Function(
        header_line=header_line,
        name=name,
        args=args,
        trailing=trailing,
    )

    i = start + 1
    current_block: BasicBlock | None = None
    # Entry block is implicit: first instructions before any label.
    current_block = BasicBlock(name="entry", label_line="entry:\n", instructions=[])
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped == "}":
            fn.footer_line = line
            i += 1
            break
        lm = _BLOCK_LABEL_RE.match(stripped)
        if lm:
            if current_block is not None and (
                current_block.instructions or current_block.name != "entry"
            ):
                fn.blocks.append(current_block)
            elif current_block is not None and current_block.name == "entry" \
                and not current_block.instructions:
                # Empty synthetic entry placeholder. LLVM functions may
                # legally start with any block label, not only "entry".
                pass
            current_block = BasicBlock(
                name=lm.group(1),
                label_line=line,
                instructions=[],
            )
            i += 1
            continue
        if current_block is not None and stripped:
            current_block.instructions.append(Instruction.from_text(line))
        elif current_block is not None:
            # Blank line inside a block — preserve as part of the last
            # instruction's trailing whitespace.
            if current_block.instructions:
                current_block.instructions[-1].text += line
            else:
                current_block.label_line += line
        i += 1
    if current_block is not None and (
        current_block.instructions or not fn.blocks
    ):
        fn.blocks.append(current_block)

    return fn, i - start


def _split_args(arg_text: str) -> list[str]:
    """Split a function argument list respecting parens / brackets."""
    out: list[str] = []
    depth = 0
    current: list[str] = []
    for ch in arg_text:
        if ch in "({<[":
            depth += 1
        elif ch in ")}>]":
            depth -= 1
        if ch == "," and depth == 0:
            out.append("".join(current))
            current = []
            continue
        current.append(ch)
    if current:
        out.append("".join(current))
    return out
