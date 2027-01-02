// The expected text is that of `node --stack-trace-limit=0`, because pcc keeps no list of the calls.
const e: any=new Error("a"); e.message="b"; console.log(JSON.stringify(e.stack))
class My extends Error { constructor(m: any){ super(m); this.name='My' } }
class Your extends Error { get name() { return 'YourError' } }
class TheirError extends TypeError {}
const e2=new Error("late"); (Error as any).prepareStackTrace=(x: any,s: any)=>"P"+s.length; console.log(e2.stack, e2.stack); (Error as any).prepareStackTrace = undefined;
(Error as any).prepareStackTrace=(x: any,s: any)=>{console.log('called');return 1}; const e3: any=new Error("now"); (Error as any).prepareStackTrace = undefined;; console.log(JSON.stringify(e3.stack))
function Old(this: any, m: any){ this.message=m; (Error as any).captureStackTrace(this, Old) } Old.prototype=Object.create(Error.prototype,{constructor:{value:Old}}); Old.prototype.name='OldError'
const coded=Object.assign(new Error("c"),{code:"E", n:[1]}); const named=new Error("q"); named.name="Other"
for (const x of [e, new My("m"), new Your("y"), new TheirError("t"), new TheirError(), new (Old as any)("o"), coded, named, new Error(""), new Error("two\nlines"), new Error("w",{cause:new Error("in")}), new AggregateError([new Error("i")],"ag"), Object.create(Error.prototype)]) { console.log(x); console.log([x], {x}); console.log(JSON.stringify(x.stack), String(x)) }
const nostack: any=new Error("gone"); nostack.stack=undefined; console.log(nostack); nostack.stack="text"; console.log(nostack, Object.keys(nostack)); delete nostack.stack; console.log(nostack, nostack.stack)
console.log(`${new Error("t")}`, "%s", new My("x")); console.log("%s %s", new Error("fmt"), 1); console.log(Object.prototype.toString.call(e), Error.prototype.toString.call({name:"N",message:"M"}))

for (let i = 0; i < 200; i++) { const r = Math.random(); if (!(r >= 0 && r < 1)) console.log("bad", r) }
console.log(Math.random() !== Math.random(), typeof Math.random())
console.log(encodeURIComponent("a b&c/é€😀~*'()"), encodeURI("http://x/a b?q=é#h[]"), decodeURIComponent("a%20b%C3%A9%F0%9F%98%80"), decodeURI("%41%2F%3f%C3%A9"))
for (const bad of ["%", "%zz", "%C3", "%C3%28", "%ED%A0%80", "%F5%80%80%80"]) try { decodeURIComponent(bad) } catch (error) { console.log(String(error), error instanceof URIError) }
try { encodeURIComponent("\ud800") } catch (error) { console.log(String(error)) }
const proto: any = { __proto__: { inherited: 1 }, own: 2 }, bare: any = { __proto__: null, a: 1 }, { __proto__: taken } = proto
console.log(proto, proto.inherited, proto.__proto__, Object.getPrototypeOf(bare), bare.__proto__, bare, taken, Object.keys(proto), { ["__proto__"]: 1 }.hasOwnProperty("__proto__"))
proto.__proto__ = { other: 3 }; console.log(proto.other, proto.inherited, ({} as any).__proto__ === Object.prototype); bare.__proto__ = 5; console.log(bare)
export {}
