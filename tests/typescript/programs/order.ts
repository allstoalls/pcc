// The order of evaluation, conversions and scopes.
const log: any[] = []
const note = x => { log.push(x); return x }
let i = 0
const a: any[] = []
a[i++] = i++
console.log(a.length, a[0], i, [i++, i++, i--].join(), i)
const o: any = { v: 10 }
o[note("v")] += note(5)
o[note("w")] = note(1)
console.log(log.splice(0).join(), o.v, o.w)
const { [note("v")]: v = note("unused"), missing = note("used") } = o
console.log(v, missing, log.splice(0).join())
let p, q;
({ v: p, w: o.z, q = 7 } = o);
[a[5], o.list, [p]] = [1, [2], [3]] as any
console.log(p, o.z, q, a.length, o.list[0])
console.log(null?.[note("skipped")], (null as any)?.a.b(note("skipped")), log.length)

try { first(); let inner = 1; function first() { return inner } } catch (e) { console.log(e.message) }
try { ((a = b, b = 1) => a)() } catch (e) { console.log(e.message) }
var outside = 1
{ let outside = 2; { var visible = outside } }
console.log(outside, visible)
switch (1) {
  case 1:
    let inner = 5
    const grow = () => inner++
    grow()
    console.log(inner)
}
function shadow(x) { { let x = 2; x++ } return x }
console.log(shadow(1), ((a, ...[b, c]) => a + b + c)(1, 2, 3), (({ a: { b = 5 } = {} } = {} as any) => b)())

const counted: any = { get x() { return ++this.n }, n: 0 }
counted.x; counted.x
const { x } = counted
console.log(x, counted.n)
class Base { get v() { return 1 } set v(x) { log.push("set " + x) } static who = "base"; static hi() { return this.who } }
class Middle extends Base { get v() { return super.v + 1 } static who = "middle" }
const middle: any = new Middle()
try { middle.v = 5 } catch (e) { console.log(e.message) }
new Base().v = 6
console.log(middle.v, Middle.hi(), Base.hi(), log.join())

console.log(1 < 2 < 3 as any, 3 > 2 > 1 as any, 1 + +"2" + "3", "3" - - "3" as any, [] == "" as any, [1] == 1 as any, null == false as any)
let s: any = "x"
s += 1; s += null
let undef: any
undef += 1
let c = 5
c = c++ + ++c
console.log(s, undef, c, "b" + "a" + +"a" + "a", [0, 1, ""].filter(Boolean).join())
export {}
