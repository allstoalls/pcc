// The global object, names that the program gives it, and names that nobody has.
declare var Counter: any, later: any, window: any, missing: any
const log = (...values: any[]) => console.log(...values)
log(typeof window, typeof missing, typeof globalThis, typeof Counter)
;(globalThis as any).Counter = class Counter { n = 0; up() { return ++this.n } }
;(globalThis as any).later = (f: any) => f() + 1
const c = new Counter()
log(c.up(), c.up(), c instanceof Counter, later(() => 41), typeof later, globalThis.later === later)
const root: any = typeof globalThis !== "undefined" ? globalThis : window
log(root.Counter === Counter, root.nothing, root.parseInt("12px"), new root.TypeError("t") instanceof TypeError, "later" in root)
try { missing() } catch (error) { log(String(error), error instanceof ReferenceError) }
later = (f: any) => f() * 2
log(later(() => 4), root.later(() => 5), (globalThis as any).other)
export {}
