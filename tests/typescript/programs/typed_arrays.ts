const a = new Uint8Array([1, 2, 300, -1, 2.7]), b = new Int16Array(3), c = new Float64Array([0.1, NaN, -0])
console.log(a, b, c, a.length, a[2], a[9], a.byteLength, new Uint8Array(0), new Uint8ClampedArray([300, -5, 1.5, 2.5, 0.5]))
b[0] = 70000; b[1] = -40000; b[5] = 1; console.log(b, Object.keys(b), JSON.stringify({ b }), 1 in b, 5 in b, b.hasOwnProperty(2))
const buffer = new ArrayBuffer(8), bytes = new Uint8Array(buffer), words = new Uint32Array(buffer, 4, 1), view = new DataView(buffer, 2)
view.setUint16(0, 0x1234); view.setInt32(2, -2, true); view.setUint8(1, 255); console.log(buffer, bytes, words, view.getUint16(0), view.getInt32(2, true), view.getInt8(1), view.byteLength, view)
view.setFloat32(0, 1.5); console.log(view.getFloat32(0), view.getFloat32(0, true)); new DataView(buffer).setFloat64(0, Math.PI); console.log(bytes, new DataView(buffer).getFloat64(0))
console.log(bytes.buffer === buffer, a.buffer.byteLength, words.byteOffset, ArrayBuffer.isView(a), ArrayBuffer.isView([]), buffer.slice(2, -1))
console.log(a.slice(1, 3), a.subarray(-2), a.map((x) => x * 2), a.filter((x) => x > 2), a.join("-"), String(a), [...a], Array.from(a), a.indexOf(44), a.includes(255), a.reduce((x, y) => x + y), a.find((x) => x > 2), a.findIndex((x) => x > 999))
const part = a.subarray(1, 3); part[0] = 9; console.log(a, part.byteOffset, a.fill(7, 3), a.copyWithin(0, 3), a.set([5, 6], 1), a, a.reverse(), a.at(-1))
for (const x of new Uint16Array([5, 65535])) console.log(x)
for (const [i, x] of new Float32Array([0.5, 0.1]).entries()) console.log(i, x)
console.log(new Float64Array([3, -0, 0, NaN, 1, -Infinity]).sort(), new Int8Array([3, 1, 2]).sort((x, y) => y - x), Uint8Array.from([1, 2], (x) => x + 1), Uint8Array.of(7, 8), Uint8Array.BYTES_PER_ELEMENT, a.BYTES_PER_ELEMENT)
console.log(a instanceof Uint8Array, a instanceof Uint16Array, Object.prototype.toString.call(a), Array.isArray(a), a.toString === undefined, typeof a, Object.getPrototypeOf(a) === Uint8Array.prototype)
for (const wrong of [() => new Uint8Array(-1), () => new Uint16Array(buffer, 1), () => new Uint32Array(new ArrayBuffer(6)), () => new Uint8Array(buffer, 9), () => a.set([1], 5), () => view.getInt32(4), () => (Uint8Array as any)(1)]) try { wrong() } catch (error) { console.log(String(error)) }
console.log(new Uint8Array(new Uint16Array([257, 2])), new Uint16Array(new Uint8Array([1, 2])), new Uint8Array(new Set([1, 2]) as any), new Uint8Array({ length: 2, 0: 5 } as any), String.fromCharCode.apply(null, new Uint8Array([72, 105]) as any))
for (const wrong of [5, {}, null, new Uint8Array(2)] as any[]) try { new DataView(wrong); console.log("no error") } catch (error) { console.log(String(error)) }
console.log(ArrayBuffer.isView(new DataView(buffer)), ArrayBuffer.isView(buffer)); try { ArrayBuffer.prototype.slice.call(5 as any, 1) } catch (error) { console.log(String(error)) }
const named: any = new Uint8Array(2); named.tag = "x"; console.log(named, Object.keys(named), new Uint8Array(120))
export {}
