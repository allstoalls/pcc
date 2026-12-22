"""The builtins ``eval`` and ``exec`` of a compiled program.

A native program holds no bytecode interpreter. Source text that only exists at
run time is parsed here with pcc's own Python parser and interpreted by walking
the parser's tree. Compiled extensions can use the same parser and retain
the analyzed tree across calls to PyEval_EvalCode.

The compile, eval and exec wrappers call ``run_compile``, ``run_eval`` and
``run_exec`` with the builtins' arguments. ``run_source_file``
runs a module's source file for a source loader's ``exec_module``. Names resolve as in
CPython: the source is module-level code, whose names are looked up in
``locals``, then ``globals``, then ``__builtins__``; a function, lambda or
generator expression in it sees only ``globals`` and its enclosing functions.

Not supported, each with a NotImplementedError before any of the source runs:
generator and async functions, type parameters and ``type`` statements. A call
of ``super`` raises one when it runs. Annotations are accepted and dropped.
The compiled representation carries source metadata and no bytecode.
For direct calls without explicit namespaces the compiler supplies the
module dictionary and, in an optimized function, a fresh locals snapshot.
An indirect eval without a caller namespace can still evaluate closed
expressions. Name access and nested scopes need the caller's real namespace.
"""

from __future__ import annotations

import importlib
import operator
import os
import sys

from pcc.frontends.python.py_lex import LexError
from pcc.frontends.python.py_parse import (
    ParseError, Parser, _Assert, _Assign, _Attr, _AugAssign, _Await, _BinOp,
    _Bool, _BoolOp, _Break, _Bytes, _Call, _ClassDef, _Comp, _Compare,
    _ComplexNum, _Continue, _Del, _Dict, _Expr, _For, _FString,
    _FStringFormat, _FStringText, _FuncDef, _Global, _If, _Import,
    _ImportFrom, _Lambda, _List, _Name, _None, _Nonlocal, _Num, _Pass, _Raise,
    _Return, _Set, _Slice, _Starred, _Str, _Subscript, _Ternary, _Try, _Tuple,
    _TypeAlias, _UnaryOp, _While, _With, _Yield,
)
from pcc.frontends.python.string_escapes import decode_escapes

_FILENAME = "<string>"


# ------------------------------------------------------------------ source


def _error_details(text, line, column, filename):
    """The second argument of a SyntaxError: file, line, 1-based column, text."""
    lines = text.split("\n")
    shown = lines[line - 1] if 0 < line <= len(lines) else ""
    return (filename, line, column, shown, line, column)


def _syntax_error(message, text, line, column, filename):
    return SyntaxError(message, _error_details(text, line, column, filename))


def _indentation_error(message, text, line, column, filename):
    return IndentationError(message, _error_details(text, line, column, filename))


def _source_text(source, name):
    if isinstance(source, str):
        text = source
    elif isinstance(source, (bytes, bytearray, memoryview)):
        text = _decode_source(bytes(source))
    elif name == "compile":
        raise TypeError("compile() arg 1 must be a string, bytes or AST object")
    else:
        raise TypeError(name + "() arg 1 must be a string, bytes or code object")
    if "\0" in text:
        raise SyntaxError("source code string cannot contain null bytes")
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text


_CLOSERS = {")": "(", "]": "[", "}": "{"}


def _bracket_failure(tokens, text, filename):
    """The SyntaxError for an unmatched bracket of ``tokens``, or None."""
    opened = []
    for token in tokens:
        if token.kind != "OP":
            continue
        if token.text == "(" or token.text == "[" or token.text == "{":
            opened.append(token)
        elif token.text in _CLOSERS:
            if not opened:
                return _syntax_error(
                    "unmatched '" + token.text + "'", text, token.line, token.col, filename)
            opener = opened.pop()
            if opener.text != _CLOSERS[token.text]:
                message = ("closing parenthesis '" + token.text + "' does not match "
                           "opening parenthesis '" + opener.text + "'")
                if opener.line != token.line:
                    message += " on line " + str(opener.line)
                return _syntax_error(message, text, token.line, token.col, filename)
    if opened:
        opener = opened[-1]
        return _syntax_error(
            "'" + opener.text + "' was never closed", text, opener.line, opener.col, filename)
    return None


def _lexer_failure(message, text, filename):
    # The lexer's messages start with "<file>:<line>:".
    line = 1
    fields = message.split(":")
    if len(fields) > 1 and fields[1].isdigit():
        line = int(fields[1])
    if "inconsistent indentation" in message:
        return _indentation_error(
            "unindent does not match any outer indentation level", text, line, 1, filename)
    if "unterminated triple-quoted" in message:
        return _syntax_error("unterminated triple-quoted string literal (detected at line "
                             + str(line) + ")", text, line, 1, filename)
    if "unterminated string" in message:
        return _syntax_error("unterminated string literal (detected at line "
                             + str(line) + ")", text, line, 1, filename)
    return _syntax_error("invalid syntax", text, line, 1, filename)


def _parser_failure(message, parser, text, filename):
    failure = _bracket_failure(parser.tokens, text, filename)
    if failure is not None:
        return failure
    token = parser._peek()
    if token.kind == "INDENT":
        return _indentation_error("unexpected indent", text, token.line, token.col, filename)
    if "expected INDENT" in message:
        return _indentation_error(
            "expected an indented block", text, token.line, token.col, filename)
    duplicate = message.find("duplicate parameter '")
    if duplicate >= 0:
        # The parser's messages start with "<file>:<line>:".
        fields = message[:duplicate].split(":")
        line = token.line
        if len(fields) > 1 and fields[1].isdigit():
            line = int(fields[1])
        return _syntax_error(
            message[duplicate:] + " in function definition", text, line, 1, filename)
    return _syntax_error("invalid syntax", text, token.line, token.col, filename)


def _expression_tree(parser, text, filename):
    """The expression list that is all of ``text``."""
    parser._skip_newlines()
    first = parser._peek()
    if first.kind == "EOF":
        raise _syntax_error("invalid syntax", text, 0, 0, filename)
    item = parser._parse_list_item()
    token = parser._peek()
    if token.kind == "OP" and token.text == ",":
        items = [item]
        while parser._accept("OP", ",") is not None:
            token = parser._peek()
            if token.kind == "NEWLINE" or token.kind == "EOF":
                break
            items.append(parser._parse_list_item())
        item = _Tuple(elems=items, line=first.line)
    elif type(item) is _Starred or first.text == "yield" or (
            type(item) is _Assign and first.kind == "NAME"):
        raise _syntax_error("invalid syntax", text, first.line, first.col, filename)
    parser._skip_newlines()
    token = parser._peek()
    if token.kind != "EOF":
        failure = _bracket_failure(parser.tokens, text, filename)
        if failure is None:
            failure = _syntax_error("invalid syntax", text, token.line, token.col, filename)
        raise failure
    return item


def _parsed(text, expression, filename=_FILENAME):
    parser = None
    failure = None
    try:
        parser = Parser(text, _FILENAME)
        if expression:
            return _expression_tree(parser, text, filename)
        return parser.parse_module().body
    except (ParseError, LexError) as error:
        if parser is None:
            failure = _lexer_failure(str(error), text, filename)
        else:
            failure = _parser_failure(str(error), parser, text, filename)
    raise failure


# ---------------------------------------------------------------- analysis


class _Names:
    """The names of one block: the module-level source, a function or lambda, a
    class body or a comprehension."""

    def __init__(self, kind, owner):
        self.kind = kind
        self.owner = owner  # the _Names of the enclosing block
        self.bound = set()
        self.used = set()
        self.globals = set()
        self.nonlocals = set()
        self.parameters = set()
        self.qualname = ""
        # The class whose body this block is in: it mangles private names.
        self.class_name = "" if owner is None else owner.class_name
        self.loops = 0
        self.local_names = None

    def locals(self):
        """The names a call of this function binds. Complete, and so only
        asked for, once the whole source is analysed."""
        if self.local_names is None:
            self.local_names = self.bound - self.globals - self.nonlocals
        return self.local_names


def _mangled(class_name, name):
    """``name`` in the body of a class (Language Reference 6.2.1)."""
    if not class_name or not name.startswith("__") or name.endswith("__"):
        return name
    owner = class_name.lstrip("_")
    if not owner or "." in name:
        return name
    return "_" + owner + name


_TARGET_NOUNS = {
    _Tuple: "tuple", _List: "list", _None: "None", _Starred: "starred",
    _Num: "literal", _ComplexNum: "literal", _Str: "literal", _Bytes: "literal",
    _Call: "function call", _BinOp: "expression", _UnaryOp: "expression",
    _BoolOp: "expression", _Compare: "comparison",
    _Ternary: "conditional expression", _Lambda: "lambda",
    _Dict: "dict literal", _Set: "set display",
    _FString: "f-string expression", _Await: "await expression",
    _Yield: "yield expression",
}
_COMPREHENSION_NOUNS = {
    "list": "list comprehension", "set": "set comprehension",
    "dict": "dict comprehension", "gen": "generator expression",
}


class _Analysis:
    """Checks a parsed tree and collects its blocks before any of it runs.

    Private names are mangled in the tree. ``blocks`` and ``constants`` are
    keyed by the ``id`` of a node, so the tree must outlive them.
    """

    def __init__(self, text, filename=_FILENAME):
        self.filename = filename
        self.text = text
        self.blocks = {}
        self.constants = {}
        self.unresolved = []
        self.has_dispatch = False

    def fail(self, node, message):
        line = getattr(node, "line", 1)
        column = getattr(node, "col", 0) + 1
        raise _syntax_error(message, self.text, line, column, self.filename)

    def unsupported(self, what):
        raise NotImplementedError(
            "eval() and exec() do not support " + what + " yet")

    # ------------------------------------------------------- statements

    def block(self, body, names):
        for statement in body:
            self.statement(statement, names)

    def statement(self, node, names):
        kind = type(node)
        if kind is _Expr:
            self.expression(node.expr, names)
        elif kind is _Assign:
            self.assignment(node, names)
        elif kind is _AugAssign:
            target = node.target
            shape = type(target)
            if (shape not in (_Name, _Attr, _Subscript)
                    or (shape is _Name and target.ident == "...")):
                if shape is _Comp:
                    noun = _COMPREHENSION_NOUNS[target.kind]
                elif shape is _Bool:
                    noun = "True" if target.value else "False"
                elif shape is _Name:
                    noun = "ellipsis"
                else:
                    noun = _TARGET_NOUNS.get(shape, "expression")
                self.fail(target, "'" + noun + "' is an illegal expression for augmented assignment")
            self.target(node.target, names, "assign to", False)
            self.expression(node.value, names)
        elif kind is _If:
            self.expression(node.cond, names)
            self.block(node.body, names)
            self.block(node.else_body, names)
        elif kind is _For:
            if node.is_async:
                self.unsupported("async code")
            self.expression(node.iter, names)
            self.target(node.target, names, "assign to", False)
            self.loop(node.body, names)
            self.block(node.else_body, names)
        elif kind is _While:
            self.expression(node.cond, names)
            self.loop(node.body, names)
            self.block(node.else_body, names)
        elif kind is _Return:
            if names.kind != "function":
                self.fail(node, "'return' outside function")
            self.expression(node.value, names)
        elif kind is _FuncDef:
            self.function(node, names)
        elif kind is _ClassDef:
            self.class_body(node, names)
        elif kind is _Import or kind is _ImportFrom:
            self.imports(node, names)
        elif kind is _Try:
            self.try_statement(node, names)
        elif kind is _With:
            if node.is_async:
                self.unsupported("async code")
            for index in range(len(node.items)):
                context, alias = node.items[index]
                self.expression(context, names)
                if type(alias) is _Attr:
                    self.target(alias, names, "assign to", False)
                elif alias is not None:
                    alias = _mangled(names.class_name, alias)
                    node.items[index] = (context, alias)
                    names.bound.add(alias)
            self.block(node.body, names)
        elif kind is _Raise:
            self.expression(node.exc, names)
            self.expression(node.cause, names)
        elif kind is _Assert:
            self.expression(node.test, names)
            self.expression(node.msg, names)
        elif kind is _Del:
            for target in node.targets:
                self.target(target, names, "delete", False)
        elif kind is _Break:
            if names.loops == 0:
                self.fail(node, "'break' outside loop")
        elif kind is _Continue:
            if names.loops == 0:
                self.fail(node, "'continue' not properly in loop")
        elif kind is _Global or kind is _Nonlocal:
            self.declaration(node, names)
        elif kind is _TypeAlias:
            self.unsupported("type statements")
        elif kind is not _Pass:
            self.unsupported("the statement " + kind.__name__)

    def loop(self, body, names):
        names.loops += 1
        self.block(body, names)
        names.loops -= 1

    def try_statement(self, node, names):
        self.block(node.body, names)
        for index in range(len(node.handlers)):
            exception_type, alias, body = node.handlers[index]
            if exception_type is None and index + 1 < len(node.handlers):
                self.fail(node, "default 'except:' must be last")
            self.expression(exception_type, names)
            if alias is not None:
                alias = _mangled(names.class_name, alias)
                node.handlers[index] = (exception_type, alias, body)
                names.bound.add(alias)
            self.block(body, names)
        self.block(node.else_body, names)
        self.block(node.finally_body, names)

    def assignment(self, node, names):
        if node.annotation is not None:
            if type(node.target) not in (_Name, _Attr, _Subscript):
                self.fail(node, "illegal target for annotation")
            self.target(node.target, names, "assign to", False)
            if node.has_value:
                self.expression(node.value, names)
            return
        parts = _assignment_parts(node)
        self.expression(parts[-1], names)
        for target in parts[:-1]:
            self.target(target, names, "assign to", True)

    def target(self, node, names, action, suggest):
        """Check what ``action`` ("assign to" or "delete") is applied to, and
        record the names it binds. ``suggest`` is for the target of ``=``."""
        kind = type(node)
        if kind is _Name:
            if node.ident == "...":
                self.fail(node, "cannot " + action + " ellipsis")
            if node.ident == "__debug__":
                self.fail(node, "cannot " + action + " __debug__")
            node.ident = _mangled(names.class_name, node.ident)
            names.bound.add(node.ident)
        elif kind is _Attr:
            self.expression(node.obj, names)
            node.name = _mangled(names.class_name, node.name)
        elif kind is _Subscript:
            self.expression(node.obj, names)
            self.expression(node.idx, names)
        elif kind is _Tuple or kind is _List:
            starred = 0
            for item in node.elems:
                if type(item) is _Starred and action != "delete":
                    starred += 1
                    item = item.value
                self.target(item, names, action, False)
            if starred > 1:
                self.fail(node, "multiple starred expressions in assignment")
        elif kind is _Starred:
            if action == "delete":
                self.fail(node, "cannot delete starred")
            self.fail(node, "starred assignment target must be in a list or tuple")
        elif kind is _None:
            self.fail(node, "cannot " + action + " None")
        elif kind is _Bool:
            self.fail(node, "cannot " + action + (" True" if node.value else " False"))
        else:
            if kind is _Comp:
                noun = _COMPREHENSION_NOUNS[node.kind]
            else:
                noun = _TARGET_NOUNS.get(kind, "expression")
            message = "cannot " + action + " " + noun
            if suggest and kind is not _Compare:
                message += " here. Maybe you meant '==' instead of '='?"
            self.fail(node, message)

    def declaration(self, node, names):
        is_global = type(node) is _Global
        word = "global" if is_global else "nonlocal"
        if not is_global and names.kind == "module":
            self.fail(node, "nonlocal declaration not allowed at module level")
        for index in range(len(node.names)):
            name = _mangled(names.class_name, node.names[index])
            if name in names.parameters:
                self.fail(node, "name '" + name + "' is parameter and " + word)
            if name in names.used:
                self.fail(node, "name '" + name + "' is used prior to " + word
                          + " declaration")
            if name in names.bound:
                self.fail(node, "name '" + name + "' is assigned to before " + word
                          + " declaration")
            if is_global:
                names.globals.add(name)
            else:
                names.nonlocals.add(name)
                self.unresolved.append((node, names, name))

    def imports(self, node, names):
        if type(node) is _Import:
            for module_name, alias in node.names:
                bound = alias if alias is not None else module_name.split(".")[0]
                names.bound.add(_mangled(names.class_name, bound))
            return
        for name, alias in node.names:
            if name != "*":
                names.bound.add(_mangled(names.class_name, alias or name))
            elif names.kind != "module":
                self.fail(node, "import * only allowed at module level")

    def qualified(self, names, name):
        if names.kind == "comprehension":
            names = names.owner
        if names.kind == "module" or name in names.globals:
            return name
        if names.kind == "class":
            return names.qualname + "." + name
        return names.qualname + ".<locals>." + name

    def function(self, node, names):
        if node.is_async:
            self.unsupported("async code")
        if node.type_params:
            self.unsupported("type parameters")
        for decorator in node.decorators or ():
            self.expression(decorator, names)
        inner = self.parameters(node, names, node.name)
        node.name = _mangled(names.class_name, node.name)
        names.bound.add(node.name)
        self.block(node.body, inner)

    def parameters(self, node, names, name):
        """The block of function or lambda ``node``, with its parameters."""
        inner = _Names("function", names)
        inner.qualname = self.qualified(names, name)
        self.blocks[id(node)] = inner
        optional = False
        for index in range(len(node.params)):
            kind, parameter, annotation, default = node.params[index]
            self.expression(default, names)
            if not parameter:
                continue
            parameter = _mangled(inner.class_name, parameter)
            node.params[index] = (kind, parameter, annotation, default)
            if parameter in inner.parameters:
                self.fail(node, "duplicate parameter '" + parameter
                          + "' in function definition")
            if kind == "pos" or kind == "pos_only":
                if default is not None:
                    optional = True
                elif optional:
                    self.fail(node, "parameter without a default follows parameter "
                              "with a default")
            inner.parameters.add(parameter)
            inner.bound.add(parameter)
        return inner

    def class_body(self, node, names):
        if node.type_params:
            self.unsupported("type parameters")
        for decorator in node.decorators or ():
            self.expression(decorator, names)
        self.arguments(node, node.bases, names)
        inner = _Names("class", names)
        inner.class_name = node.name
        inner.qualname = self.qualified(names, node.name)
        self.blocks[id(node)] = inner
        node.name = _mangled(names.class_name, node.name)
        names.bound.add(node.name)
        self.block(node.body, inner)

    def finish(self):
        """Check the nonlocal names, now that every block is complete."""
        for node, names, name in self.unresolved:
            outer = names.owner
            while outer is not None:
                if outer.kind == "function" and name in outer.locals():
                    break
                outer = outer.owner
            if outer is None:
                self.fail(node, "no binding for nonlocal '" + name + "' found")

    # ------------------------------------------------------ expressions

    def expression(self, node, names):
        if node is None:
            return
        kind = type(node)
        if kind is _Name:
            node.ident = _mangled(names.class_name, node.ident)
            names.used.add(node.ident)
        elif kind is _Str or kind is _Bytes or kind is _Num or kind is _ComplexNum:
            self.constants[id(node)] = self.constant(node)
        elif kind is _Attr:
            self.has_dispatch = True
            self.expression(node.obj, names)
            node.name = _mangled(names.class_name, node.name)
        elif kind is _Call:
            self.has_dispatch = True
            self.expression(node.func, names)
            self.arguments(node, node.args, names)
        elif kind is _BinOp or kind is _Compare:
            self.expression(node.lhs, names)
            self.expression(node.rhs, names)
        elif kind is _BoolOp:
            previous = None
            for value in node.values:
                if previous is not None and _continues_chain(previous, value):
                    self.expression(value.rhs, names)
                else:
                    self.expression(value, names)
                previous = value
        elif kind is _UnaryOp:
            self.expression(node.operand, names)
        elif kind is _Subscript:
            self.expression(node.obj, names)
            self.expression(node.idx, names)
        elif kind is _Slice:
            self.expression(node.lo, names)
            self.expression(node.hi, names)
            self.expression(node.step, names)
        elif kind is _Tuple or kind is _List or kind is _Set:
            for item in node.elems:
                if type(item) is _Starred:
                    self.expression(item.value, names)
                else:
                    self.expression(item, names)
        elif kind is _Dict:
            for index in range(len(node.keys)):
                self.expression(node.keys[index], names)
                self.expression(node.values[index], names)
        elif kind is _Ternary:
            self.expression(node.cond, names)
            self.expression(node.then_expr, names)
            self.expression(node.else_expr, names)
        elif kind is _FString:
            for part in node.parts:
                if type(part) is _FStringText:
                    self.constants[id(part)] = (
                        part.text if part.is_raw else decode_escapes(part.text))
                else:
                    self.expression(part, names)
        elif kind is _FStringFormat:
            self.formatted_field(node, names)
        elif kind is _Lambda:
            inner = self.parameters(node, names, "<lambda>")
            self.expression(node.body, inner)
        elif kind is _Comp:
            self.comprehension(node, names)
        elif kind is _Assign:
            self.named_expression(node, names)
        elif kind is _Starred:
            self.fail(node, "can't use starred expression here")
        elif kind is _Yield:
            if names.kind != "function":
                self.fail(node, "'yield' outside function")
            self.unsupported("generator functions")
        elif kind is _Await:
            if names.kind != "function":
                self.fail(node, "'await' outside function")
            self.unsupported("async code")
        elif kind is not _None and kind is not _Bool:
            self.unsupported("the expression " + kind.__name__)

    def constant(self, node):
        kind = type(node)
        if kind is _Num:
            text = node.text
            if not node.is_int:
                return float(text)
            if len(text) > 1 and text[0] == "0" and text.isdigit():
                if text.strip("0"):
                    self.fail(node, "leading zeros in decimal integer literals are "
                              "not permitted; use an 0o prefix for octal integers")
                return 0
            return int(text, 0)
        if kind is _ComplexNum:
            return complex(0.0, float(node.text))
        pieces = []
        for body, is_raw in node.parts:
            pieces.append(body if is_raw else decode_escapes(body, kind is _Bytes))
        text = "".join(pieces)
        if kind is _Bytes:
            return text.encode("latin-1")
        return text

    def named_expression(self, node, names):
        self.expression(node.value, names)
        target = node.target
        target.ident = _mangled(names.class_name, target.ident)
        owner = names
        while owner.kind == "comprehension":
            if target.ident in owner.bound:
                self.fail(node, "assignment expression cannot rebind comprehension "
                          "iteration variable '" + target.ident + "'")
            owner = owner.owner
        if owner is not names and owner.kind == "class":
            self.fail(node, "assignment expression within a comprehension cannot be "
                      "used in a class body")
        owner.bound.add(target.ident)
        if owner is not names and owner.kind == "module":
            # The compiler makes such a name global in the whole block.
            owner.globals.add(target.ident)

    def arguments(self, node, arguments, names):
        keywords = set()
        unpacked = False
        for argument in arguments:
            if type(argument) is tuple:
                name = argument[1]
                if name in keywords:
                    self.fail(node, "keyword argument repeated: " + name)
                keywords.add(name)
                self.expression(argument[2], names)
            elif type(argument) is _Starred:
                if argument.is_kw:
                    unpacked = True
                elif unpacked:
                    self.fail(argument, "iterable argument unpacking follows keyword "
                              "argument unpacking")
                self.expression(argument.value, names)
            else:
                if unpacked:
                    self.fail(node, "positional argument follows keyword argument "
                              "unpacking")
                if keywords:
                    self.fail(node, "positional argument follows keyword argument")
                self.expression(argument, names)

    def comprehension(self, node, names):
        inner = _Names("comprehension", names)
        self.blocks[id(node)] = inner
        for index in range(len(node.generators)):
            target, iterable, conditions = node.generators[index]
            self.expression(iterable, names if index == 0 else inner)
            self.target(target, inner, "assign to", False)
            for condition in conditions:
                self.expression(condition, inner)
        if node.kind == "dict":
            self.expression(node.elt[0], inner)
            self.expression(node.elt[1], inner)
        else:
            self.expression(node.elt, inner)
        for name in inner.used:
            if name not in inner.bound:
                names.used.add(name)

    def formatted_field(self, node, names):
        self.expression(node.expr, names)
        if not node.spec or ("{" not in node.spec and "}" not in node.spec):
            return
        # A nested replacement field: the specification is a formatted string.
        parts = None
        try:
            parts = Parser("", _FILENAME)._parse_fstring_parts(
                "f'''" + node.spec + "'''", node.line)
        except (ParseError, LexError):
            parts = None
        if parts is None:
            self.fail(node, "f-string: invalid syntax")
        node.spec = _FString(parts, node.line)
        self.expression(node.spec, names)


def _assignment_parts(node):
    """The targets and then the value of ``a = b = value``, in source order."""
    if type(node) is not _Assign or node.annotation is not None:
        return [node]
    return _assignment_parts(node.target) + _assignment_parts(node.value)


def _continues_chain(previous, value):
    """Whether two ``and`` operands are neighbours in one comparison chain. The
    parser gives ``a < b < c`` as ``a < b and b < c`` with one node for ``b``,
    which is evaluated once."""
    return (type(previous) is _Compare and type(value) is _Compare
            and value.lhs is previous.rhs)


# ------------------------------------------------------------------ scopes


def _not_defined(name):
    return NameError("name '" + name + "' is not defined")


def _unbound_local(name):
    return UnboundLocalError("cannot access local variable '" + name
                             + "' where it is not associated with a value")


def _unbound_free(name):
    return NameError("cannot access free variable '" + name
                     + "' where it is not associated with a value in enclosing scope")


class _ModuleScope:
    """Module-level code over the dictionaries given to eval or exec."""

    kind = "module"

    def __init__(self, names, global_names, local_names):
        self.names = names
        self.global_names = global_names
        self.local_names = local_names
        self.module = self
        self.parent = None

    def load(self, name):
        if self.local_names is not self.global_names and name not in self.names.globals:
            try:
                return self.local_names[name]
            except KeyError:
                pass
        return self.load_global(name)

    def load_free(self, name):
        """``name`` as a function or class defined in this block sees it."""
        return self.load_global(name)

    def load_global(self, name):
        try:
            return self.global_names[name]
        except KeyError:
            pass
        builtins = self.global_names.get("__builtins__", _BUILTINS)
        if isinstance(builtins, dict):
            try:
                return builtins[name]
            except KeyError:
                pass
        elif builtins is not None and hasattr(builtins, name):
            return getattr(builtins, name)
        raise _not_defined(name)

    def store(self, name, value):
        if name in self.names.globals:
            self.global_names[name] = value
        else:
            self.local_names[name] = value

    def store_global(self, name, value):
        self.global_names[name] = value

    def delete(self, name):
        if name in self.names.globals:
            self.delete_global(name)
            return
        try:
            del self.local_names[name]
        except KeyError:
            raise _not_defined(name) from None

    def delete_global(self, name):
        try:
            del self.global_names[name]
        except KeyError:
            raise _not_defined(name) from None

    def snapshot(self):
        return self.local_names


class _FunctionScope:
    """One call of an interpreted function or lambda."""

    kind = "function"

    def __init__(self, names, parent):
        self.names = names
        self.parent = parent
        self.module = parent.module
        self.values = {}
        self.local_names = names.locals()

    def load(self, name):
        if name in self.local_names:
            if name in self.values:
                return self.values[name]
            raise _unbound_local(name)
        if name in self.names.globals:
            return self.module.load_global(name)
        return self.parent.load_free(name)

    def load_free(self, name):
        if name in self.local_names:
            if name in self.values:
                return self.values[name]
            raise _unbound_free(name)
        if name in self.names.globals:
            return self.module.load_global(name)
        return self.parent.load_free(name)

    def binder(self, name):
        """The enclosing function scope that binds ``name``, or None."""
        scope = self.parent
        while scope is not None:
            if scope.kind == "function" and name in scope.local_names:
                return scope
            scope = scope.parent
        return None

    def store(self, name, value):
        if name in self.names.globals:
            self.module.store_global(name, value)
        elif name in self.names.nonlocals:
            self.binder(name).values[name] = value
        else:
            self.values[name] = value

    def delete(self, name):
        if name in self.names.globals:
            self.module.delete_global(name)
        elif name in self.names.nonlocals:
            values = self.binder(name).values
            if name not in values:
                raise _unbound_free(name)
            del values[name]
        elif name in self.values:
            del self.values[name]
        else:
            raise _unbound_local(name)

    def snapshot(self):
        out = {}
        for name in self.values:
            out[name] = self.values[name]
        for name in self.names.used:
            if name in self.local_names or name in self.names.globals:
                continue
            scope = self.binder(name)
            if scope is not None and name in scope.values:
                out[name] = scope.values[name]
        return out


class _ClassScope:
    """The namespace that a class body fills."""

    kind = "class"

    def __init__(self, names, parent, namespace):
        self.names = names
        self.parent = parent
        self.module = parent.module
        self.namespace = namespace
        # The class, once it exists: __class__ in its methods.
        self.created = None

    def load(self, name):
        if name in self.names.globals:
            return self.module.load_global(name)
        if name not in self.names.nonlocals:
            try:
                return self.namespace[name]
            except KeyError:
                pass
        return self.parent.load_free(name)

    def load_free(self, name):
        if name == "__class__" and self.created is not None:
            return self.created
        return self.parent.load_free(name)

    def store(self, name, value):
        if name in self.names.globals:
            self.module.store_global(name, value)
        else:
            self.namespace[name] = value

    def delete(self, name):
        if name in self.names.globals:
            self.module.delete_global(name)
            return
        try:
            del self.namespace[name]
        except KeyError:
            raise _not_defined(name) from None

    def snapshot(self):
        return self.namespace


class _ComprehensionScope:
    """The iteration variables of a comprehension, over the block it is in.

    A list, set or dict comprehension runs inside its block and sees that
    block's names. A generator expression is a function of its own, so it sees
    what a nested function would: it is ``isolated``, and so is a comprehension
    in a class body, whose names no nested block sees.
    """

    kind = "comprehension"

    def __init__(self, names, parent, isolated):
        self.names = names
        self.parent = parent
        self.module = parent.module
        self.isolated = isolated or parent.kind == "class"
        self.values = {}

    def load(self, name):
        if name in self.names.bound:
            if name in self.values:
                return self.values[name]
            raise _unbound_local(name)
        if self.isolated:
            return self.parent.load_free(name)
        return self.parent.load(name)

    def load_free(self, name):
        if name in self.names.bound:
            if name in self.values:
                return self.values[name]
            raise _unbound_free(name)
        return self.parent.load_free(name)

    def store(self, name, value):
        self.values[name] = value

    def store_named(self, name, value):
        """``name := value``, which binds in the block around the
        comprehension."""
        scope = self.parent
        while scope.kind == "comprehension":
            scope = scope.parent
        scope.store(name, value)

    def snapshot(self):
        out = {}
        if not self.isolated:
            outer = self.parent.snapshot()
            for name in outer:
                out[name] = outer[name]
        for name in self.values:
            out[name] = self.values[name]
        return out


# ------------------------------------------------------------- interpreter


class _Returned:
    def __init__(self, value):
        self.value = value


_BREAK = object()
_CONTINUE = object()


class _Function:
    """What a call of an interpreted ``def`` or ``lambda`` needs."""

    def __init__(self, node, names, defaults, scope, is_lambda):
        self.qualname = names.qualname
        self.positional = []
        self.positional_only = 0
        self.keyword_only = []
        self.rest = None
        self.keywords = None
        for kind, parameter, _annotation, _default in node.params:
            if kind == "pos" or kind == "pos_only":
                self.positional.append(parameter)
                if kind == "pos_only":
                    self.positional_only += 1
            elif kind == "kw_only":
                self.keyword_only.append(parameter)
            elif kind == "*args":
                self.rest = parameter
            elif kind == "**kwargs":
                self.keywords = parameter
        self.defaults = defaults
        self.names = names
        self.scope = scope
        self.body = node.body
        self.is_lambda = is_lambda


def _listed(names):
    quoted = ["'" + name + "'" for name in names]
    if len(quoted) == 1:
        return quoted[0]
    if len(quoted) == 2:
        return quoted[0] + " and " + quoted[1]
    return ", ".join(quoted[:-1]) + ", and " + quoted[-1]


def _missing(function, kind, names):
    plural = "" if len(names) == 1 else "s"
    return TypeError(
        function.qualname + "() missing " + str(len(names)) + " required " + kind
        + " argument" + plural + ": " + _listed(names))


def _too_many(function, given, values):
    required = 0
    for name in function.positional:
        if name not in function.defaults:
            required += 1
    count = len(function.positional)
    if required < count:
        expected = "from " + str(required) + " to " + str(count)
        plural = "s"
    else:
        expected = str(count)
        plural = "" if count == 1 else "s"
    named = 0
    for name in function.keyword_only:
        if name in values:
            named += 1
    detail = ""
    if named:
        detail = (" positional argument" + ("" if given == 1 else "s") + " (and "
                  + str(named) + " keyword-only argument"
                  + ("" if named == 1 else "s") + ")")
    verb = " was given" if given == 1 and not named else " were given"
    return TypeError(
        function.qualname + "() takes " + expected + " positional argument" + plural
        + " but " + str(given) + detail + verb)


def _bind_arguments(function, arguments, keywords, values):
    """Fill ``values`` as CPython binds a call, with its error messages."""
    positional = function.positional
    given = len(arguments)
    count = len(positional)
    for index in range(min(given, count)):
        values[positional[index]] = arguments[index]
    if function.rest is not None:
        values[function.rest] = tuple(arguments[count:])
    extra = {}
    misplaced = []
    for name in keywords:
        value = keywords[name]
        if name in positional and positional.index(name) >= function.positional_only:
            if name in values:
                raise TypeError(function.qualname
                                + "() got multiple values for argument '" + name + "'")
            values[name] = value
        elif name in function.keyword_only:
            values[name] = value
        elif function.keywords is not None:
            extra[name] = value
        elif name in positional:
            misplaced.append(name)
        else:
            raise TypeError(function.qualname
                            + "() got an unexpected keyword argument '" + name + "'")
    if misplaced:
        raise TypeError(
            function.qualname + "() got some positional-only arguments passed as "
            "keyword arguments: '" + ", ".join(misplaced) + "'")
    if function.keywords is not None:
        values[function.keywords] = extra
    if given > count and function.rest is None:
        raise _too_many(function, given, values)
    for kind, names in (("positional", positional), ("keyword-only", function.keyword_only)):
        missing = []
        for name in names:
            if name in values:
                continue
            if name in function.defaults:
                values[name] = function.defaults[name]
            else:
                missing.append(name)
        if missing:
            raise _missing(function, kind, missing)


def _binary(operator, left, right):
    if operator == "+":
        return left + right
    if operator == "-":
        return left - right
    if operator == "*":
        return left * right
    if operator == "/":
        return left / right
    if operator == "%":
        return left % right
    if operator == "//":
        return left // right
    if operator == "**":
        return left ** right
    if operator == "&":
        return left & right
    if operator == "|":
        return left | right
    if operator == "^":
        return left ^ right
    if operator == "<<":
        return left << right
    if operator == ">>":
        return left >> right
    if operator == "@":
        return left @ right
    raise SystemError("unknown binary operator " + operator)


def _augmented(operator, value, operand):
    if operator == "+=":
        value += operand
    elif operator == "-=":
        value -= operand
    elif operator == "*=":
        value *= operand
    elif operator == "/=":
        value /= operand
    elif operator == "%=":
        value %= operand
    elif operator == "//=":
        value //= operand
    elif operator == "**=":
        value **= operand
    elif operator == "&=":
        value &= operand
    elif operator == "|=":
        value |= operand
    elif operator == "^=":
        value ^= operand
    elif operator == "<<=":
        value <<= operand
    elif operator == ">>=":
        value >>= operand
    elif operator == "@=":
        value @= operand
    else:
        raise SystemError("unknown augmented assignment " + operator)
    return value


def _compare(operator, left, right):
    if operator == "==":
        return left == right
    if operator == "in":
        return left in right
    if operator == "is":
        return left is right
    if operator == "!=":
        return left != right
    if operator == "<":
        return left < right
    if operator == ">":
        return left > right
    if operator == "<=":
        return left <= right
    if operator == ">=":
        return left >= right
    if operator == "not in":
        return left not in right
    if operator == "is not":
        return left is not right
    raise SystemError("unknown comparison " + operator)


def _type_name(value):
    return type(value).__name__


def _callable_text(function):
    """How CPython names a callable in the errors of its arguments."""
    qualname = getattr(function, "__qualname__", None)
    if qualname is None:
        return str(function)
    module = getattr(function, "__module__", None)
    if module is None or module == "builtins":
        return qualname + "()"
    return str(module) + "." + qualname + "()"


def _not_iterable(value):
    return TypeError("Value after * must be an iterable, not " + _type_name(value))


class _Interpreter:
    def __init__(self, analysis, tree):
        self.blocks = analysis.blocks
        self.constants = analysis.constants
        # The analysis keys its results by the identity of the tree's nodes.
        self.tree = tree
        self.frame = None

    # ------------------------------------------------------- statements

    def run(self, body, scope):
        """Run statements. Returns None at the end of the block, else what left
        it: _BREAK, _CONTINUE or a _Returned."""
        for statement in body:
            signal = self.statement(statement, scope)
            if signal is not None:
                return signal
        return None

    def statement(self, node, scope):
        kind = type(node)
        if kind is _Expr:
            self.value(node.expr, scope)
        elif kind is _Assign:
            self.assign_statement(node, scope)
        elif kind is _If:
            if self.value(node.cond, scope):
                return self.run(node.body, scope)
            return self.run(node.else_body, scope)
        elif kind is _Return:
            return _Returned(self.value(node.value, scope))
        elif kind is _For:
            return self.for_statement(node, scope)
        elif kind is _FuncDef:
            self.function_statement(node, scope)
        elif kind is _AugAssign:
            self.augmented_assignment(node, scope)
        elif kind is _Import:
            self.import_statement(node, scope)
        elif kind is _ImportFrom:
            self.import_from(node, scope)
        elif kind is _Assert:
            if not self.value(node.test, scope):
                if node.msg is None:
                    raise AssertionError()
                raise AssertionError(self.value(node.msg, scope))
        elif kind is _While:
            return self.while_statement(node, scope)
        elif kind is _Try:
            return self.try_statement(node, scope)
        elif kind is _With:
            return self.with_statement(node, 0, scope)
        elif kind is _Raise:
            self.raise_statement(node, scope)
        elif kind is _ClassDef:
            self.class_statement(node, scope)
        elif kind is _Del:
            for target in node.targets:
                self.delete(target, scope)
        elif kind is _Break:
            return _BREAK
        elif kind is _Continue:
            return _CONTINUE
        return None

    def assign_statement(self, node, scope):
        if node.annotation is not None:
            if node.has_value:
                self.assign(node.target, self.value(node.value, scope), scope)
            return
        parts = _assignment_parts(node)
        value = self.value(parts[-1], scope)
        for target in parts[:-1]:
            self.assign(target, value, scope)

    def assign(self, target, value, scope):
        kind = type(target)
        if kind is _Name:
            scope.store(target.ident, value)
        elif kind is _Attr:
            setattr(self.value(target.obj, scope), target.name, value)
        elif kind is _Subscript:
            container = self.value(target.obj, scope)
            container[self.value(target.idx, scope)] = value
        else:
            self.unpack(target.elems, value, scope)

    def unpack(self, targets, value, scope):
        try:
            iterator = iter(value)
        except TypeError:
            raise TypeError("cannot unpack non-iterable " + _type_name(value)
                            + " object") from None
        count = len(targets)
        starred = -1
        for index in range(count):
            if type(targets[index]) is _Starred:
                starred = index
        items = []
        if starred < 0:
            for item in iterator:
                if len(items) == count:
                    message = "too many values to unpack (expected " + str(count)
                    if isinstance(value, (list, tuple, dict)):
                        message += ", got " + str(len(value))
                    raise ValueError(message + ")")
                items.append(item)
            if len(items) < count:
                raise ValueError("not enough values to unpack (expected " + str(count)
                                 + ", got " + str(len(items)) + ")")
        else:
            everything = list(iterator)
            if len(everything) < count - 1:
                raise ValueError(
                    "not enough values to unpack (expected at least " + str(count - 1)
                    + ", got " + str(len(everything)) + ")")
            stop = len(everything) - (count - starred - 1)
            items = everything[:starred]
            items.append(everything[starred:stop])
            items.extend(everything[stop:])
        for index in range(count):
            target = targets[index]
            if index == starred:
                target = target.value
            self.assign(target, items[index], scope)

    def augmented_assignment(self, node, scope):
        target = node.target
        kind = type(target)
        if kind is _Name:
            old = scope.load(target.ident)
            scope.store(target.ident,
                        _augmented(node.op, old, self.value(node.value, scope)))
        elif kind is _Attr:
            owner = self.value(target.obj, scope)
            old = getattr(owner, target.name)
            setattr(owner, target.name,
                    _augmented(node.op, old, self.value(node.value, scope)))
        else:
            container = self.value(target.obj, scope)
            key = self.value(target.idx, scope)
            old = container[key]
            container[key] = _augmented(node.op, old, self.value(node.value, scope))

    def delete(self, target, scope):
        kind = type(target)
        if kind is _Name:
            scope.delete(target.ident)
        elif kind is _Attr:
            delattr(self.value(target.obj, scope), target.name)
        elif kind is _Subscript:
            container = self.value(target.obj, scope)
            del container[self.value(target.idx, scope)]
        else:
            for item in target.elems:
                self.delete(item, scope)

    def for_statement(self, node, scope):
        for item in self.value(node.iter, scope):
            self.assign(node.target, item, scope)
            signal = self.run(node.body, scope)
            if signal is None or signal is _CONTINUE:
                continue
            if signal is _BREAK:
                return None
            return signal
        return self.run(node.else_body, scope)

    def while_statement(self, node, scope):
        while self.value(node.cond, scope):
            signal = self.run(node.body, scope)
            if signal is None or signal is _CONTINUE:
                continue
            if signal is _BREAK:
                return None
            return signal
        return self.run(node.else_body, scope)

    def try_statement(self, node, scope):
        if not node.finally_body:
            return self.guarded(node, scope)
        try:
            signal = self.guarded(node, scope)
        except BaseException:
            final = self.run(node.finally_body, scope)
            if final is None:
                raise
            # ``return``, ``break`` or ``continue`` in a finally clause
            # discards the exception.
            return final
        final = self.run(node.finally_body, scope)
        if final is not None:
            return final
        return signal

    def guarded(self, node, scope):
        if not node.handlers:
            return self.run(node.body, scope)
        try:
            signal = self.run(node.body, scope)
        except BaseException as error:
            for exception_type, alias, body in node.handlers:
                if exception_type is not None and not self.matches(
                        error, self.value(exception_type, scope)):
                    continue
                if alias is None:
                    return self.run(body, scope)
                scope.store(alias, error)
                try:
                    return self.run(body, scope)
                finally:
                    # The name is unbound when its handler ends, whether or not
                    # the handler deleted it.
                    scope.store(alias, None)
                    scope.delete(alias)
            raise
        if signal is not None:
            return signal
        return self.run(node.else_body, scope)

    def matches(self, error, expected):
        choices = expected if isinstance(expected, tuple) else (expected,)
        for choice in choices:
            if not (isinstance(choice, type) and issubclass(choice, BaseException)):
                raise TypeError("catching classes that do not inherit from "
                                "BaseException is not allowed")
        for choice in choices:
            if isinstance(error, choice):
                return True
        return False

    def with_statement(self, node, index, scope):
        if index == len(node.items):
            return self.run(node.body, scope)
        context, alias = node.items[index]
        with self.value(context, scope) as value:
            if type(alias) is _Attr:
                self.assign(alias, value, scope)
            elif alias is not None:
                scope.store(alias, value)
            return self.with_statement(node, index + 1, scope)
        return None

    def raise_statement(self, node, scope):
        if node.exc is None:
            error = sys.exc_info()[1]
            if error is None:
                raise RuntimeError("No active exception to reraise")
            raise error
        error = self.value(node.exc, scope)
        if node.cause is None:
            raise error
        raise error from self.value(node.cause, scope)

    # ---------------------------------------------------------- imports

    def import_statement(self, node, scope):
        for module_name, alias in node.names:
            module = importlib.import_module(module_name)
            if alias is None:
                alias = module_name.split(".")[0]
                if alias != module_name:
                    module = importlib.import_module(alias)
            scope.store(_mangled(scope.names.class_name, alias), module)

    def import_from(self, node, scope):
        module_name = node.module
        if node.level:
            module_name = self.absolute_name(node, scope)
        module = importlib.import_module(module_name)
        for name, alias in node.names:
            if name == "*":
                self.import_star(module, scope)
            else:
                scope.store(_mangled(scope.names.class_name, alias or name),
                            self.imported(module, module_name, name))

    def imported(self, module, module_name, name):
        if hasattr(module, name):
            return getattr(module, name)
        try:
            return importlib.import_module(module_name + "." + name)
        except ModuleNotFoundError:
            pass
        where = getattr(module, "__file__", None) or "unknown location"
        raise ImportError("cannot import name " + repr(name) + " from "
                          + repr(module_name) + " (" + str(where) + ")")

    def absolute_name(self, node, scope):
        global_names = scope.module.global_names
        package = global_names.get("__package__")
        if package is None:
            if "__name__" not in global_names:
                raise KeyError("'__name__' not in globals")
            package = global_names["__name__"]
            if "__path__" not in global_names:
                package = package.rpartition(".")[0]
        if not package:
            raise ImportError("attempted relative import with no known parent package")
        parts = package.split(".")
        if node.level > len(parts):
            raise ImportError("attempted relative import beyond top-level package")
        base = ".".join(parts[:len(parts) - node.level + 1])
        return base + "." + node.module if node.module else base

    def import_star(self, module, scope):
        exported = getattr(module, "__all__", None)
        if exported is None:
            exported = [name for name in dir(module) if not name.startswith("_")]
        for name in exported:
            scope.store(name, getattr(module, name))

    # ----------------------------------------------- functions, classes

    def make_function(self, node, name, scope, is_lambda):
        names = self.blocks[id(node)]
        defaults = {}
        for _kind, parameter, _annotation, default in node.params:
            if default is not None:
                defaults[parameter] = self.value(default, scope)
        record = _Function(node, names, defaults, scope, is_lambda)
        interpreter = self

        def function(*args, **kwargs):
            return interpreter.call_function(record, args, kwargs)

        function.__name__ = name
        function.__qualname__ = names.qualname
        function.__module__ = scope.module.global_names.get("__name__", "builtins")
        function.__doc__ = None if is_lambda else self.docstring(node.body)
        return function

    def docstring(self, body):
        if body and type(body[0]) is _Expr and type(body[0].expr) is _Str:
            return self.constants[id(body[0].expr)]
        return None

    def call_function(self, record, args, kwargs):
        scope = _FunctionScope(record.names, record.scope)
        _bind_arguments(record, args, kwargs, scope.values)
        if record.is_lambda:
            return self.value(record.body, scope)
        signal = self.run(record.body, scope)
        if signal is None:
            return None
        return signal.value

    def function_statement(self, node, scope):
        decorators = [self.value(item, scope) for item in node.decorators or ()]
        name = self.blocks[id(node)].qualname.rpartition(".")[2]
        result = self.make_function(node, name, scope, False)
        for decorator in reversed(decorators):
            result = decorator(result)
        scope.store(node.name, result)

    def class_statement(self, node, scope):
        decorators = [self.value(item, scope) for item in node.decorators or ()]
        names = self.blocks[id(node)]
        bases, keywords = self.arguments(None, node.bases, scope)
        metaclass = keywords.pop("metaclass", type)
        if isinstance(metaclass, type):
            for base in bases:
                if issubclass(type(base), metaclass):
                    metaclass = type(base)
        name = names.class_name
        namespace = {}
        if metaclass is not type and hasattr(metaclass, "__prepare__"):
            namespace = metaclass.__prepare__(name, tuple(bases), **keywords)
        namespace["__module__"] = scope.module.global_names.get("__name__", "builtins")
        namespace["__qualname__"] = names.qualname
        documentation = self.docstring(node.body)
        if documentation is not None:
            namespace["__doc__"] = documentation
        inner = _ClassScope(names, scope, namespace)
        self.run(node.body, inner)
        result = metaclass(name, tuple(bases), namespace, **keywords)
        inner.created = result
        for decorator in reversed(decorators):
            result = decorator(result)
        scope.store(node.name, result)

    # ------------------------------------------------------ expressions

    def value(self, node, scope):
        kind = type(node)
        if kind is _Name:
            if node.ident == "...":
                return Ellipsis
            return scope.load(node.ident)
        if kind is _Str or kind is _Num or kind is _Bytes or kind is _ComplexNum:
            return self.constants[id(node)]
        if kind is _Attr:
            return getattr(self.value(node.obj, scope), node.name)
        if kind is _Call:
            return self.call(node, scope)
        if kind is _Compare:
            left = self.value(node.lhs, scope)
            return _compare(node.op, left, self.value(node.rhs, scope))
        if kind is _BinOp:
            left = self.value(node.lhs, scope)
            return _binary(node.op, left, self.value(node.rhs, scope))
        if kind is _BoolOp:
            return self.boolean(node, scope)
        if kind is _Ternary:
            if self.value(node.cond, scope):
                return self.value(node.then_expr, scope)
            return self.value(node.else_expr, scope)
        if kind is _Subscript:
            container = self.value(node.obj, scope)
            return container[self.value(node.idx, scope)]
        if kind is _Tuple:
            return tuple(self.items(node.elems, scope))
        if kind is _List:
            return self.items(node.elems, scope)
        if kind is _Bool:
            return node.value
        if kind is _None or node is None:
            return None
        if kind is _UnaryOp:
            return self.unary(node, scope)
        if kind is _FString:
            return self.formatted_string(node, scope)
        if kind is _FStringFormat:
            return self.formatted_field(node, scope)
        if kind is _Dict:
            return self.dictionary(node, scope)
        if kind is _Set:
            return set(self.items(node.elems, scope))
        if kind is _Slice:
            low = self.value(node.lo, scope)
            high = self.value(node.hi, scope)
            return slice(low, high, self.value(node.step, scope))
        if kind is _Comp:
            return self.comprehension(node, scope)
        if kind is _Lambda:
            return self.make_function(node, "<lambda>", scope, True)
        if kind is _Assign:
            value = self.value(node.value, scope)
            if scope.kind == "comprehension":
                scope.store_named(node.target.ident, value)
            else:
                scope.store(node.target.ident, value)
            return value
        raise SystemError("unknown expression " + kind.__name__)

    def items(self, nodes, scope):
        out = []
        for node in nodes:
            if type(node) is not _Starred:
                out.append(self.value(node, scope))
                continue
            value = self.value(node.value, scope)
            try:
                iterator = iter(value)
            except TypeError:
                raise _not_iterable(value) from None
            out.extend(iterator)
        return out

    def dictionary(self, node, scope):
        out = {}
        for index in range(len(node.keys)):
            key = node.keys[index]
            if key is None:
                mapping = self.value(node.values[index], scope)
                if not hasattr(mapping, "keys"):
                    raise TypeError("'" + _type_name(mapping)
                                    + "' object is not a mapping")
                out.update(mapping)
            else:
                name = self.value(key, scope)
                out[name] = self.value(node.values[index], scope)
        return out

    def unary(self, node, scope):
        value = self.value(node.operand, scope)
        if node.op == "not":
            return not value
        if node.op == "-":
            return -value
        if node.op == "+":
            return +value
        return ~value

    def boolean(self, node, scope):
        stops_on = node.op == "or"
        result = None
        previous = None
        shared = None
        last = len(node.values) - 1
        for index in range(len(node.values)):
            value = node.values[index]
            if type(value) is _Compare:
                if previous is not None and _continues_chain(previous, value):
                    left = shared
                else:
                    left = self.value(value.lhs, scope)
                shared = self.value(value.rhs, scope)
                result = _compare(value.op, left, shared)
            else:
                result = self.value(value, scope)
            if index == last or bool(result) == stops_on:
                break
            previous = value
        return result

    def formatted_string(self, node, scope):
        pieces = []
        for part in node.parts:
            if type(part) is _FStringText:
                pieces.append(self.constants[id(part)])
            elif type(part) is _FStringFormat:
                pieces.append(self.formatted_field(part, scope))
            else:
                pieces.append(format(self.value(part, scope), ""))
        return "".join(pieces)

    def formatted_field(self, node, scope):
        value = self.value(node.expr, scope)
        if node.conversion == "r":
            value = repr(value)
        elif node.conversion == "s":
            value = str(value)
        elif node.conversion == "a":
            value = ascii(value)
        specification = node.spec
        if specification is None:
            specification = ""
        elif type(specification) is _FString:
            specification = self.formatted_string(specification, scope)
        return format(value, specification)

    # ------------------------------------------------------------ calls

    def arguments(self, function, nodes, scope):
        """The positional and keyword arguments ``nodes`` give ``function``."""
        positional = []
        keywords = {}
        for node in nodes:
            if type(node) is tuple:
                keywords[node[1]] = self.value(node[2], scope)
            elif type(node) is not _Starred:
                positional.append(self.value(node, scope))
            elif not node.is_kw:
                value = self.value(node.value, scope)
                try:
                    iterator = iter(value)
                except TypeError:
                    raise _not_iterable(value) from None
                positional.extend(iterator)
            else:
                mapping = self.value(node.value, scope)
                if not hasattr(mapping, "keys"):
                    raise TypeError("Value after ** must be a mapping, not "
                                    + _type_name(mapping))
                for name in mapping.keys():
                    if not isinstance(name, str):
                        raise TypeError("keywords must be strings")
                    if name in keywords:
                        raise TypeError(
                            _callable_text(function) + " got multiple values for "
                            "keyword argument '" + name + "'")
                    keywords[name] = mapping[name]
        return positional, keywords

    def call(self, node, scope):
        function = self.value(node.func, scope)
        positional, keywords = self.arguments(function, node.args, scope)
        if (self.frame is not None and function is getframe
                and not keywords and len(positional) <= 1 and scope.kind == "module"):
            frame = self.frame
            frame.f_lineno = frame.f_code.co_firstlineno + node.line - 1
            depth = operator.index(positional[0]) if positional else 0
            while depth > 0:
                frame = frame.f_back
                if frame is None:
                    raise ValueError("call stack is not deep enough")
                depth -= 1
            return frame
        if not node.args:
            # The builtins that read the calling block.
            if function is _globals:
                return scope.module.global_names
            if function is _locals or function is _vars:
                return scope.snapshot()
            if function is _dir:
                return sorted(scope.snapshot())
        elif len(positional) == 1 and not keywords:
            if function is _eval:
                return _evaluate(positional[0], scope.module.global_names,
                                 scope.snapshot())
            if function is _exec:
                return _execute(positional[0], scope.module.global_names,
                                scope.snapshot())
        if keywords:
            return function(*positional, **keywords)
        return function(*positional)

    # --------------------------------------------------- comprehensions

    def comprehension(self, node, scope):
        # The first iterable is evaluated in the enclosing block, at once.
        first = iter(self.value(node.generators[0][1], scope))
        inner = _ComprehensionScope(self.blocks[id(node)], scope, node.kind == "gen")
        items = self.generate(node, first, inner)
        if node.kind == "gen":
            return items
        if node.kind == "list":
            return list(items)
        if node.kind == "set":
            return set(items)
        mapping = {}
        for key, value in items:
            mapping[key] = value
        return mapping

    def generate(self, node, first, scope):
        for _ in self.clause(node.generators, 0, first, scope):
            if node.kind == "dict":
                key = self.value(node.elt[0], scope)
                yield key, self.value(node.elt[1], scope)
            else:
                yield self.value(node.elt, scope)

    def clause(self, generators, index, iterable, scope):
        """Bind the iteration variables of ``generators[index:]``, yielding
        once for each combination their conditions accept."""
        target, _iterable, conditions = generators[index]
        for item in iterable:
            self.assign(target, item, scope)
            wanted = True
            for condition in conditions:
                if not self.value(condition, scope):
                    wanted = False
                    break
            if not wanted:
                continue
            if index + 1 == len(generators):
                yield None
            else:
                inner = self.value(generators[index + 1][1], scope)
                yield from self.clause(generators, index + 1, inner, scope)


# ---------------------------------------------------------------- builtins
#
# ``__builtins__`` of evaluated source. A builtin that reads the calling block
# is handled where it is called (_Interpreter.call); one that pcc has no
# function object for is a function here.


def _calling_block(name, args):
    if args:
        raise TypeError(name + "() takes no arguments (" + str(len(args)) + " given)")
    raise NotImplementedError(name + "() is only supported as a direct call")


def _globals(*args):
    _calling_block("globals", args)


def _locals(*args):
    _calling_block("locals", args)


def _vars(*args):
    if len(args) > 1:
        raise TypeError("vars expected at most 1 argument, got " + str(len(args)))
    if not args:
        _calling_block("vars", args)
    return vars(args[0])


def _dir(*args):
    if len(args) > 1:
        raise TypeError("dir expected at most 1 argument, got " + str(len(args)))
    if not args:
        _calling_block("dir", args)
    return dir(args[0])


def _super(*args):
    raise NotImplementedError("super() in evaluated source is not supported yet")


def _compile(*args, **kwargs):
    return run_compile(args, kwargs)


def _eval(*args, **kwargs):
    return run_eval(args, kwargs)


def _exec(*args, **kwargs):
    return run_exec(args, kwargs)


def _open(file, mode="r", buffering=-1, encoding=None, errors=None, newline=None,
          closefd=True, opener=None):
    if buffering != -1 or not closefd or opener is not None:
        raise NotImplementedError(
            "open() in evaluated source takes no buffering, closefd or opener")
    return open(file, mode, encoding=encoding, errors=errors, newline=newline)


def _import(name, globals=None, locals=None, fromlist=(), level=0):
    if level:
        raise NotImplementedError("__import__() in evaluated source takes no level")
    module = importlib.import_module(name)
    if fromlist or "." not in name:
        return module
    return importlib.import_module(name.split(".")[0])


_BUILTINS = {
    "__debug__": True, "__import__": _import, "__name__": "builtins",
    "None": None, "True": True, "False": False, "Ellipsis": Ellipsis,
    "NotImplemented": NotImplemented,
    "abs": abs, "all": all, "any": any, "ascii": ascii, "bin": bin, "bool": bool,
    "bytearray": bytearray, "bytes": bytes, "callable": callable, "chr": chr,
    "classmethod": classmethod, "compile": _compile, "complex": complex, "delattr": delattr,
    "dict": dict, "dir": _dir, "divmod": divmod, "enumerate": enumerate,
    "eval": _eval, "exec": _exec, "filter": filter, "float": float,
    "format": format, "frozenset": frozenset, "getattr": getattr,
    "globals": _globals, "hasattr": hasattr, "hash": hash, "hex": hex, "id": id,
    "input": input, "int": int, "isinstance": isinstance, "issubclass": issubclass,
    "iter": iter, "len": len, "list": list, "locals": _locals, "map": map,
    "max": max, "memoryview": memoryview, "min": min, "next": next,
    "object": object, "oct": oct, "open": _open, "ord": ord, "pow": pow,
    "print": print, "property": property, "range": range, "repr": repr,
    "reversed": reversed, "round": round, "set": set, "setattr": setattr,
    "slice": slice, "sorted": sorted, "staticmethod": staticmethod, "str": str,
    "sum": sum, "super": _super, "tuple": tuple, "type": type, "vars": _vars,
    "zip": zip,
    "ArithmeticError": ArithmeticError, "AssertionError": AssertionError,
    "AttributeError": AttributeError, "BaseException": BaseException,
    "BlockingIOError": BlockingIOError, "BrokenPipeError": BrokenPipeError,
    "BufferError": BufferError, "BytesWarning": BytesWarning,
    "ChildProcessError": ChildProcessError,
    "ConnectionAbortedError": ConnectionAbortedError,
    "ConnectionError": ConnectionError,
    "ConnectionRefusedError": ConnectionRefusedError,
    "ConnectionResetError": ConnectionResetError,
    "DeprecationWarning": DeprecationWarning, "EOFError": EOFError,
    "EncodingWarning": EncodingWarning, "EnvironmentError": OSError,
    "Exception": Exception, "FileExistsError": FileExistsError,
    "FileNotFoundError": FileNotFoundError,
    "FloatingPointError": FloatingPointError, "FutureWarning": FutureWarning,
    "GeneratorExit": GeneratorExit, "IOError": OSError, "ImportError": ImportError,
    "ImportWarning": ImportWarning, "IndentationError": IndentationError,
    "IndexError": IndexError, "InterruptedError": InterruptedError,
    "IsADirectoryError": IsADirectoryError, "KeyError": KeyError,
    "KeyboardInterrupt": KeyboardInterrupt, "LookupError": LookupError,
    "MemoryError": MemoryError, "ModuleNotFoundError": ModuleNotFoundError,
    "NameError": NameError, "NotADirectoryError": NotADirectoryError,
    "NotImplementedError": NotImplementedError, "OSError": OSError,
    "OverflowError": OverflowError,
    "PendingDeprecationWarning": PendingDeprecationWarning,
    "PermissionError": PermissionError, "ProcessLookupError": ProcessLookupError,
    "RecursionError": RecursionError, "ReferenceError": ReferenceError,
    "ResourceWarning": ResourceWarning, "RuntimeError": RuntimeError,
    "RuntimeWarning": RuntimeWarning, "StopAsyncIteration": StopAsyncIteration,
    "StopIteration": StopIteration, "SyntaxError": SyntaxError,
    "SyntaxWarning": SyntaxWarning, "SystemError": SystemError,
    "SystemExit": SystemExit, "TabError": TabError, "TimeoutError": TimeoutError,
    "TypeError": TypeError, "UnboundLocalError": UnboundLocalError,
    "UnicodeDecodeError": UnicodeDecodeError,
    "UnicodeEncodeError": UnicodeEncodeError, "UnicodeError": UnicodeError,
    "UnicodeTranslateError": UnicodeTranslateError,
    "UnicodeWarning": UnicodeWarning, "UserWarning": UserWarning,
    "ValueError": ValueError, "Warning": Warning,
    "ZeroDivisionError": ZeroDivisionError,
}


# ------------------------------------------------------------- entry points


def _compile_block(text, filename, expression):
    tree = _parsed(text, expression, filename)
    analysis = _Analysis(text, filename)
    names = _Names("module", None)
    if expression:
        analysis.expression(tree, names)
    else:
        analysis.block(tree, names)
    analysis.finish()
    return tree, analysis, names


class _Code:
    """Reusable module-level source and its analysis, independent of a namespace."""

    def __init__(self, block, expression, filename, name, qualname, first):
        self._block = block
        self._expression = expression
        self._filename = filename
        self._name = name
        self._qualname = qualname
        self._first = first

    @property
    def co_filename(self):
        return self._filename

    @property
    def co_name(self):
        return self._name

    @property
    def co_qualname(self):
        return self._qualname

    @property
    def co_firstlineno(self):
        return self._first

    def replace(self, **changes):
        for key in changes:
            value = changes[key]
            if key in ("co_filename", "co_name", "co_qualname"):
                if not isinstance(value, str):
                    raise TypeError("replace() argument '" + key + "' must be str, not "
                                    + ("None" if value is None else type(value).__name__))
            elif key != "co_firstlineno":
                raise TypeError("replace() got an unexpected keyword argument '" + key + "'")
        first = operator.index(changes.get("co_firstlineno", self._first))
        if first < -2147483648 or first > 2147483647:
            raise OverflowError("Python int too large to convert to C int")
        if first < 0:
            raise ValueError("co_firstlineno must be a positive integer")
        return _Code(self._block, self._expression, changes.get("co_filename", self._filename),
                     changes.get("co_name", self._name), changes.get("co_qualname", self._qualname), first)


def compile_string(source, filename, start):
    """Compile file and expression inputs using the Python source parser."""
    if start not in (257, 258):
        raise NotImplementedError("only Py_file_input and Py_eval_input are supported")
    expression = start == 258
    text = _source_text(source, "compile")
    block = _compile_block(text, filename, expression)
    return _Code(block, expression, filename, "<module>", "<module>", 1)


_COMPILE_PARAMETERS = (
    "source", "filename", "mode", "flags", "dont_inherit", "optimize", "module", "_feature_version",
)


def _compile_int(value):
    value = operator.index(value)
    if value < -2147483648 or value > 2147483647:
        raise OverflowError("Python int too large to convert to C int")
    return value


def run_compile(args, kwargs):
    """Bind CPython's compile arguments before parsing reusable source."""
    count = len(args)
    total = count + len(kwargs)
    if total > 8:
        raise TypeError("compile() takes at most 8 arguments (" + str(total) + " given)")
    if count > 6:
        raise TypeError("compile() takes at most 6 positional arguments (" + str(count) + " given)")
    values = [None, None, None, 0, False, -1, None, -1]
    for index in range(count):
        values[index] = args[index]
    for index in range(count, 3):
        name = _COMPILE_PARAMETERS[index]
        if name not in kwargs:
            raise TypeError("compile() missing required argument '" + name
                            + "' (pos " + str(index + 1) + ")")
    for name in kwargs:
        if name not in _COMPILE_PARAMETERS:
            raise TypeError("compile() got an unexpected keyword argument '" + name + "'")
        position = _COMPILE_PARAMETERS.index(name)
        if position < count:
            raise TypeError("argument for compile() given by name ('" + name
                            + "') and position (" + str(position + 1) + ")")
        values[position] = kwargs[name]
    filename = os.fsdecode(values[1])
    if "\0" in filename:
        raise ValueError("embedded null character")
    mode = values[2]
    if not isinstance(mode, str):
        raise TypeError("compile() argument 'mode' must be str, not "
                        + ("None" if mode is None else _type_name(mode)))
    if "\0" in mode:
        raise ValueError("embedded null character")
    flags = _compile_int(values[3])
    # The truth conversion can itself call user code or raise.
    bool(values[4])
    optimize = _compile_int(values[5])
    module = values[6]
    if module is not None and not isinstance(module, str):
        raise TypeError("compile() argument 'module' must be str or None, not " + _type_name(module))
    _compile_int(values[7])
    # CPython 3.15's compiler, future and obsolete flag bits. Distinguish
    # invalid input from valid options the owned parser cannot implement.
    if flags & ~0x1fef610:
        raise ValueError("compile(): unrecognised flags")
    if optimize < -1 or optimize > 2:
        raise ValueError("compile(): invalid optimize value")
    if mode == "func_type":
        if not (flags & 0x400):
            raise ValueError("compile() mode 'func_type' requires flag PyCF_ONLY_AST")
        raise NotImplementedError("compile() does not produce AST objects yet")
    if mode not in ("exec", "eval", "single"):
        raise ValueError("compile() mode must be 'exec', 'eval' or 'single'")
    if mode == "single":
        raise NotImplementedError("compile() does not support interactive input yet")
    if flags or optimize > 0 or module is not None:
        raise NotImplementedError("compile() does not support flags, optimization or module names yet")
    return compile_string(values[0], filename, 258 if mode == "eval" else 257)


def getframe(depth=0, /):
    """The callable exposed through the sys module to C extensions."""
    return sys._getframe(max(0, operator.index(depth)) + 1)


class _FrameSnapshot:
    """Host-side model for the writable frame snapshots of native programs."""


def eval_code(code, global_names, local_names):
    if type(code) is not _Code:
        raise TypeError("PyEval_EvalCode requires a code object")
    if not isinstance(global_names, dict):
        raise TypeError("globals must be a dict")
    if local_names is None:
        local_names = global_names
    if not _is_mapping(local_names):
        raise TypeError("locals must be a mapping")
    tree, analysis, names = code._block
    scope = _ModuleScope(names, global_names, local_names)
    interpreter = _Interpreter(analysis, tree)
    if sys.implementation.name == "pcc":
        # A fresh native snapshot is detached from the active stack. Its
        # caller is already the caller of this evaluation, across the C ABI.
        frame = sys._getframe()
    else:
        frame = _FrameSnapshot()
        frame.f_back = sys._getframe(1)
    frame.f_code = code
    frame.f_globals = global_names
    frame.f_locals = local_names
    frame.f_lineno = code.co_firstlineno
    frame.f_lasti = -1
    interpreter.frame = frame
    if code._expression:
        return interpreter.value(tree, scope)
    interpreter.run(tree, scope)
    return None


def _evaluate(source, global_names, local_names):
    if global_names is not None and "__builtins__" not in global_names:
        global_names["__builtins__"] = _BUILTINS
    if type(source) is _Code:
        if global_names is None:
            _needs_globals("eval")
        return eval_code(source, global_names, local_names)
    text = _source_text(source, "eval").lstrip(" \t")
    tree, analysis, names = _compile_block(text, _FILENAME, True)
    # A first-class eval may cross a call site that has no frame snapshot.
    # Use the full analysis before executing even the first operand. A
    # binding can write back, another block can capture the namespace, and
    # a descriptor or call can dispatch to code that observes its caller.
    # Leave absent namespaces absent. Never substitute an empty dictionary.
    if global_names is None and (names.used or names.bound or analysis.blocks
                                 or analysis.has_dispatch):
        _needs_globals("eval")
    scope = _ModuleScope(names, global_names, local_names)
    return _Interpreter(analysis, tree).value(tree, scope)


def _execute(source, global_names, local_names, filename=_FILENAME):
    if "__builtins__" not in global_names:
        global_names["__builtins__"] = _BUILTINS
    if type(source) is _Code:
        eval_code(source, global_names, local_names)
        return None
    text = _source_text(source, "exec")
    tree, analysis, names = _compile_block(text, filename, False)
    scope = _ModuleScope(names, global_names, local_names)
    _Interpreter(analysis, tree).run(tree, scope)


def _declared_encoding(source):
    """The encoding a coding comment on one of the first two lines declares
    (PEP 263), or None."""
    lines = source.split(b"\n", 2)
    for index in range(min(2, len(lines))):
        line = lines[index].lstrip(b" \t\f")
        if not line.startswith(b"#"):
            if index == 0 and line.strip() == b"":
                continue
            return None
        at = line.find(b"coding")
        if at >= 0 and at + 6 < len(line) and line[at + 6:at + 7] in (b":", b"="):
            rest = line[at + 7:].lstrip(b" \t")
            end = 0
            while end < len(rest) and (rest[end:end + 1].isalnum() or rest[end:end + 1] in (b"-", b"_", b".")):
                end += 1
            if end:
                return rest[:end].decode("ascii")
    return None


def _decode_source(source):
    """Apply the same encoding rules to byte strings and files."""
    bom = source.startswith(b"\xef\xbb\xbf")
    if bom:
        source = source[3:]
    encoding = _declared_encoding(source)
    if bom and encoding is not None and encoding.lower().replace("_", "-") not in ("utf-8", "utf8"):
        raise SyntaxError("encoding problem: " + encoding + " with BOM")
    try:
        return source.decode(encoding or "utf-8")
    except LookupError:
        raise SyntaxError("unknown encoding: " + encoding) from None
    except UnicodeDecodeError as error:
        raise SyntaxError("(unicode error) " + str(error)) from None


def run_source_file(source, filename, namespace):
    """Run the bytes of a module's source file in the module's namespace."""
    _execute(_decode_source(source), namespace, namespace, filename)


def _bound_arguments(name, args, kwargs, keywords):
    """The source and the optional arguments ``keywords`` name, bound as
    CPython binds them."""
    count = len(args)
    if count < 1:
        raise TypeError(name + "() takes at least 1 positional argument (0 given)")
    if count + len(kwargs) > 1 + len(keywords) or count > 3:
        raise TypeError(name + "() takes at most " + str(1 + len(keywords))
                        + " arguments (" + str(count + len(kwargs)) + " given)")
    values = [args[0], None, None, None]
    for index in range(1, count):
        values[index] = args[index]
    for keyword in kwargs:
        if keyword not in keywords:
            raise TypeError(name + "() got an unexpected keyword argument '"
                            + keyword + "'")
        position = keywords.index(keyword) + 1
        if position < count:
            raise TypeError("argument for " + name + "() given by name ('" + keyword
                            + "') and position (" + str(position + 1) + ")")
        values[position] = kwargs[keyword]
    return values


def _is_mapping(value):
    if isinstance(value, dict):
        return True
    return hasattr(value, "__getitem__") and hasattr(value, "keys")


def _needs_globals(name):
    raise NotImplementedError(
        name + "() without a globals dictionary is not supported yet; "
        "pass the namespaces")


def run_eval(args, kwargs):
    source, global_names, local_names, _unused = _bound_arguments(
        "eval", args, kwargs, ("globals", "locals"))
    if local_names is not None and not _is_mapping(local_names):
        raise TypeError("locals must be a mapping")
    if global_names is not None and not isinstance(global_names, dict):
        raise TypeError("globals must be a dict or a frozendict")
    if local_names is None:
        local_names = global_names
    return _evaluate(source, global_names, local_names)


def run_exec(args, kwargs):
    source, global_names, local_names, closure = _bound_arguments(
        "exec", args, kwargs, ("globals", "locals", "closure"))
    if global_names is None:
        _needs_globals("exec")
    if not isinstance(global_names, dict):
        raise TypeError("exec() globals must be a dict or a frozendict, not "
                        + _type_name(global_names))
    if local_names is None:
        local_names = global_names
    elif not _is_mapping(local_names):
        raise TypeError("locals must be a mapping or None, not "
                        + _type_name(local_names))
    if closure is not None:
        raise TypeError("closure can only be used when source is a code object")
    _execute(source, global_names, local_names)
