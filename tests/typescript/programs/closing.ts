// A loop or pattern that ends before its source closes the source.
function* source(name: string): Generator<number> {
  try { let i = 0; while (true) yield i++ } finally { console.log("closed", name) }
}
for (const value of source("break")) if (value === 2) break
function returns() { for (const value of source("return")) if (value === 3) return value; return -1 }
console.log(returns())
function last() { for (const value of source("last")) if (value === 1) return value }
console.log(last())
try { for (const value of source("throw")) if (value === 1) throw new Error("body") } catch (error) { console.log(String(error)) }
outer: for (const a of [1, 2]) {
  for (const b of source("outer " + a)) {
    for (const c of source("inner " + b)) { if (c === 1) continue outer }
  }
}
function tried() {
  for (const value of source("tried")) {
    try { if (value === 1) return "left" } finally { console.log("finally", value) }
  }
  return "never"
}
console.log(tried())
const [first, , third = 9] = source("pattern")
console.log(first, third)
const [none] = [] as number[]
let [x, y] = [1, 2];
[x, y] = [y, x]
console.log(none, x, y)
const [head, ...tail] = new Set([1, 2, 3])
console.log(head, tail)

// Iterators of the program with and without `return`.
class Steps {
  at = 0
  constructor(readonly end: number, readonly fails = -1) {}
  [Symbol.iterator]() { return this }
  next() {
    if (this.at === this.fails) throw new Error("next fails")
    return { value: this.at++, done: this.at > this.end }
  }
  return() { console.log("return at", this.at); return { done: true, value: "closed" } }
}
for (const value of new Steps(3)) console.log(value)
for (const value of new Steps(3)) if (value === 1) break
try { for (const value of new Steps(3, 1)) console.log(value) } catch (error) { console.log(String(error)) }
const [one, two] = new Steps(2)
const [p, q, r] = new Steps(2)
console.log(one, two, p, q, r)
const wrong = { [Symbol.iterator]() { return { next: () => ({ value: 1, done: false }), return: () => { throw new Error("return fails") } } } }
try { for (const _ of wrong) break } catch (error) { console.log(String(error)) }
try { for (const _ of wrong) throw new Error("body wins") } catch (error) { console.log(String(error)) }

// What a `yield*` closes, and a generator that closes its own source.
function* through() { yield* new Steps(5); return "end" }
const passing = through()
console.log(passing.next(), passing.return("asked" as never))
try { const other = through(); other.next(); other.throw(new Error("unused")) } catch (error) { console.log(String(error)) }
function* doubled(values: Iterable<number>) { for (const value of values) yield value * 2 }
for (const value of doubled(source("chain"))) if (value > 4) break
const shared = [1, 2, 3, 4].values()
for (const value of shared) if (value === 2) break
console.log([...shared])
