"""The file reader: clauses in order, and the directives that change how the next clause reads."""
from pcc.frontends.source_tree import Node, SourceError
from pcc.frontends.prolog.lexer import Scanner
from pcc.frontends.prolog.operators import Operator, OperatorTable, declared_operators, exported_operators
from pcc.frontends.prolog.terms import TermReader

# What may follow a query in a file: its expected answers, which are no clauses.
ANSWER_ATOMS = frozenset(("true", "false", "...", "loops", "instantiation_error"))
ANSWER_FUNCTORS = frozenset((
    ("=", 2), (",", 2), (";", 2), ("|", 2), ("throw", 1), ("error", 2), ("type_error", 2), ("domain_error", 2),
    ("syntax_error", 1), ("representation_error", 1), ("resource_error", 1), ("uninstantiation_error", 1)))


def is_functor(term, name, arity):
    return term.kind == "compound" and term.value == name and len(term.children) == arity


def is_answer(term):
    if term.kind == "atom":
        return term.value in ANSWER_ATOMS
    return term.kind == "compound" and (term.value, len(term.children)) in ANSWER_FUNCTORS


def file_specification(term):
    """The spelling of a use_module/1 file: "library(a/b)", or "a/b" outside the libraries."""
    if is_functor(term, "library", 1):
        return f"library({file_specification(term.children[0])})"
    parts = []
    while is_functor(term, "/", 2) and term.children[1].kind == "atom":
        parts.append(term.children[1].value)
        term = term.children[0]
    if term.kind != "atom":
        raise SourceError(term.position, "a module file must be a name, a path of names or library(...)")
    parts.append(term.value)
    return "/".join(reversed(parts))


class Reader:
    """Reads one file. `libraries` maps the spelling of an imported file to its operators or its text."""

    def __init__(self, text, filename, libraries=None):
        self.scanner = Scanner(text, filename)
        self.libraries = {} if libraries is None else libraries
        self.table = OperatorTable()
        self.terms = TermReader(self.table)
        self.exported = None  # The operators in the module declaration, once it is read.
        self.declared = []  # The operators of the op/3 directives.
        self.unknown = []  # Imported files whose operators nobody supplied.
        self.answers = False  # The clause before was a query or one of its answers.
        self.ended = False  # An `end_of_file.` clause was read.

    def program(self):
        start = self.scanner.source.position(0)
        items = []
        item = self.item()
        while item is not None:
            items.append(item)
            item = self.item()
        return Node("program", start, tuple(self.unknown) or None, items)

    def item(self):
        """The next clause, directive or query as a node, or None at the end."""
        tokens = [] if self.ended else self.scanner.clause()
        if not tokens:
            return None
        try:
            term = self.terms.read(tokens)
        except SourceError as error:
            if not self.unknown:
                raise
            message = str(error).removeprefix(f"{error.position}: ")
            others = f" and {len(self.unknown) - 1} more imported files" if len(self.unknown) > 1 else ""
            raise SourceError(error.position, f"{message}; the operators of {self.unknown[0]}{others} are not known",
                              code="prolog.unsupported.unknown-imported-operators") from None
        position = tokens[0].position
        if term.kind in ("var", "integer", "float"):
            raise SourceError(position, "a clause must be a callable term")
        answers, self.answers = self.answers, False
        if is_functor(term, "?-", 1):
            self.answers = True
            return Node("query", position, None, term.children)
        if answers and is_answer(term):
            self.answers = True
            return Node("answer", position, None, [term])
        if is_functor(term, ":-", 1):
            self.direct(term.children[0])
            return Node("directive", position, None, term.children)
        if is_functor(term, ":-", 2):
            return Node("rule", position, None, term.children)
        if is_functor(term, "-->", 2):
            return Node("grammar_rule", position, None, term.children)
        if term.kind == "atom" and term.value == "end_of_file":
            self.ended = True
            return Node("end_of_file", position)
        return Node("fact", position, None, [term])

    def direct(self, goal):
        """Apply a directive that changes how the rest of the file reads. No other goal runs."""
        if goal.kind in ("var", "integer", "float"):
            raise SourceError(goal.position, "a directive must be a callable term")
        if is_functor(goal, "op", 3):
            operators = declared_operators(goal)
            self.declared.extend(operators)
            self.declare(operators, goal.position)
        elif is_functor(goal, "module", 2):
            self.exported = exported_operators(goal.children[1])
            self.declare(self.exported, goal.position)
        elif is_functor(goal, "use_module", 1) or is_functor(goal, "use_module", 2):
            self.use_module(goal)
        elif is_functor(goal, "set_prolog_flag", 2):
            flag, value = goal.children
            if flag.kind == "atom" and flag.value == "double_quotes":
                if value.kind != "atom" or value.value not in ("chars", "codes", "atom"):
                    raise SourceError(value.position, "the flag double_quotes must be chars, codes or atom")
                self.terms.double_quotes = value.value

    def declare(self, operators, position):
        for operator in operators:
            other = {"infix": self.table.postfix, "postfix": self.table.infix, "prefix": {}}[operator.fixity()]
            if operator.priority and operator.name in other:
                raise SourceError(position, f"{operator.name} cannot be both an infix and a postfix operator")
            self.table.add(operator)

    def use_module(self, goal):
        specification = file_specification(goal.children[0])
        wanted = None
        if len(goal.children) == 2:
            wanted = exported_operators(goal.children[1])
            if not wanted and not is_empty_list(goal.children[1]):
                return  # Only predicates are imported.
        known = self.imported_operators(specification)
        if known is None:
            if wanted is None:
                self.unknown.append(specification)
            else:
                self.declare(wanted, goal.position)  # The import list says what they are.
        elif wanted is None:
            self.declare(known, goal.position)
        elif wanted:
            self.declare([operator for operator in known if operator in wanted], goal.position)
        else:
            for operator in known:  # use_module(File, []) takes an import back.
                self.table.remove(operator)

    def imported_operators(self, specification):
        source = self.libraries.get(specification)
        if source is None:
            return None
        if isinstance(source, str):
            return module_operators(source, specification)
        return [entry if isinstance(entry, Operator) else Operator(*entry) for entry in source]


def is_empty_list(term):
    return term.kind == "atom" and term.value == "[]"


def module_operators(text, filename):
    """The operators that importing this file declares: those that its module declaration exports.

    A file without a module declaration gives the operators of its own directives.
    """
    reader = Reader(text, filename)
    while reader.exported is None and reader.item() is not None:
        pass
    return reader.declared if reader.exported is None else reader.exported
