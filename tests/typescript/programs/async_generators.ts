const log = (...x: any[]) => console.log(...x)
const say = async (f: () => any) => { try { const x = await f(); if (x !== undefined) log("gave", x) } catch (e) { log(String(e)) } }
const later = <T>(x: T) => new Promise<T>((done) => Promise.resolve().then(() => done(x)))
async function* count(n: number) { try { for (let i = 0; i < n; i++) { const got = yield later(i); if (got !== undefined) log("got", got) } return "end" } finally { log("closing"); await later(0); log("closed") } }
async function main() {
  const c = count(2); log(c, count, await c.next("lost"), await c.next("a"), await c.next("b"), await c.next(), await c.return(5 as any), c[Symbol.asyncIterator]() === c, Object.prototype.toString.call(c))
  for await (const x of count(3)) { if (x === 1) break; log(x) }
  for await (const x of count(0)) log("never", x)
  await say(async () => { for await (const x of count(3)) { if (x) throw new Error("body"); log(x) } })
  await say(async () => { for await (const x of count(3)) return "r" + x })
  outer: for (const a of [1, 2]) for await (const b of count(2)) { if (a === 1) continue outer; log(a, b); continue }
  let y: any, rest: any; for await (y of [1, Promise.resolve(2), later(3)]) log(y)
  for await ([y, ...rest] of new Map([[1, [2, 3]]])) log(y, rest); for await (const { length } of ["ab", ""]) log(length); for await (var z of "hé") log(z); log(z)
  const queue = count(2); log(await Promise.all([queue.next(), queue.next(), queue.next(), queue.return("x" as any), queue.next()]))
  const early = count(1); log(await early.return(later("v") as any), await early.next()); await say(() => count(1).throw(new Error("t"))); const mid = count(5); await mid.next(); await say(() => mid.throw(new TypeError("mid"))); log(await mid.next())
  const it: any = { [Symbol.iterator]() { let i = 0; return { next: () => ({ value: i++ ? Promise.reject(new Error("no")) : 1, done: false }), return() { log("sync closed"); return {} } } } }
  await say(async () => { for await (const a of it) log(a) }); await say(async () => { for await (const a of it) break })
  const own = { [Symbol.asyncIterator]() { let i = 0; return { next: async () => ({ value: i, done: i++ > 2 }), return: async () => { log("own closed"); return {} } } } }
  for await (const a of own) { log(a); if (a === 1) break }
  await say(async () => { for await (const a of own) throw "thrown" })
  const x: any = 5, o: any = {}
  await say(async () => { for await (const a of x) ; }); await say(async () => { for await (const a of o) ; }); await say(async () => { for await (const a of o.b) ; }); await say(async () => { for await (const a of { [Symbol.asyncIterator]() { return 1 } } as any) ; })
  await say(async () => { for await (const a of { [Symbol.asyncIterator]() { return { next() { return 1 } } } } as any) ; }); await say(async () => { for await (const a of { [Symbol.asyncIterator]() { return { next() { return { done: false } }, return() { return 2 } } } } as any) break })
  await say(() => (count(1) as any).next.call({})); await say(() => (count(1) as any).return.call(5))
  async function* pipe(source: any) { for await (const a of source) { if (a % 2) yield a * 10 } } 
  for await (const a of pipe(pipe([1, 2, 3].map((n) => n)) )) log("none", a); for await (const a of pipe([1, 2, 3])) log(a)
  class Lines { constructor(public text: string) {} async *[Symbol.asyncIterator]() { for (const line of this.text.split("\n")) yield line } static async *of(...x: string[]) { yield x.length } }
  for await (const line of new Lines("a\nb")) log(line)
  const calls: any[] = []; for await (const f of count(3)) calls.push(() => f); log(calls.map((f) => f()))
}
const ticks = async () => { for (let i = 0; i < 45; i++) { await null; order.push(i) } }, order: any[] = []
async function* plain() { yield "a"; yield "b"; return "c" }
Promise.all([ticks(), (async () => { for await (const a of plain()) order.push(a); order.push("-"); for await (const a of ["x", "y"]) order.push(a); order.push("-"); for await (const a of plain()) { order.push(a); break } order.push("end") })()]).then(() => { log(order.join(" ")); return main() }).then(() => log("done"))
export {}
