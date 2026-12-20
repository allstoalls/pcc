"""Render literal UTF-8 C/C++ configuration headers for source builds.

The caller owns feature detection. Only explicit -D values are visible.
No project scripts, shell, environment or recursive expansion are involved.
"""

import sys


def _identifier(name):
    if not name or "0" <= name[0] <= "9":
        return False
    for c in name:
        if not ("A" <= c <= "Z" or "a" <= c <= "z" or "0" <= c <= "9" or c == "_"):
            return False
    return True


def _substitute(line, values):
    if "@" not in line and "${" not in line:
        return line
    pieces = []
    pos = 0
    start = 0
    while pos < len(line):
        if line[pos] == "@":
            end = line.find("@", pos + 1)
            if end < 0 or not _identifier(line[pos + 1:end]):
                pos += 1
                continue
            key = line[pos + 1:end]
        elif line.startswith("${", pos):
            end = line.find("}", pos + 2)
            if end < 0 or not _identifier(line[pos + 2:end]):
                raise ValueError("expected a literal variable name")
            key = line[pos + 2:end]
        else:
            pos += 1
            continue
        pieces.append(line[start:pos])
        pieces.append(values.get(key, ""))
        pos = end + 1
        start = pos
    pieces.append(line[start:])
    return "".join(pieces)


def _directive(line, values):
    body = line.lstrip(" \t")
    if not body.startswith("#"):
        return line
    directive = body[1:].lstrip(" \t")
    if not directive.startswith("cmakedefine"):
        return line
    fields = directive.split()
    keyword = fields[0]
    if keyword not in ("cmakedefine", "cmakedefine01"):
        raise ValueError("unsupported configuration directive")
    if len(fields) < 2 or not _identifier(fields[1]):
        raise ValueError("expected a literal macro name")
    key = fields[1]
    value = values.get(key, "")
    enabled = (value.upper() not in ("", "0", "OFF", "NO", "FALSE", "N", "IGNORE")
               and value != "NOTFOUND" and not value.endswith("-NOTFOUND"))
    prefix = line[:len(line) - len(directive)]
    definition = prefix + "define" + directive[len(keyword):]
    if keyword == "cmakedefine01":
        return definition + (" 1" if enabled else " 0")
    if not enabled:
        return "/* #undef " + key + " */"
    return definition


def configure_header(source, values):
    """Expand #cmakedefine, #cmakedefine01, @NAME@ and ${NAME} once."""
    for name, value in values.items():
        if not _identifier(name) or "\n" in value or "\r" in value or "\x00" in value:
            raise ValueError("expected a single-line NAME=VALUE")
    if "\x00" in source:
        raise ValueError("expected a text header")
    lines = source.replace("\r\n", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    output = []
    for line in lines:
        output.append(_substitute(_directive(line, values), values) + "\n")
    return "".join(output)


def main(argv):
    try:
        if not argv:
            raise ValueError("expected TEMPLATE [-DNAME[=VALUE] ...]")
        values = {}
        for arg in argv[1:]:
            if not arg.startswith("-D"):
                raise ValueError("expected -DNAME[=VALUE]")
            item = arg[2:].split("=", 1)
            values[item[0]] = item[1] if len(item) == 2 else "1"
        with open(argv[0], "r", encoding="utf-8") as stream:
            result = configure_header(stream.read(), values)
    except (OSError, ValueError) as exc:
        sys.stderr.write("PCC-PKG-CONFIGURE-HEADER " + str(exc) + "\n")
        return 2
    sys.stdout.write(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
