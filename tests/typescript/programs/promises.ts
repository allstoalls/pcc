// The order of jobs, and what settles a promise.
const log = (...values: unknown[]) => console.log(...values)
const shown = (error: unknown) => String(error)
async function steps(name: string, count: number) {
  for (let i = 0; i < count; i++) { log(name, i); await null }
  return name + " ends"
}
log("first")
const both = Promise.all([steps("a", 3), steps("b", 2), 7, Promise.resolve("value")])
both.then((values) => log(values))
Promise.resolve(1).then((n) => { log("then", n); return n + 1 }).then((n) => { log("then", n); throw new TypeError("t" + n) })
  .then(() => log("never")).catch((error) => { log(shown(error)); return "after" }).finally(() => log("finally")).then(log)
log("last statement")

// `await` of values, promises and other objects with `then`, and errors around it.
const thenable = { then(resolve: (value: unknown) => void, reject: (error: unknown) => void) { log("then is called"); resolve("from then"); reject("too late") } }
async function waits(fails = false): Promise<unknown[]> {
  const found: unknown[] = [await 1, await thenable, await Promise.resolve([await "nested"]), (await 2) + (await 3)]
  try { await Promise.reject(new RangeError("awaited")); found.push("never") } catch (error) { found.push(shown(error)) } finally { found.push(await "finally") }
  try { if (fails) throw new Error("own"); return [...found, await "returned"] } finally { log("leaves") }
}
waits().then((found) => log(found)).then(() => waits(true)).catch((error) => log(shown(error)))
const early = async (value = ((): number => { throw new Error("parameter") })()) => value
early().catch((error) => log(shown(error)))
early(5).then(log)

// Loops, labels, closures and methods.
class Account {
  #total = 0
  constructor(readonly name: string) {}
  async add(amount: number) { const before = this.#total; await 0; this.#total = before + amount; return this.#total }
  static async open(name: string) { await undefined; return new Account(name) }
  get total() { return this.#total }
}
async function work() {
  const account = await Account.open("one")
  await Promise.all([account.add(1), account.add(2)])
  const makers: (() => number)[] = []
  outer: for (let i = 0; i < 4; i++) {
    makers.push(() => i)
    for (const delay of [1, 2, 3]) { if ((await delay) === i) continue outer; if (i === 3) break outer }
    await account.add(10)
  }
  let sum = 0
  for (let i = 0; i < 30000; i++) sum += await i
  return [account.total, makers.map((make) => make()), sum]
}
work().then((found) => log(found))

// The functions of Promise.
const later = <T>(value: T, turns: number): Promise<T> => turns === 0 ? Promise.resolve(value) : Promise.resolve().then(() => later(value, turns - 1))
const fail = (text: string, turns: number) => later(0, turns).then(() => { throw new Error(text) })
async function functions() {
  log(await Promise.all([]), await Promise.all(new Set([later("x", 3), "y"])), await Promise.race([later("slow", 5), later("quick", 1)]))
  log(await Promise.allSettled([later(1, 2), Promise.reject("no"), 3]))
  log(await Promise.any([fail("one", 1), later("any", 4)]))
  await Promise.any([fail("one", 2), fail("two", 1)]).catch((error) => log(shown(error), error instanceof AggregateError, error.errors.map(shown)))
  await Promise.all([later(1, 9), fail("first", 2), fail("second", 4)]).catch((error) => log(shown(error)))
  await Promise.all(5 as never).catch((error) => log(shown(error)))
  const { promise, resolve, reject } = Promise.withResolvers<string>()
  resolve("resolved"); reject("ignored"); resolve("again")
  log(await promise, promise)
  const self: Promise<unknown> = later(0, 1).then(() => self)
  await self.catch((error) => log(shown(error)))
  log(await new Promise((resolve) => { resolve(later("inner", 3)); throw new Error("ignored") }))
  await new Promise((_, reject) => reject("rejected")).catch(log)
  await new Promise(() => { throw new Error("executor") }).catch((error) => log(shown(error)))
  log(await Promise.resolve("kept").finally(() => "dropped"), await Promise.reject("kept").finally(() => later(0, 2)).catch((error) => error))
  await Promise.resolve().finally(() => { throw "replaced" }).catch(log)
  const pending = new Promise(() => {})
  log(pending, [Promise.resolve({ a: 1 })], functions, [early], `${pending}`, typeof pending, pending instanceof Promise)
  pending.then(() => log("never"))
}
functions()
