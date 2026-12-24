function risky(n) { if (n > 2) throw new Error("big " + n); return n * 2 }
function attempt(n) { try { return "ok " + risky(n) } catch (e) { return "caught " + e.message } }
console.log(attempt(1), attempt(5))
// Each way out of the body runs `finally`, and the handler sees the last values.
function leave(mode) {
  let steps = "", i = 0
  for (i = 0; i < 3; i++) {
    try {
      steps += "t" + i
      if (mode === 1 && i === 1) continue
      if (mode === 2 && i === 1) break
      if (mode === 3 && i === 1) return steps + " returned"
      if (mode === 4 && i === 1) throw "x"
      steps += "e"
    } catch (e) {
      steps += "c" + e
      if (i === 1) continue
    } finally {
      steps += "f"
    }
    steps += "a"
  }
  return steps + " end " + i
}
for (const mode of [0, 1, 2, 3, 4]) console.log(leave(mode))
function over() { try { return 1 } finally { return 2 } }
function swallow() { for (;;) { try { throw 1 } finally { break } } return "swallowed" }
function kept() { let x = 1; try { return x } finally { x = 5 } }
console.log(over(), swallow(), kept())
function nested() {
  let out = ""
  try { try { throw new TypeError("inner") } finally { out += "f1 " } } catch (e) { out += e.name + " " }
  try { try { throw 1 } catch (e) { out += "c" + e; throw e + 1 } finally { out += " f2 " } } catch (e) { out += "outer" + e }
  return out
}
console.log(nested())

const nothing = null, five: any = 5, fixed = 1, frozen = Object.freeze({ a: 1 }) as any
const failures = [
  () => nothing.x, () => nothing.x.y = 1, () => five(), () => five.f(), () => new five(), () => { const { a } = nothing },
  () => { const [a] = five }, () => [...five], () => [].reduce((a, b) => a), () => [1].map(five), () => "x".repeat(-1),
  () => new Array(-5), () => { (fixed as any) = 2 }, () => frozen.a = 2, () => frozen.b = 2, () => later, () => new Later(),
  () => "a" in five, () => ({}) instanceof five, () => { throw { code: 7 } }, () => [3, 1].sort(() => { throw "in a callback" }),
]
for (const fail of failures) {
  try {
    fail()
    console.log("no error")
  } catch (e) {
    console.log(e instanceof TypeError, e instanceof RangeError, String(e), e.code)
  }
}
let later = 1
class Later {}
class AppError extends Error {
  constructor(message, public code) { super(message); this.name = "AppError" }
}
try {
  throw new AppError("app", 42)
} catch (e) {
  console.log(e instanceof AppError, e instanceof Error, e.name, e.message, e.code, `${e}`, Object.keys(e).join())
}
try { try { throw new Error("one") } catch (e) { throw new Error("two", { cause: e }) } } catch (e) { console.log(e.message, e.cause.message) }
let count = 0
function deep(n) { if (n === 0) throw new RangeError("bottom"); try { deep(n - 1) } finally { count++ } }
try { deep(50) } catch ({ message, name }) { console.log(message, name, count) }
export {}
