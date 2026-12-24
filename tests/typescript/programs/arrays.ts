const a = [3, 1, 2]
a.push(5, 4)
console.log(a.length, a.pop(), a.join("-"), a.shift(), a.unshift(9, 8), a.join())
console.log(a.map(x => x * 2).join(), a.filter(x => x > 2).join(), a.reduce((x, y) => x + y), a.reduce((x, y) => x + y, "s"))
a.forEach((x, i, all) => console.log(x, i, all.length))
console.log(a.indexOf(2), a.includes(7), a.slice(1).join(), a.slice(-2).join(), a.concat([1, 2], 3, [[4]] as any).length)
a[7] = 1
console.log(a.length, a[5], a[-1], a["0"], a.join())
a.length = 2
console.log(a.join(), [1, 2, 3].reverse().join(), ["1", "2", "3"].map(Number).join(), ["1", "2", "3"].map(parseInt as any).join())
console.log([3, 1, 10, 2].sort().join(), [3, 1, 10, 2].sort((x, y) => x - y).join(), ["b", undefined, "a"].sort().join())
console.log(["pear", "fig", "kiwi", "apple", "date"].sort((x, y) => x.length - y.length).join())
const spliced = [1, 2, 3, 4, 5]
console.log(spliced.splice(1, 2, 8, 9, 10).join(), spliced.join(), spliced.splice(-1, 1).join(), spliced.splice(1).join(), spliced.join())
console.log([1, [2, [3, [4]]]].flat().length, [1, 2].flatMap(x => [x, x * 10]).join(), [1, 2, 3].at(-1), [1, 2, 3].findLast(x => x < 3))
console.log([1, 2, 3].some(x => x > 2), [1, 2, 3].every(x => x > 2), [1, 2, 3].find(x => x > 1), [1, 2, 3].findIndex(x => x > 5))
console.log(Array.isArray([]), Array.from("abc").join(), Array.from({ length: 3 }, (_, i) => i * i).join(), new Array(3).fill(0).join())
console.log([3, 2, 1].toSorted().join(), [1, 2].with(0, 5).join(), [null, undefined, 1].join("+"), [[1, 2], [3]].toString())

const [p, , q = 5, ...r] = [1, 2, undefined, 4, 5]
let m = 1, n = 2;
[m, n] = [n, m]
console.log(p, q, r.join(), m, n, [...a, ...[1, 2], ..."hi"].join(), Math.max(...[1, 5, 3]))
const grid = [[1, 2], [3, 4]]
grid[1][0] = 30; grid[0][1] += 5; grid[1][1]++
console.log(grid.map(row => row.join(" ")).join("/"))

// An element that is missing is skipped by some methods and undefined for others.
const holes = [1, , 3]
console.log(holes.length, holes.join(), 1 in holes, holes.map(x => x * 2).join(), [, 1].indexOf(undefined), [, 1].includes(undefined))
delete holes[0]
holes.forEach(x => console.log("visit", x))
const stack: number[] = []
for (let i = 0; i < 100; i++) stack.push(i * i)
let sum = 0
while (stack.length) sum += stack.pop()
console.log(sum)
export {}
