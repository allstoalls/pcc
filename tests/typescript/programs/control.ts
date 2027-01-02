let i = 0
while (i < 5) {
  i++
  if (i === 2) continue
  if (i === 4) break
  console.log("while", i)
}
do { i-- } while (i > 0)
console.log(i)
outer: for (let a = 0; a < 3; a++) {
  for (let b = 0; b < 3; b++) {
    if (b === 1) continue outer
    if (a === 2) break outer
    console.log(a, b)
  }
}
block: {
  if (i === 0) break block
  console.log("never")
}

function search(grid, wanted) {
  let steps = 0
  for (let row = 0; row < grid.length; row++) {
    for (let column = 0; column < grid[row].length; column++) {
      steps++
      if (grid[row][column] === wanted) return [row, column, steps].join()
    }
  }
  return "none after " + steps
}
console.log(search([[1, 2], [3, 4]], 3), search([[1, 2], [3, 4]], 7))

function choose(x) {
  let s = ""
  switch (x) {
    case 1: s += "one "
    case 2: s += "two "; break
    case "a": { s += "letter "; return s }
    default: s += "other "
    case 3: s += "three "
  }
  return s + "end"
}
console.log([1, 2, "a", 3, 99].map(choose).join(" / "))
function mixed(x) {
  let r = 0
  for (let i = 0; i < 4; i++) {
    switch (x + i) {
      case 1: r += 1; continue
      case 2: { let q = 5; r += q }
      case 3: r += 100; break
      default: r += 1000; if (i === 2) return r
    }
    r += 0.5
  }
  return r
}
console.log(mixed(0), mixed(1), mixed(10))

// More variables than a loop passes in registers.
function rotate() {
  let a = 1, b = 2, c = 3, d = 4, e = 5, f = 6, g = 7
  for (let i = 0; i < 10; i++) {
    [a, b, c, d, e, f, g] = [b, c, d, e, f, g, a + i]
    if (g > 40) break
  }
  return [a, b, c, d, e, f, g].join()
}
console.log(rotate())

for (const c of "h\u00e9\u{1f600}") console.log(c, c.length)
for (const [index, x] of ["p", "q"].entries()) console.log(index, x)
for (const k in { a: 1, b: 2 }) console.log(k)
for (const k in ["x"]) console.log(k, typeof k)
var last
for (last of [1, 2, 3]);
console.log(last, 1 && 2, 0 || "a", null ?? 5, 0 ?? 5, "" || null, NaN && 1, !0, !!"a")
if (0) console.log("x"); else if ("") console.log("y"); else console.log("z")
console.log((() => { do { return "once" } while (true) })())
export {}

// Results of comparisons are compared.
function compared(a: any, b: any) {
  if ((a === 0) !== (b === 0)) return "different"
  return [(a === 0) === (b === 0), (a < 1) === (b < 1), (a === 0) == (b === 0), (a === 0) != (b === 0), !a === (b === 0)].join()
}
console.log(compared(0, 0), compared(0, 1), compared(1, 1), compared(0, 5))
