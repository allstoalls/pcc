const a: any = { b: { c: 1, d: 2 }, e: 3 }, none: any = null
let calls = 0; const key = () => { calls++; return "d" }
console.log(delete a?.b.c, a, delete none?.x.y, delete none?.[key()], calls, delete a?.b?.[key()], calls, a, delete (a.e), a)
console.log(delete a.b?.zz, delete a?.q?.w)
export {}
