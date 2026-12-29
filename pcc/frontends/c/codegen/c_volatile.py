"""Accesses through volatile-qualified lvalues, C11 5.1.2.3p6 and 6.7.3p7.

`volatile_functions` finds, by name and before the AST passes, the functions
that may make such an access. Those passes do not model the effect, so they
leave these functions alone. The mixin then derives whether each lvalue is
volatile from the declared types and marks the load or store in the IR.

Whole structures and bit-fields keep their ordinary accesses.
"""
from copy import copy

from pcc.frontends.c.ast import c_ast
from pcc.ir.compat import ir_c as ir

LVALUE_NODES = (c_ast.ID, c_ast.UnaryOp, c_ast.ArrayRef, c_ast.StructRef)
_RECORDS = (c_ast.Struct, c_ast.Union)


def _qualified(node):
    if 'volatile' in (getattr(node, 'quals', None) or ()):
        return True
    return isinstance(node, c_ast.ArrayDecl) and 'volatile' in (node.dim_quals or ())


class _VolatileNames:
    """The file-scope names and member names declared with `volatile`."""

    def __init__(self):
        self.typedefs = set()
        self.objects = set()
        self.members = set()
        self.records = {}

    def mentions(self, root):
        """Whether a tree has the qualifier or uses one of the names; its members are recorded."""
        found = False
        pending = [root]
        while pending:
            node = pending.pop()
            if isinstance(node, _RECORDS):
                if node.name and node.decls:
                    self.records[type(node), node.name] = node.decls
                for member in node.decls or ():
                    if self.mentions(member):
                        if isinstance(member, c_ast.Decl) and member.name:
                            self.members.add(member.name)
                        found = found or not isinstance(root, (c_ast.Decl, c_ast.Typedef))
                continue
            if _qualified(node):
                found = True
            elif isinstance(node, c_ast.IdentifierType):
                found = found or any(name in self.typedefs for name in node.names)
            elif isinstance(node, c_ast.ID):
                found = found or node.name in self.objects
            elif isinstance(node, c_ast.StructRef):
                found = found or node.field.name in self.members
            pending.extend(child for _, child in node.children())
        return found


def _nodes(root):
    pending = [root]
    while pending:
        node = pending.pop()
        yield node
        pending.extend([child for _, child in node.children()])


def keep_locals_across_builtin_jumps(ast):
    """Make the scalar variables of a function that calls __builtin_setjmp volatile.

    GCC keeps an assignment made after the first return, also to a plain
    variable. C promises that for volatile variables only, and the value
    passes see one return. A variable whose address is taken stays in memory.
    """
    for item in ast.ext or ():
        if not isinstance(item, c_ast.FuncDef):
            continue
        nodes = list(_nodes(item))
        if not any([isinstance(node, c_ast.ID) and node.name == "__builtin_setjmp" for node in nodes]):
            continue
        addressed = {node.expr.name for node in nodes
                     if isinstance(node, c_ast.UnaryOp) and node.op == "&" and isinstance(node.expr, c_ast.ID)}
        for node in nodes:
            if (isinstance(node, c_ast.Decl) and node.name and node.name not in addressed and not node.storage
                    and (isinstance(node.type, c_ast.PtrDecl)
                         or isinstance(node.type, c_ast.TypeDecl)
                         and isinstance(node.type.type, (c_ast.IdentifierType, c_ast.Enum)))
                    and not _qualified(node.type)):
                node.type.quals = [*(node.type.quals or ()), "volatile"]


def volatile_functions(ast):
    """The names of the functions that may access a volatile object, and the tagged records' members."""
    names = _VolatileNames()
    functions = set()
    for item in ast.ext or ():
        if isinstance(item, c_ast.FuncDef):
            parts = [item.decl, *(item.param_decls or ()), item.body]
            # Every part is visited: each one may define a structure.
            if any([names.mentions(part) for part in parts]):
                functions.add(item.decl.name)
        elif names.mentions(item):
            if isinstance(item, c_ast.Typedef):
                names.typedefs.add(item.name)
            elif isinstance(item, c_ast.Decl) and item.name:
                names.objects.add(item.name)
    return functions, names.records


class CVolatileAccessMixin:
    """Marks the loads and stores of volatile lvalues in the functions above."""

    def _enter_volatile_function(self, name):
        self._volatile_function = name in self.volatile_functions
        self._volatile_access = False
        self._volatile_slots = {}
        self._unread_lvalue = None
        self._pending_volatile_local = None

    def _codegen_lvalue(self, emit, node):
        """Emit an lvalue; its own load is volatile, unless only its address is wanted."""
        outer = self._volatile_access
        volatile = self._is_volatile_lvalue(node)
        self._volatile_access = volatile and node is not self._unread_lvalue
        try:
            result = emit(self, node)
        finally:
            self._volatile_access = outer
        if volatile and isinstance(result, tuple):
            self._mark_volatile_slot(result[1])
        return result

    def _load_operand(self, node, address, name=""):
        """Load an operand that a member access or call reads without `codegen`."""
        outer = self._volatile_access
        self._volatile_access = self._volatile_function and self._is_volatile_lvalue(node)
        try:
            return self._safe_load(address, name=name)
        finally:
            self._volatile_access = outer

    def _mark_volatile_slot(self, address):
        if isinstance(getattr(address, 'type', None), ir.PointerType):
            self._volatile_slots[id(address)] = address

    def _is_volatile_load(self, address):
        return self._volatile_access and self._is_volatile_scalar(address)

    def _is_volatile_store(self, address):
        return self._volatile_slots.get(id(address)) is address and self._is_volatile_scalar(address)

    def _is_volatile_scalar(self, address):
        pointee = address.type.pointee
        return isinstance(pointee, (ir.IntType, ir.PointerType)) or self._is_floating_ir_type(pointee)

    def _is_volatile_lvalue(self, node):
        if not isinstance(node, LVALUE_NODES) or isinstance(node, c_ast.UnaryOp) and node.op != '*':
            return False
        declared, volatile = self._declared_type(node)
        return volatile and isinstance(declared, (c_ast.TypeDecl, c_ast.PtrDecl))

    def _declared_type(self, node):
        """An expression's declared type and whether it is volatile; (None, False) if unknown."""
        if isinstance(node, c_ast.ID):
            return self._unaliased_type(self._lookup_decl_ast_type(node.name))
        if isinstance(node, c_ast.ArrayRef):
            declared = self._pointed_type(node.name)
            return declared if declared[0] is not None else self._pointed_type(node.subscript)
        if isinstance(node, c_ast.StructRef):
            return self._declared_member_type(node)
        if isinstance(node, c_ast.UnaryOp):
            if node.op == '*':
                return self._pointed_type(node.expr)
            if node.op == '&':
                declared, volatile = self._declared_type(node.expr)
                if declared is None:
                    return None, False
                if volatile and not isinstance(declared, c_ast.ArrayDecl):
                    declared = copy(declared)
                    declared.quals = ['volatile', *(declared.quals or ())]
                return c_ast.PtrDecl([], declared), False
            if node.op in ('p++', 'p--', '++', '--', '+', '__extension__'):
                return self._declared_type(node.expr)
            return None, False
        if isinstance(node, c_ast.Cast):
            return self._unaliased_type(node.to_type.type)
        if isinstance(node, c_ast.Assignment):
            return self._declared_type(node.lvalue)
        if isinstance(node, c_ast.ExprList):
            return self._declared_type(node.exprs[-1]) if node.exprs else (None, False)
        if isinstance(node, c_ast.FuncCall):
            declared, _ = self._declared_type(node.name)
            while isinstance(declared, (c_ast.PtrDecl, c_ast.FuncDecl)):
                called = isinstance(declared, c_ast.FuncDecl)
                declared, _ = self._unaliased_type(declared.type)
                if called:
                    return declared, False
            return None, False
        if isinstance(node, c_ast.TernaryOp):
            choices = (node.iftrue, node.iffalse)
        elif isinstance(node, c_ast.BinaryOp) and node.op in ('+', '-'):
            choices = (node.left, node.right)
        else:
            return None, False
        for choice in choices:
            declared, volatile = self._declared_type(choice)
            if isinstance(declared, (c_ast.PtrDecl, c_ast.ArrayDecl)):
                return declared, volatile
        return None, False

    def _pointed_type(self, node):
        declared, volatile = self._declared_type(node)
        if isinstance(declared, c_ast.PtrDecl):
            volatile = False
        elif not isinstance(declared, c_ast.ArrayDecl):
            return None, False
        element, qualified = self._unaliased_type(declared.type)
        return element, volatile or qualified

    def _unaliased_type(self, declared):
        """Follow typedef names and collect the qualifiers on the way."""
        volatile = False
        for _ in range(64):
            if declared is None:
                return None, False
            volatile = volatile or _qualified(declared)
            if not (isinstance(declared, c_ast.TypeDecl) and isinstance(declared.type, c_ast.IdentifierType)
                    and len(declared.type.names) == 1):
                break
            alias = self._lookup_typedef_ast_type(declared.type.names[0])
            if alias is None or alias is declared:
                break
            declared = alias
        if isinstance(declared, c_ast.ArrayDecl) and not volatile:
            # A qualified array is an array of qualified elements.
            volatile = self._unaliased_type(declared.type)[1]
        return declared, volatile

    def _declared_member_type(self, node):
        if node.type == '->':
            record, volatile = self._pointed_type(node.name)
        else:
            record, volatile = self._declared_type(node.name)
        if not isinstance(record, c_ast.TypeDecl) or not isinstance(record.type, _RECORDS):
            return None, False
        member, qualified = self._find_member(record.type, node.field.name)
        return member, member is not None and (volatile or qualified)

    def _find_member(self, record, name):
        decls = record.decls or self.record_members.get((type(record), record.name)) or ()
        for decl in decls:
            if not isinstance(decl, c_ast.Decl):
                continue
            if decl.name == name:
                return self._unaliased_type(decl.type)
            inner = decl.type.type if isinstance(decl.type, c_ast.TypeDecl) else decl.type
            if decl.name is None and isinstance(inner, _RECORDS):
                found = self._find_member(inner, name)
                if found[0] is not None:
                    return found
        return None, False
