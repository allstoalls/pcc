'''The TypeScript runtime's RegExp class, compiled only for programs that use it.

`Reader` turns the text of a pattern into a tree by the grammar of ECMA-262,
with the older forms of its Annex B for patterns without the flag `u`. `Writer`
turns the tree into the instructions of `runtime_regexp_match.py`. A pattern
with the same flags is compiled once. No host regular expression engine
participates.
'''

SOURCE = r'''
const END = 1114111, WITHOUT_LIMIT = 4294967295
const DIGIT = [48, 57], WORD = [48, 57, 65, 90, 95, 95, 97, 122]
const SPACE = [9, 13, 32, 32, 160, 160, 5760, 5760, 8192, 8202, 8232, 8233, 8239, 8239, 8287, 8287, 12288, 12288,
  65279, 65279]
const LINE = [10, 10, 13, 13, 8232, 8233]

function inverted(ranges) {
  const found = []
  let next = 0
  for (let k = 0; k < ranges.length; k += 2) {
    if (ranges[k] > next) found.push(next, ranges[k] - 1)
    next = ranges[k + 1] + 1
  }
  if (next <= END) found.push(next, END)
  return found
}

function ordered(ranges) {
  // The same set with its ranges in order and apart.
  const pairs = []
  for (let k = 0; k < ranges.length; k += 2) pairs.push([ranges[k], ranges[k + 1]])
  pairs.sort((a, b) => a[0] - b[0])
  const found = []
  for (const [low, high] of pairs) {
    const last = found.length - 1
    if (last > 0 && low <= found[last] + 1) { if (high > found[last]) found[last] = high }
    else found.push(low, high)
  }
  return found
}

class Reader {
  constructor(text, flags) {
    this.text = text
    this.flags = flags
    this.unicode = flags.includes("u")
    this.at = 0
    this.opened = 0
    this.names = []
    this.references = []
    this.total = 0
    this.named = this.unicode
    let inside = false
    for (let i = 0; i < text.length; i++) {
      const c = text[i]
      if (c === "\\") i++
      else if (c === "[") inside = true
      else if (c === "]") inside = false
      else if (c === "(" && !inside) {
        const name = text[i + 1] === "?" && text[i + 2] === "<" && text[i + 3] !== "=" && text[i + 3] !== "!"
        if (name) this.named = true
        if (name || text[i + 1] !== "?") this.total++
      }
    }
  }

  fail(message) {
    throw new SyntaxError("Invalid regular expression: /" + this.text + "/" + this.flags + ": " + message)
  }

  read() {
    const tree = this.choice()
    if (this.at < this.text.length) this.fail("Unmatched ')'")
    for (const reference of this.references) {
      const found = this.names.find(pair => pair[0] === reference.name)
      if (found === undefined) this.fail("Invalid named capture referenced")
      reference.index = found[1]
    }
    return tree
  }

  take(part) {
    if (!this.text.startsWith(part, this.at)) return false
    this.at += part.length
    return true
  }

  point() {
    const c = this.unicode ? this.text.codePointAt(this.at) : this.text.charCodeAt(this.at)
    this.at += c > 65535 ? 2 : 1
    return c
  }

  choice() {
    const items = [this.sequence()]
    while (this.take("|")) items.push(this.sequence())
    return items.length === 1 ? items[0] : { kind: "choice", items }
  }

  sequence() {
    const items = []
    while (this.at < this.text.length && this.text[this.at] !== "|" && this.text[this.at] !== ")") {
      const first = this.opened
      const item = this.term()
      const repeats = item.kind !== "line" && item.kind !== "edge" && !item.fixed
      items.push(repeats ? this.repeated(item, first) : item)
      if (item.fixed && this.isQuantifier()) this.fail("Invalid quantifier")
    }
    return items.length === 1 ? items[0] : { kind: "sequence", items }
  }

  repeated(body, first) {
    const c = this.text[this.at]
    let min = 0, max = WITHOUT_LIMIT
    if (c === "*" || c === "+" || c === "?") {
      this.at++
      if (c === "+") min = 1
      if (c === "?") max = 1
    } else {
      const counts = c === "{" ? this.counts() : null
      if (counts === null) return body
      min = counts[0]
      max = counts[1]
      if (min > max) this.fail("numbers out of order in {} quantifier")
    }
    return { kind: "repeat", body, min, max, lazy: this.take("?"), first, last: this.opened }
  }

  isQuantifier() {
    const c = this.text[this.at]
    return c === "*" || c === "+" || c === "?" || c === "{" && this.counts(true) !== null
  }

  counts(asked = false) {
    // What `{2}`, `{2,}` or `{2,3}` says, or null if the brace is a character.
    const start = this.at++
    const min = this.number()
    let max = min
    if (min >= 0 && this.take(",")) {
      max = this.number()
      if (max < 0) max = WITHOUT_LIMIT
    }
    if (min >= 0 && this.take("}")) return [min, max]
    if (this.unicode && !asked) this.fail("Incomplete quantifier")
    this.at = start
    return null
  }

  number() {
    let value = -1
    while (this.at < this.text.length && this.isDigit(this.text.charCodeAt(this.at))) {
      value = (value < 0 ? 0 : value * 10) + this.text.charCodeAt(this.at++) - 48
      if (value > WITHOUT_LIMIT) value = WITHOUT_LIMIT
    }
    return value
  }

  isDigit(c) { return c >= 48 && c <= 57 }

  term() {
    const c = this.text[this.at]
    if (c === "^" || c === "$") { this.at++; return { kind: "line", end: c === "$" } }
    if (c === "(") return this.group()
    if (c === ".") {
      this.at++
      return { kind: "set", ranges: this.flags.includes("s") ? [0, END] : inverted(LINE), negated: false }
    }
    if (c === "[") return this.set()
    if (this.isQuantifier()) this.fail("Nothing to repeat")
    if (this.unicode && (c === "{" || c === "}" || c === "]")) this.fail("Lone quantifier brackets")
    if (c === "\\") return this.escape()
    return { kind: "character", value: this.point() }
  }

  group() {
    this.at++
    let index = 0
    if (this.take("?")) {
      for (const [mark, back, negated] of [["=", false, false], ["!", false, true], ["<=", true, false],
        ["<!", true, true]]) if (this.take(mark)) {
        const first = this.opened
        const body = this.closed()
        return { kind: "look", body, back, negated, fixed: back || this.unicode, first, last: this.opened }
      }
      if (this.take("<")) {
        index = ++this.opened
        const name = this.name()
        if (this.names.some(pair => pair[0] === name)) this.fail("Duplicate capture group name")
        this.names.push([name, index])
      } else if (!this.take(":")) this.fail("Invalid group")
    } else index = ++this.opened
    const body = this.closed()
    return index === 0 ? { kind: "sequence", items: [body] } : { kind: "group", body, index }
  }

  closed() {
    const body = this.choice()
    if (!this.take(")")) this.fail("Unterminated group")
    return body
  }

  name() {
    const end = this.text.indexOf(">", this.at)
    const name = end < 0 ? "" : this.text.slice(this.at, end)
    if (name === "" || this.isDigit(name.charCodeAt(0))) this.fail("Invalid capture group name")
    for (const c of name) {
      const unit = c.charCodeAt(0)
      if (c === "\\") $unsupported("regular-expression: an escape in the name of a group")
      if (unit < 128 && c !== "$" && !WORD.some((low, k) => k % 2 === 0 && unit >= low && unit <= WORD[k + 1]))
        this.fail("Invalid capture group name")
    }
    this.at = end + 1
    return name
  }

  escape() {
    // Outside of a class.
    const next = this.text[this.at + 1]
    if (next === undefined) this.fail("\\ at end of pattern")
    if (next === "b" || next === "B") { this.at += 2; return { kind: "edge", negated: next === "B" } }
    if (next >= "1" && next <= "9") {
      const start = this.at++
      const index = this.number()
      if (index <= this.total) return { kind: "back", index }
      if (this.unicode) this.fail("Invalid escape")
      this.at = start
    }
    if (next === "k" && this.named) {
      this.at += 2
      if (!this.take("<")) this.fail("Invalid named reference")
      const reference = { kind: "back", name: this.name(), index: 0 }
      this.references.push(reference)
      return reference
    }
    this.at++
    const ranges = this.shorthand()
    return ranges !== null ? { kind: "set", ranges, negated: false } :
      { kind: "character", value: this.character(false) }
  }

  shorthand() {
    // The set of `\d`, `\s`, `\w` or their opposite, or null. The backslash is read already.
    const c = this.text[this.at]
    if (this.unicode && (c === "p" || c === "P")) $unsupported("regular-expression: a property of Unicode")
    const small = c === undefined ? "" : c.toLowerCase()
    if (small !== "d" && small !== "s" && small !== "w") return null
    this.at++
    const ranges = small === "d" ? DIGIT : small === "s" ? SPACE : this.words()
    return c === small ? ranges : inverted(ranges)
  }

  words() {
    return this.unicode && this.flags.includes("i") ? ordered([...WORD, 383, 383, 8490, 8490]) : WORD
  }

  character(inside) {
    // The character of an escape after its backslash.
    const c = this.text[this.at]
    const control = "fnrtv".indexOf(c)
    if (control >= 0) { this.at++; return [12, 10, 13, 9, 11][control] }
    if (inside && c === "b") { this.at++; return 8 }
    if (c === "x" || c === "u") return this.coded(c)
    if (c === "c") {
      const letter = this.text.charCodeAt(this.at + 1)
      const named = letter >= 65 && letter <= 90 || letter >= 97 && letter <= 122
      if (named || inside && !this.unicode && (this.isDigit(letter) || letter === 95)) {
        this.at += 2
        return letter % 32
      }
      if (this.unicode) this.fail("Invalid Unicode escape")
      return 92
    }
    if (c >= "0" && c <= "9") {
      const more = this.isDigit(this.text.charCodeAt(this.at + 1))
      if (this.unicode && (c !== "0" || more)) this.fail(inside ? "Invalid class escape" : "Invalid decimal escape")
      if (c < "8") {
        let value = 0
        for (let k = 0; k < 3; k++) {
          const digit = this.text.charCodeAt(this.at) - 48
          if (!(digit >= 0 && digit < 8) || value * 8 + digit > 255) break
          value = value * 8 + digit
          this.at++
        }
        return value
      }
    }
    if (this.unicode && !"^$\\.*+?()[]{}|/".includes(c) && !(inside && c === "-")) this.fail("Invalid escape")
    return this.point()
  }

  coded(c) {
    const start = this.at++
    let value = -1
    if (c === "u" && this.unicode && this.take("{")) {
      const end = this.text.indexOf("}", this.at)
      value = end <= this.at ? -1 : this.hexadecimal(end - this.at)
      if (value < 0 || value > END) this.fail("Invalid Unicode escape")
      this.at++
      return value
    }
    value = this.hexadecimal(c === "x" ? 2 : 4)
    if (value >= 0) {
      if (this.unicode && value >> 10 === 54 && this.text.startsWith("\\u", this.at)) {
        const back = this.at
        this.at += 2
        const low = this.hexadecimal(4)
        if (low >> 10 === 55) return (value - 55296) * 1024 + low - 56320 + 65536
        this.at = back
      }
      return value
    }
    if (this.unicode) this.fail(c === "x" ? "Invalid escape" : "Invalid Unicode escape")
    this.at = start + 1
    return c.charCodeAt(0)
  }

  hexadecimal(count) {
    let value = 0
    if (this.at + count > this.text.length) return -1
    for (let k = 0; k < count; k++) {
      const digit = "0123456789abcdef".indexOf(this.text[this.at + k].toLowerCase())
      if (digit < 0) return -1
      value = value * 16 + digit
      if (value > END) return -1
    }
    this.at += count
    return value
  }

  set() {
    this.at++
    const negated = this.take("^")
    const ranges = []
    while (this.text[this.at] !== "]") {
      const low = this.member()
      if (this.text[this.at] === "-" && this.at + 1 < this.text.length && this.text[this.at + 1] !== "]") {
        this.at++
        const high = this.member()
        if (typeof low === "number" && typeof high === "number") {
          if (low > high) this.fail("Range out of order in character class")
          ranges.push(low, high)
          continue
        }
        if (this.unicode) this.fail("Invalid character class")
        ranges.push(45, 45)
        this.include(ranges, high)
      }
      this.include(ranges, low)
    }
    this.at++
    return { kind: "set", ranges: ordered(ranges), negated }
  }

  include(ranges, member) {
    if (typeof member === "number") ranges.push(member, member)
    else ranges.push(...member)
  }

  member() {
    if (this.at >= this.text.length) this.fail("Unterminated character class")
    if (this.text[this.at] !== "\\") return this.point()
    this.at++
    if (this.at >= this.text.length) this.fail("\\ at end of pattern")
    const ranges = this.shorthand()
    return ranges !== null ? ranges : this.character(true)
  }
}

class Writer {
  constructor(flags, groups) {
    this.code = []
    this.tables = []
    this.places = []
    this.multiline = flags.includes("m") ? 1 : 0
    this.same = flags.includes("i") ? 1 : 0
    this.unicode = flags.includes("u")
    this.slots = groups * 2 + 2
  }

  write(node, back) {
    const code = this.code
    const kind = node.kind
    if (kind === "sequence") {
      const items = node.items
      for (let k = 0; k < items.length; k++) this.write(items[back ? items.length - 1 - k : k], back)
    } else if (kind === "character") {
      const other = this.same ? this.cases([node.value, node.value]) : null
      if (other !== null && (other.length > 2 || node.value > 127)) this.set(back ? 4 : 3, other, false)
      else code.push(back ? 2 : 1, node.value)
    } else if (kind === "set") this.set(back ? 4 : 3, node.ranges, node.negated)
    else if (kind === "choice") this.choice(node.items, back)
    else if (kind === "group") {
      code.push(8, node.index * 2 + (back ? 1 : 0))
      this.write(node.body, back)
      code.push(8, node.index * 2 + (back ? 0 : 1))
    } else if (kind === "repeat") this.repeat(node, back)
    else if (kind === "line") code.push(node.end ? 11 : 10, this.multiline)
    else if (kind === "edge") {
      code.push(12)
      this.table(this.unicode && this.same ? ordered([...WORD, 383, 383, 8490, 8490]) : WORD, false)
      code.push(node.negated ? 1 : 0)
    } else if (kind === "back") code.push(9, node.index * 2, back ? 1 : 0, this.same)
    else {
      code.push(13, node.negated ? 1 : 0, 0)
      const place = code.length - 1
      this.write(node.body, node.back)
      code.push(14)
      code[place] = code.length
    }
  }

  choice(items, back) {
    const code = this.code
    const ends = []
    for (let k = 0; k < items.length; k++) {
      if (k === items.length - 1) { this.write(items[k], back); break }
      code.push(6, code.length + 3, 0)
      const other = code.length - 1
      this.write(items[k], back)
      code.push(7, 0)
      ends.push(code.length - 1)
      code[other] = code.length
    }
    for (const place of ends) code[place] = code.length
  }

  repeat(node, back) {
    const { body, min, max, first, last } = node
    const code = this.code
    const lazy = node.lazy ? 1 : 0
    if (max === 0) return
    const single = body.kind === "set" ? body : body.kind === "character" ?
      { ranges: [body.value, body.value], negated: false } : null
    if (single !== null && !back) {
      this.set(5, single.ranges, single.negated)
      code.push(min, max, lazy)
      return
    }
    if (min === 0 && first === last && (max === 1 || max === WITHOUT_LIMIT) && this.least(body) > 0) {
      const start = code.length
      code.push(6, 0, 0)
      this.write(body, back)
      if (max !== 1) code.push(7, start)
      code[start + 1 + lazy] = start + 3
      code[start + 2 - lazy] = code.length
      return
    }
    const slot = this.slots
    this.slots += 2
    code.push(15, slot)
    const start = code.length
    code.push(16, slot, min, max, lazy, 0)
    code.push(17, slot, first * 2 + 2, last * 2 + 2)
    this.write(body, back)
    code.push(18, slot, min, start)
    code[start + 5] = code.length
  }

  least(node) {
    // 0 if the node can match nothing, otherwise more.
    const kind = node.kind
    if (kind === "character" || kind === "set") return 1
    if (kind === "sequence") return node.items.some(item => this.least(item) > 0) ? 1 : 0
    if (kind === "choice") return node.items.every(item => this.least(item) > 0) ? 1 : 0
    if (kind === "group") return this.least(node.body)
    return kind === "repeat" && node.min > 0 ? this.least(node.body) : 0
  }

  cases(ranges) {
    // A set with both cases of its letters in ASCII.
    const more = [...ranges]
    for (let k = 0; k < ranges.length; k += 2) {
      for (const [low, high, move] of [[65, 90, 32], [97, 122, -32]]) {
        const from = Math.max(low, ranges[k]), to = Math.min(high, ranges[k + 1])
        if (from <= to) more.push(from + move, to + move)
      }
    }
    if (this.unicode) for (const [letter, sign] of [[115, 383], [107, 8490]]) {
      const has = (c) => more.some((low, k) => k % 2 === 0 && c >= low && c <= more[k + 1])
      if (has(letter) || has(sign)) more.push(letter, letter, letter - 32, letter - 32, sign, sign)
    }
    return ordered(more)
  }

  set(op, ranges, negated) {
    this.code.push(op)
    this.table(this.same ? this.cases(ranges) : ranges, negated)
  }

  table(ranges, negated) {
    const masks = [0, 0, 0, 0]
    const rest = []
    for (let k = 0; k < ranges.length; k += 2) {
      for (let c = ranges[k]; c <= ranges[k + 1] && c < 128; c++) masks[c >> 5] += 2 ** (c & 31)
      if (ranges[k + 1] > 127) rest.push(ranges[k], ranges[k + 1])
    }
    const words = negated ? masks.map(mask => 4294967295 - mask) : masks
    const careful = this.same && rest.length > 0 ? 1 : 0
    this.tables.push([...words, negated ? 1 : 0, careful, rest.length, ...rest])
    this.places.push(this.code.length)
    this.code.push(0)
  }

  finish() {
    // Put the tables after the instructions.
    this.code.push(14)
    for (let k = 0; k < this.tables.length; k++) {
      this.code[this.places[k]] = this.code.length
      this.code.push(...this.tables[k])
    }
    return this.code
  }
}

const compiled = new Map()

function compile(pattern, flags) {
  const key = flags + "/" + pattern
  const known = compiled.get(key)
  if (known !== undefined) return known
  const reader = new Reader(pattern, flags)
  const tree = reader.read()
  const writer = new Writer(flags, reader.total)
  writer.write(tree, false)
  const made = { code: writer.finish(), slots: writer.slots, groups: reader.total, names: reader.names }
  if (compiled.size >= 1000) compiled.clear()
  compiled.set(key, made)
  return made
}

function next(text, at, unicode) {
  return at + (unicode && text.codePointAt(at) > 65535 ? 2 : 1)
}

class RegExp {
  #source
  #flags = ""
  #program
  #global
  #sticky
  #unicode

  constructor(pattern, flags) {
    if (pattern instanceof RegExp) {
      if (flags === undefined) flags = pattern.flags
      pattern = pattern.source
    }
    const text = pattern === undefined ? "" : String(pattern)
    const given = flags === undefined ? "" : String(flags)
    for (let k = 0; k < given.length; k++)
      if (!"dgimsuvy".includes(given[k]) || given.indexOf(given[k]) !== k)
        throw new SyntaxError("Invalid flags supplied to RegExp constructor '" + given + "'")
    if (given.includes("v")) $unsupported("regular-expression: the flag 'v'")
    for (const flag of "dgimsuy") if (given.includes(flag)) this.#flags += flag
    this.#source = text
    this.#program = compile(text, this.#flags)
    this.#global = given.includes("g")
    this.#sticky = given.includes("y")
    this.#unicode = given.includes("u")
    Object.defineProperty(this, "lastIndex", { value: 0, writable: true })
    $mark(this, 16)
  }

  get source() {
    const text = this.#source
    if (text === "") return "(?:)"
    if (!text.includes("/") && !text.includes("\n") && !text.includes("\r")) return text
    let found = "", inside = false
    for (let i = 0; i < text.length; i++) {
      const c = text[i]
      if (c === "\\") { found += c + text[++i]; continue }
      if (c === "[") inside = true
      if (c === "]") inside = false
      found += c === "/" && !inside ? "\\/" : c === "\n" ? "\\n" : c === "\r" ? "\\r" : c
    }
    return found
  }
  get flags() { return this.#flags }
  get global() { return this.#global }
  get multiline() { return this.#flags.includes("m") }
  get dotAll() { return this.#flags.includes("s") }
  get sticky() { return this.#sticky }
  get hasIndices() { return this.#flags.includes("d") }
  get ignoreCase() { return this.#flags.includes("i") }
  get unicode() { return this.#unicode }
  get unicodeSets() { return false }
  toString() { return "/" + this.source + "/" + this.flags }

  #find(text, start, sticky) {
    return $regexp_find(this.#program.code, text, start, sticky ? 1 : 0, this.#program.slots, this.#unicode ? 1 : 0)
  }

  #step(text) {
    // The slots of the next match, or null. It reads and writes `lastIndex` as `exec` does.
    const stateful = this.#global || this.#sticky
    const given = Math.trunc(Number(this.lastIndex))
    const start = stateful && given > 0 ? given : 0
    const slots = start > text.length ? null : this.#find(text, start, this.#sticky)
    if (stateful) this.lastIndex = slots === null ? 0 : slots[1]
    return slots
  }

  #captures(text, slots) {
    const found = []
    for (let k = 0; k <= this.#program.groups; k++)
      found.push(slots[2 * k + 1] < 0 || slots[2 * k] < 0 ? undefined : text.slice(slots[2 * k], slots[2 * k + 1]))
    return found
  }

  #groups(values) {
    if (this.#program.names.length === 0) return undefined
    const found = Object.create(null)
    for (const [name, index] of this.#program.names) found[name] = values[index]
    return found
  }

  #result(text, slots) {
    const result = this.#captures(text, slots)
    result.index = slots[0]
    result.input = text
    result.groups = this.#groups(result)
    if (this.#flags.includes("d")) {
      const indices = result.map((value, k) => value === undefined ? undefined : [slots[2 * k], slots[2 * k + 1]])
      indices.groups = this.#groups(indices)
      result.indices = indices
    }
    return result
  }

  exec(input) {
    const text = String(input)
    const slots = this.#step(text)
    return slots === null ? null : this.#result(text, slots)
  }

  test(input) { return this.#step(String(input)) !== null }

  [Symbol.match](input) {
    const text = String(input)
    if (!this.#global) return this.exec(text)
    const found = []
    for (const slots of this.#all(text)) found.push(text.slice(slots[0], slots[1]))
    return found.length === 0 ? null : found
  }

  #all(text) {
    const found = []
    let at = 0
    this.lastIndex = 0
    while (at <= text.length) {
      const slots = this.#find(text, at, this.#sticky)
      if (slots === null) break
      found.push(slots)
      at = slots[1] === slots[0] ? next(text, slots[1], this.#unicode) : slots[1]
    }
    return found
  }

  [Symbol.matchAll](input) {
    const copy = new RegExp(this, this.flags)
    copy.lastIndex = this.lastIndex
    return copy.#matches(String(input))
  }

  *#matches(text) {
    while (true) {
      const slots = this.#step(text)
      if (slots === null) return
      if (slots[1] === slots[0]) this.lastIndex = next(text, slots[1], this.#unicode)
      yield this.#result(text, slots)
      if (!this.#global) return
    }
  }

  [Symbol.search](input) {
    const slots = this.#find(String(input), 0, this.#sticky)
    return slots === null ? -1 : slots[0]
  }

  [Symbol.replace](input, by) {
    const text = String(input)
    const change = typeof by === "function" ? by : String(by)
    const plain = typeof change === "string" && !change.includes("$")
    const first = this.#global ? null : this.#step(text)
    const all = this.#global ? this.#all(text) : first === null ? [] : [first]
    if (all.length === 0) return text
    const parts = []
    let start = 0
    for (const slots of all) {
      parts.push(text.slice(start, slots[0]))
      start = slots[1]
      if (plain) parts.push(change)
      else {
        const values = this.#captures(text, slots)
        const groups = this.#groups(values)
        if (typeof change === "string") parts.push(this.#expand(change, text, slots, values, groups))
        else parts.push(String(groups === undefined ? change(...values, slots[0], text) :
          change(...values, slots[0], text, groups)))
      }
    }
    parts.push(text.slice(start))
    return parts.join("")
  }

  #expand(change, text, slots, values, groups) {
    let found = "", i = 0
    while (true) {
      const at = change.indexOf("$", i)
      if (at < 0) return found + change.slice(i)
      found += change.slice(i, at)
      const c = change[at + 1]
      i = at + 2
      if (c === "$") found += "$"
      else if (c === "&") found += values[0]
      else if (c === "`") found += text.slice(0, slots[0])
      else if (c === "'") found += text.slice(slots[1])
      else if (c === "<" && groups !== undefined && change.indexOf(">", i) >= 0) {
        const end = change.indexOf(">", i)
        const value = groups[change.slice(i, end)]
        if (value !== undefined) found += String(value)
        i = end + 1
      } else {
        const one = c >= "0" && c <= "9" ? Number(c) : -1
        const second = change[at + 2]
        const two = one >= 0 && second >= "0" && second <= "9" ? one * 10 + Number(second) : -1
        const index = two > 0 && two < values.length ? two : one
        if (index > 0 && index < values.length) {
          if (index === two) i++
          if (values[index] !== undefined) found += values[index]
        } else { found += "$"; i = at + 1 }
      }
    }
  }

  [Symbol.split](input, limit) {
    const text = String(input)
    const most = limit === undefined ? WITHOUT_LIMIT : limit >>> 0
    if (most === 0) return []
    if (text.length === 0) return this.#find(text, 0, true) === null ? [text] : []
    const found = []
    let start = 0, at = 0
    while (at < text.length) {
      const slots = this.#find(text, at, false)
      if (slots === null || slots[0] >= text.length) break
      if (slots[1] === start) { at = next(text, Math.max(at, slots[0]), this.#unicode); continue }
      found.push(text.slice(start, slots[0]))
      if (found.length === most) return found
      const values = this.#captures(text, slots)
      for (let k = 1; k < values.length; k++) {
        found.push(values[k])
        if (found.length === most) return found
      }
      start = slots[1]
      at = slots[1] === slots[0] ? next(text, start, this.#unicode) : start
    }
    found.push(text.slice(start))
    return found
  }
}
'''
