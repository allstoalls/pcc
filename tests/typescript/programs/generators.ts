// Generator objects: what `yield` gives and takes, and how `return` and `throw` end one.
function* count(from: number, to = from + 3): Generator<number, string, number | undefined> {
  let step = 1
  for (let i = from; i < to; i += step) {
    const sent = yield i
    if (sent !== undefined) step = sent
  }
  return "end"
}
const numbers = count(1)
console.log(numbers.next(), numbers.next(), numbers.next(), numbers.next(), numbers.next())
const wide = count(0, 10)
wide.next()
console.log(wide.next(4), wide.next(), wide.next(5))
console.log([...count(5)], Math.max(...count(2, 9)), Array.from(count(7)).length)

// Values of an expression wait while the others are computed.
function* sum(): Generator<string, number, number> {
  const before = [yield "a", 1, yield "b"]
  return before.length + (yield "c") * (yield "d") + before[0]! + before[2]!
}
const adding = sum()
for (const value of [0, 10, 20, 3, 4]) console.log(adding.next(value))

function* choose(flag: boolean) {
  let found = flag ? yield "yes" : "no"
  found = found ?? (yield "missing")
  const both = flag && (yield "and")
  while ((yield "more") !== "stop") found += "+"
  do { found += "-" } while (yield found)
  switch (yield "which") {
    case 1: return "one"
    case yield "case": return "computed"
    default: yield "default"
  }
  return [found, both]
}
for (const answers of [["x", undefined, "y", "z", "go", "stop", true, false, 1], [0, "stop", 0, 5, 5], [0, "stop", 0, 2, 3, 4]]) {
  const chosen = choose(answers.length === 9)
  const seen: unknown[] = []
  for (const answer of answers) {
    const step = chosen.next(answer as never)
    seen.push(step.value)
    if (step.done) break
  }
  console.log(seen)
}

// `finally` and `catch` around a `yield`.
function* guarded(log: string[]): Generator<number, string, unknown> {
  let tries = 0
  while (true) {
    try {
      tries++
      yield tries
      log.push("after " + tries)
    } catch (error) {
      log.push("caught " + error)
      if (error === "last") return "handled"
    } finally {
      log.push("finally " + tries)
      if (tries === 2) yield 100
    }
  }
}
const log: string[] = []
const guard = guarded(log)
console.log(guard.next(), guard.throw("one"), guard.next(), guard.next(), guard.throw("last"), guard.next())
console.log(log)
const ended = guarded(log)
console.log(ended.next(), ended.next(), ended.return("early"), ended.next(), ended.return("late"))
const fresh = guarded([])
console.log(fresh.return("never ran"), fresh.next())
const broken = guarded([])
try { broken.throw(new RangeError("at once")) } catch (error) { console.log(String(error), broken.next()) }

function* failing() { yield 1; throw new Error("inside") }
const fails = failing()
fails.next()
try { fails.next() } catch (error) { console.log(String(error), fails.next()) }
const again: Generator<number> = (function* () { yield 1; again.next() })()
again.next()
try { again.next() } catch (error) { console.log(String(error)) }

function* overridden() { try { yield 1 } finally { return "instead" } }
const over = overridden()
over.next()
console.log(over.return("asked"))

// `yield*` passes values, errors and ends on.
function* inner(): Generator<string, string, string> {
  try {
    const got = yield "first"
    return "got " + got + (yield "second")
  } catch (error) {
    return "error " + error
  } finally {
    console.log("inner ends")
  }
}
function* outer(): Generator<string, string, string> {
  const a = yield* inner()
  const b = yield* inner()
  yield* "é𝄞"
  yield* ["x", "y"]
  const nothing = yield* new Set(["z"])
  return [a, b, nothing].join("; ")
}
const nested = outer()
console.log(nested.next("0"), nested.next("1"), nested.next("2"), nested.throw("thrown"))
console.log([nested.next("").value, nested.next("").value, nested.next("").value, nested.next("").value, nested.next("")])
const left = outer()
left.next("")
console.log(left.return("out"), left.next(""))

// Methods, closures, recursion, `this` and `arguments`.
class Tree<T> {
  constructor(readonly value: T, readonly children: Tree<T>[] = []) {}
  *[Symbol.iterator](): Generator<T> {
    yield this.value
    for (const child of this.children) yield* child
  }
  static *pairs(tree: Tree<number>) { for (const value of tree) yield [value, value * value] as const }
}
const tree = new Tree(1, [new Tree(2, [new Tree(3)]), new Tree(4)])
console.log([...tree], [...Tree.pairs(tree)], new Map(Tree.pairs(tree)))
const library = { *repeat(text: string, times: number) { while (times-- > 0) yield text + times } }
console.log([...library.repeat("n", 3)])
function* given() { for (let i = 0; i < arguments.length; i++) yield arguments[i] }
console.log([...(given as (...values: unknown[]) => Generator)(1, "two", null)])
function* makers() { for (let i = 0; i < 3; i++) yield () => i * 10 }
console.log([...makers()].map((make) => make()))
function* naturals() { let n = 0; while (true) yield n++ }
function* take<T>(source: Iterable<T>, count: number) { for (const value of source) { if (count-- <= 0) return; yield value } }
console.log([...take(naturals(), 5)])
let total = 0
for (const n of take(naturals(), 20000)) total += n
console.log(total)
const many = naturals()
console.log(many[Symbol.iterator]() === many, typeof many, many, naturals, [naturals], many.next.length)
