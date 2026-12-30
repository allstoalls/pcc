"""The TypeScript runtime's RegExp class, compiled only for programs that use it.

For each alternative, work backwards over its terms. At each input position
keep the end of the preferred match of the remaining terms, or -1. A repeat
consults the next input position of its own row. Two rows suffice, even for
ambiguous repetitions. No host regular expression engine participates.
"""

SOURCE = r"""
class RegExp {
  #source
  #flags = ""
  #choices = []

  constructor(pattern = "", flags) {
    if (pattern instanceof RegExp) {
      if (flags === undefined) flags = pattern.flags
      pattern = pattern.source
    }
    const text = String(pattern)
    flags = flags === undefined ? "" : String(flags)
    for (const flag of flags) {
      if (!"dgimsuvy".includes(flag) || flags.indexOf(flag) !== flags.lastIndexOf(flag))
        throw new SyntaxError("Invalid regular expression flags")
      if (!"gmsy".includes(flag)) $unsupported("regular-expression: unsupported flags")
    }
    for (const flag of "gmsy") if (flags.includes(flag)) this.#flags += flag
    Object.defineProperty(this, "lastIndex", {value: 0, writable: true})
    this.#source = text === "" ? "(?:)" : text
    const cursor = {i: 0}
    let terms = []
    this.#choices.push(terms)
    if (text === "(?:)") return
    while (cursor.i < text.length) {
      const c = text[cursor.i++]
      if (c === "|") {
        terms = []
        this.#choices.push(terms)
        continue
      }
      if (c === "^" || c === "$") { terms.push({assertion: c}); continue }
      if (c === "\\" && (text[cursor.i] === "b" || text[cursor.i] === "B")) {
        terms.push({assertion: text[cursor.i++]})
        continue
      }
      if ("*+?".includes(c)) throw new SyntaxError("Nothing to repeat")
      if ("(){}".includes(c)) $unsupported("regular-expression: groups and counted repetitions")
      const term = {ranges: [], negate: false, dot: c === ".", repeat: "", lazy: false}
      if (c === "[") {
        if (text[cursor.i] === "^") { term.negate = true; cursor.i++ }
        while (cursor.i < text.length && text[cursor.i] !== "]") {
          const start = this.#character(text, cursor)
          if (text[cursor.i] === "-" && cursor.i + 1 < text.length && text[cursor.i + 1] !== "]") {
            cursor.i++
            const end = this.#character(text, cursor)
            if (typeof start !== "number" || typeof end !== "number")
              $unsupported("regular-expression: character class escape in a range")
            if (end < start) throw new SyntaxError("Invalid character range")
            term.ranges.push([start, end])
          } else term.ranges.push([start, start])
        }
        if (cursor.i === text.length) throw new SyntaxError("Unterminated character class")
        cursor.i++
      } else if (!term.dot) {
        cursor.i--
        const value = this.#character(text, cursor)
        term.ranges.push([value, value])
      }
      const repeat = text[cursor.i]
      if (repeat === "*" || repeat === "+" || repeat === "?") {
        cursor.i++
        term.repeat = repeat
        if (text[cursor.i] === "?") { cursor.i++; term.lazy = true }
      }
      terms.push(term)
    }
  }

  #character(text, cursor) {
    const c = text[cursor.i++]
    if (c !== "\\") return c.charCodeAt(0)
    if (cursor.i === text.length) throw new SyntaxError("Trailing backslash")
    const escape = text[cursor.i++]
    if ("dDwWsS".includes(escape)) return escape
    const control = "bfnrtv".indexOf(escape)
    if (control >= 0) return [8, 12, 10, 13, 9, 11][control]
    if (escape === "x" || escape === "u") {
      const count = escape === "x" ? 2 : 4
      let n = 0
      for (let j = 0; j < count; ++j) {
        if (cursor.i >= text.length) $unsupported("regular-expression: incomplete escape")
        const digit = "0123456789abcdef".indexOf(text[cursor.i++].toLowerCase())
        if (digit < 0) $unsupported("regular-expression: non-hexadecimal escape")
        n = n * 16 + digit
      }
      return n
    }
    if ("0123456789ckpP".includes(escape)) $unsupported("regular-expression: back reference or character escape")
    return escape.charCodeAt(0)
  }

  get source() { return this.#source }
  get flags() { return this.#flags }
  get global() { return this.#flags.includes("g") }
  get multiline() { return this.#flags.includes("m") }
  get dotAll() { return this.#flags.includes("s") }
  get sticky() { return this.#flags.includes("y") }
  get hasIndices() { return false }
  get ignoreCase() { return false }
  get unicode() { return false }
  get unicodeSets() { return false }
  toString() { return "/" + this.source + "/" + this.flags }

  #line(n) { return n === 10 || n === 13 || n === 8232 || n === 8233 }
  #word(n) {
    return (n >= 48 && n <= 57) || (n >= 65 && n <= 90) || (n >= 97 && n <= 122) || n === 95
  }
  #matches(term, n) {
    if (term.dot) return this.dotAll || !this.#line(n)
    for (const range of term.ranges) {
      const a = range[0]
      let ok
      if (typeof a === "number") ok = n >= a && n <= range[1]
      else {
        if (a === "w" || a === "W") ok = this.#word(n)
        else if (a === "d" || a === "D") ok = n >= 48 && n <= 57
        else ok = (n >= 9 && n <= 13) || n === 32 || n === 160 || n === 5760 ||
                  (n >= 8192 && n <= 8202) || n === 8232 || n === 8233 || n === 8239 ||
                  n === 8287 || n === 12288 || n === 65279
        if (a === "W" || a === "D" || a === "S") ok = !ok
      }
      if (ok) return !term.negate
    }
    return term.negate
  }
  #assertion(a, s, i) {
    if (a === "^") return i === 0 || (this.multiline && this.#line(s.charCodeAt(i - 1)))
    if (a === "$") return i === s.length || (this.multiline && this.#line(s.charCodeAt(i)))
    const boundary = this.#word(s.charCodeAt(i - 1)) !== this.#word(s.charCodeAt(i))
    return a === "b" ? boundary : !boundary
  }

  exec(input) {
    const s = String(input)
    const stateful = this.global || this.sticky
    const offset = Math.max(0, Math.floor(+this.lastIndex)) || 0
    const start = stateful ? offset : 0
    let at = s.length + 1, end = -1
    if (start <= s.length) {
      for (const terms of this.#choices) {
        let next = [], row = []
        for (let i = 0; i <= s.length; ++i) { next.push(i); row.push(-1) }
        for (let j = terms.length - 1; j >= 0; --j) {
          const term = terms[j]
          for (let i = s.length; i >= start; --i) {
            if (term.assertion) {
              row[i] = this.#assertion(term.assertion, s, i) ? next[i] : -1
              continue
            }
            let take = -1
            if (i < s.length && this.#matches(term, s.charCodeAt(i))) {
              take = next[i + 1]
              if ((term.repeat === "+" || term.repeat === "*") && row[i + 1] >= 0 &&
                  (!term.lazy || take < 0)) take = row[i + 1]
            }
            const skip = term.repeat === "?" || term.repeat === "*" ? next[i] : -1
            row[i] = (take < 0 || (term.lazy && skip >= 0)) ? skip : take
          }
          const swap = row
          row = next
          next = swap
        }
        for (let i = start; i < at && (!this.sticky || i === start); ++i) {
          if (next[i] >= 0) { at = i; end = next[i]; break }
        }
        if (at === start) break
      }
    }
    if (stateful) this.lastIndex = end < 0 ? 0 : end
    if (end < 0) return null
    const result = [s.slice(at, end)]
    result.index = at
    result.input = s
    result.groups = undefined
    return result
  }

  test(input) { return this.exec(String(input)) !== null }
}
"""
