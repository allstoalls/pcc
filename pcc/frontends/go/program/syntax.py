"""The nodes of a parsed Go file. Types are written as expressions, so both share their nodes."""
from __future__ import annotations


class Node:
    __slots__ = ("pos",)
    fields = ()

    def __init__(self, pos, *values):
        self.pos = pos
        for name, value in zip(self.fields, values, strict=True):
            setattr(self, name, value)

    def __repr__(self):
        return type(self).__name__ + "(" + ", ".join(repr(getattr(self, f)) for f in self.fields) + ")"


def _node(name, fields=""):
    names = tuple(fields.split())
    return type(name, (Node,), {"__slots__": names, "fields": names, "__module__": __name__})


# Expressions and types
Ident = _node("Ident", "name")
Number = _node("Number", "text")
String = _node("String", "text")
Rune = _node("Rune", "text")
Composite = _node("Composite", "type elements")  # Elements are (key or None, value).
FuncLit = _node("FuncLit", "type body")
Paren = _node("Paren", "x")
Selector = _node("Selector", "x name")
Index = _node("Index", "x arguments")
Slice = _node("Slice", "x low high max")
Assert = _node("Assert", "x type")  # The type is None in `x.(type)`.
Call = _node("Call", "function arguments spread")
Star = _node("Star", "x")
Unary = _node("Unary", "operator x")
Binary = _node("Binary", "operator x y")
Ellipsis = _node("Ellipsis", "element")  # `...T` of a parameter.
ArrayType = _node("ArrayType", "length element")  # The length is None for a slice and "..." for `[...]T`.
StructType = _node("StructType", "fields_")  # (name or None, type, tag, position)
FuncType = _node("FuncType", "parameters results")  # (name or None, type, position)
InterfaceType = _node("InterfaceType", "methods embedded")  # (name, FuncType); a union is a list of (tilde, type).
MapType = _node("MapType", "key value")
ChanType = _node("ChanType", "direction element")  # "both", "send" or "receive"

# Statements
Block = _node("Block", "statements end")
ExprStmt = _node("ExprStmt", "x")
Send = _node("Send", "channel value")
IncDec = _node("IncDec", "x operator")
Assign = _node("Assign", "left operator right")
Go = _node("Go", "call")
Defer = _node("Defer", "call")
Return = _node("Return", "results")
Branch = _node("Branch", "word label")
If = _node("If", "init condition then otherwise")
Switch = _node("Switch", "init tag clauses")
TypeSwitch = _node("TypeSwitch", "init name x clauses")
Clause = _node("Clause", "items body")  # The items are None for `default`.
Select = _node("Select", "clauses")
CommClause = _node("CommClause", "communication body")
For = _node("For", "init condition post body")
Range = _node("Range", "key value define x body")
Labeled = _node("Labeled", "label statement")
DeclStmt = _node("DeclStmt", "declarations")
Empty = _node("Empty", "")

# Declarations
ImportDecl = _node("ImportDecl", "name path")
ConstDecl = _node("ConstDecl", "names type values iota")
VarDecl = _node("VarDecl", "names type values")
TypeDecl = _node("TypeDecl", "name parameters alias type")  # Parameters are (name, constraint, position).
FuncDecl = _node("FuncDecl", "receiver name parameters type body")  # The body is its two ends in the text, or None.
