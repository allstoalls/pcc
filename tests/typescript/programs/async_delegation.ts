const log = (...x: any[]) => console.log(...x), order: any[] = []
const say = async (f: () => any) => { try { const x = await f(); if (x !== undefined) log("gave", x) } catch (e) { log(String(e)) } }
async function* inner(): any { try { const a = yield 1; log("a", a); const b = yield Promise.resolve(2); log("b", b); return "result" } catch (e) { log("caught", String(e)); yield "after"; return "r" } finally { log("inner ends") } }
async function* outer(source: any): any { try { const r = yield* source; log("r", r); yield "more" } finally { log("outer ends") } }
function* plain(): any { try { const a = yield 1; log("plain", a); yield Promise.resolve("p"); return "sync" } catch (e) { log("sync caught", String(e)); return 3 } }
async function main() {
  let g = outer(inner()); log(await g.next("x"), await g.next("y"), await g.next("z"), await g.next(), await g.next())
  g = outer(inner()); await g.next(); log(await g.throw(new Error("in")), await g.next(), await g.next())
  g = outer(inner()); await g.next(); log(await g.return("back"), await g.next())
  g = outer(plain()); log(await g.next("x"), await g.next("y"), await g.next("z"), await g.next())
  g = outer(plain()); await g.next(); log(await g.throw(new Error("s")), await g.next()); g = outer(plain()); await g.next(); log(await g.return(Promise.resolve(7)))
  for (const source of [[1, Promise.resolve(2)], "hé", new Set([3]), new Map([[1, 2]])]) for await (const x of outer(source)) log(x)
  g = outer([1, 2]); await g.next(); log(await g.return("list")); g = outer([1, 2]); await g.next(); await say(() => g.throw(new Error("none")))
  const bare = (more: any) => ({ [Symbol.asyncIterator]: () => ({ next: async () => ({ value: 1, done: false }), ...more }) })
  g = outer(bare({})); await g.next(); log(await g.return(Promise.resolve("v"))); g = outer(bare({})); await g.next(); await say(() => g.throw(new Error("lost")))
  g = outer(bare({ return: async () => { log("closed"); return {} } })); await g.next(); await say(() => g.throw(new Error("lost")))
  g = outer(bare({ return: async () => ({ value: "other", done: false }) })); await g.next(); log(await g.return("v"), await g.next())
  for (const wrong of [5, {}, undefined, { [Symbol.asyncIterator]: () => 1 }, bare({ next: () => 3 }), bare({ next: async () => { throw new Error("next") } })]) await say(() => outer(wrong).next())
}
const ticks = async () => { for (let i = 0; i < 40; i++) { await null; order.push(i) } }
async function* some(): any { yield "a"; return yield* ["l", "m"] } async function* all(): any { yield* some(); yield "end" }
Promise.all([ticks(), (async () => { for await (const x of all()) order.push(x); order.push("!") })()]).then(() => { log(order.join(" ")); return main() }).then(() => log("done"))
export {}
