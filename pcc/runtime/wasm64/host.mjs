// The JavaScript host of pcc's wasm64 target.
//
// A pcc module imports one function, `pcc_host_syscall`, and calls it as a
// Linux x86-64 program calls its kernel: a number and six words, with a
// negative errno for a failure. This file serves the calls that a program
// without an operating system can use: memory, clocks, random bytes, output,
// and files in memory. Every other number fails with ENOSYS.
//
// It uses only what browsers, Node and Deno share.

const PAGE = 65536;
const ENOENT = 2, ESRCH = 3, EBADF = 9, EAGAIN = 11, ENOMEM = 12, EEXIST = 17, ENOTDIR = 20, EISDIR = 21,
  EINVAL = 22, ENOTTY = 25, ESPIPE = 29, ERANGE = 34, ENOSYS = 38, ENOTEMPTY = 39, ETIMEDOUT = 110;
const O_ACCMODE = 3, O_CREAT = 64, O_EXCL = 128, O_TRUNC = 512, O_APPEND = 1024, O_NONBLOCK = 2048,
  O_DIRECTORY = 65536, O_CLOEXEC = 524288;
const S_IFCHR = 0o020000, S_IFDIR = 0o040000, S_IFREG = 0o100000;
const AT_FDCWD = -100, AT_REMOVEDIR = 512;

const encoder = new TextEncoder();
const decoder = new TextDecoder();

/** Thrown through the module's frames when the program ends. */
export class ExitStatus extends Error {
  constructor(status) {
    super('exit status ' + status);
    this.name = 'ExitStatus';
    this.status = status;
  }
}

/** Files and directories in memory; a path is absolute and normalized. */
class Files {
  constructor(initial) {
    this.nextInode = 1;
    this.nodes = new Map([['/', this.directory()]]);
    for (const [path, content] of Object.entries(initial || {})) {
      this.put(path, typeof content === 'string' ? encoder.encode(content) : content);
    }
    this.makeParents('/tmp/x');
    for (const device of ['null', 'urandom']) {
      const node = this.put('/dev/' + device, new Uint8Array(0));
      node.mode = S_IFCHR | 0o666;
      node.device = device;
    }
  }
  directory() { return { inode: this.nextInode++, directory: true, mode: S_IFDIR | 0o755, data: null, size: 0, changed: Date.now() }; }
  resolve(path) {
    const parts = [];
    for (const part of path.split('/')) {
      if (part === '..') parts.pop();
      else if (part && part !== '.') parts.push(part);
    }
    return '/' + parts.join('/');
  }
  parent(path) { return path.slice(0, path.lastIndexOf('/')) || '/'; }
  makeParents(path) {
    const parent = this.parent(this.resolve(path));
    if (this.nodes.has(parent)) return;
    this.makeParents(parent);
    this.nodes.set(parent, this.directory());
  }
  put(path, data) {
    this.makeParents(path);
    const node = { inode: this.nextInode++, directory: false, mode: S_IFREG | 0o644, data, size: data.length, changed: Date.now() };
    this.nodes.set(this.resolve(path), node);
    return node;
  }
  children(path) {
    const prefix = path === '/' ? '/' : path + '/';
    const out = [];
    for (const name of this.nodes.keys()) {
      if (name !== '/' && name.startsWith(prefix) && !name.slice(prefix.length).includes('/')) out.push(name.slice(prefix.length));
    }
    return out;
  }
  resize(node, size) {
    if (size > node.data.length) {
      const grown = new Uint8Array(Math.max(size, node.data.length * 2));
      grown.set(node.data.subarray(0, node.size));
      node.data = grown;
    } else if (size < node.size) node.data.fill(0, size, node.size);
    node.size = size;
  }
}

class Host {
  constructor(options) {
    this.options = options;
    // Signals: what each does, and the blocked and the waiting ones.
    this.handlers = new Map();
    this.blocked = 0n;
    this.pending = 0n;
    this.directory = '/';
    this.files = new Files(options.files);
    const input = options.stdin || '';
    this.input = typeof input === 'string' ? encoder.encode(input) : input;
    this.inputRead = 0;
    this.output = options.write || consoleWriter();
    this.descriptors = new Map([[0, { stream: 0 }], [1, { stream: 1 }], [2, { stream: 2 }]]);
    this.closing = new Set(); // the descriptors with FD_CLOEXEC
    // Unused extents of linear memory above the module's own data: [start, end).
    this.free = [];
    this.memory = null;
    this.table = null;
    this.started = performance.now();
  }

  attach(memory, table, heapBase) {
    this.memory = memory;
    this.table = table;
    const start = Math.ceil(heapBase / 4096) * 4096;
    const end = memory.buffer.byteLength;
    if (start < end) this.free.push([start, end]);
  }

  get bytes() {
    const buffer = this.memory.buffer;
    if (this.view8 === undefined || this.view8.buffer !== buffer) {
      this.view8 = new Uint8Array(buffer);
      this.view = new DataView(buffer);
    }
    return this.view8;
  }
  get data() { this.bytes; return this.view; }

  text(address) {
    const bytes = this.bytes;
    return decoder.decode(bytes.slice(address, bytes.indexOf(0, address)));
  }
  path(directory, address) {
    const path = this.text(address);
    if (path.startsWith('/')) return this.files.resolve(path);
    const open = this.descriptors.get(directory);
    const from = directory === AT_FDCWD ? this.directory : open && open.path || '';
    return this.files.resolve(from + '/' + path);
  }
  signalMask(how, set, old, size) {
    if (size !== 8) return -EINVAL;
    const wanted = set ? this.data.getBigUint64(set, true) : 0n;
    if (old) this.data.setBigUint64(old, this.blocked, true);
    if (!set) return 0;
    if (how === 0) this.blocked |= wanted;
    else if (how === 1) this.blocked &= ~wanted;
    else if (how === 2) this.blocked = wanted;
    else return -EINVAL;
    this.deliverPending();
    return 0;
  }
  /** struct kernel_sigaction: handler, flags, restorer, mask. */
  signalAction(number, set, old) {
    if (number < 1 || number > 64 || set && (number === 9 || number === 19)) return -EINVAL;
    const previous = this.handlers.get(number) ?? [0n, 0n, 0n, 0n];
    if (set) this.handlers.set(number, [0, 8, 16, 24].map((offset) => this.data.getBigUint64(set + offset, true)));
    if (old) previous.forEach((word, index) => this.data.setBigUint64(old + index * 8, word, true));
    return 0;
  }
  /** The program signals itself; nobody else can. */
  signal(number) {
    if (number < 0 || number > 64) return -EINVAL;
    if (number === 0) return 0;
    if (number !== 9 && number !== 19 && this.blocked >> BigInt(number - 1) & 1n) {
      this.pending |= 1n << BigInt(number - 1);
      return 0;
    }
    const [handler, flags] = this.handlers.get(number) ?? [0n, 0n];
    if (handler === 1n || handler === 0n && [17, 18, 23, 28].includes(number)) return 0;
    if (handler === 0n) throw new ExitStatus(128 + number);
    if (flags & 0x80000000n) this.handlers.delete(number); // SA_RESETHAND
    const call = this.table.get(handler);
    if (flags & 4n) { // SA_SIGINFO: the number, SI_TKILL, and who sent it
      this.signalInfo ??= this.map(4096);
      this.bytes.fill(0, this.signalInfo, this.signalInfo + 128);
      [[0, number], [8, -6], [16, 1], [20, 1000]].forEach(([at, word]) => this.data.setInt32(this.signalInfo + at, word, true));
      call(number, BigInt(this.signalInfo), 0n);
    } else call(number);
    return 0;
  }
  deliverPending() {
    for (let number = 1; this.pending !== 0n && number <= 64; number += 1) {
      const bit = 1n << BigInt(number - 1);
      if (!(this.pending & bit) || this.blocked & bit) continue;
      this.pending &= ~bit;
      this.signal(number);
    }
  }
  time(address, milliseconds) {
    const seconds = Math.floor(milliseconds / 1000);
    this.data.setBigInt64(address, BigInt(seconds), true);
    this.data.setBigInt64(address + 8, BigInt(Math.floor((milliseconds - seconds * 1000) * 1e6)), true);
  }

  // Memory

  map(size) {
    size = Math.ceil(size / 4096) * 4096;
    if (size <= 0) return -EINVAL;
    for (let index = 0; index < this.free.length; index++) {
      const extent = this.free[index];
      if (extent[1] - extent[0] < size) continue;
      const start = extent[0];
      extent[0] += size;
      if (extent[0] === extent[1]) this.free.splice(index, 1);
      return start;
    }
    const end = this.memory.buffer.byteLength;
    const last = this.free[this.free.length - 1];
    const start = last !== undefined && last[1] === end ? last[0] : end;
    // Grow by at least an eighth, so many small requests stay cheap.
    const wanted = Math.ceil(Math.max(start + size - end, end / 8) / PAGE);
    try {
      this.memory.grow(BigInt(wanted));
    } catch {
      try { this.memory.grow(BigInt(Math.ceil((start + size - end) / PAGE))); } catch { return -ENOMEM; }
    }
    if (start !== end) this.free.pop();
    if (start + size < this.memory.buffer.byteLength) this.free.push([start + size, this.memory.buffer.byteLength]);
    return start;
  }
  unmap(start, size) {
    size = Math.ceil(size / 4096) * 4096;
    // Mapped pages read as zero, so clear them as they are given back.
    this.bytes.fill(0, start, start + size);
    let low = 0, high = this.free.length;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (this.free[middle][0] < start) low = middle + 1; else high = middle;
    }
    this.free.splice(low, 0, [start, start + size]);
    if (low + 1 < this.free.length && this.free[low][1] === this.free[low + 1][0]) {
      this.free[low][1] = this.free[low + 1][1];
      this.free.splice(low + 1, 1);
    }
    if (low > 0 && this.free[low - 1][1] === this.free[low][0]) {
      this.free[low - 1][1] = this.free[low][1];
      this.free.splice(low, 1);
    }
    return 0;
  }

  // Files

  open(path, flags, mode) {
    let node = this.files.nodes.get(path);
    if (node === undefined) {
      if (!(flags & O_CREAT)) return -ENOENT;
      const parent = this.files.nodes.get(this.files.parent(path));
      if (parent === undefined) return -ENOENT;
      if (!parent.directory) return -ENOTDIR;
      node = this.files.put(path, new Uint8Array(0));
      node.mode = S_IFREG | (mode & 0o777);
    } else if ((flags & O_CREAT) && (flags & O_EXCL)) return -EEXIST;
    if (node.directory && (flags & O_ACCMODE)) return -EISDIR;
    if (!node.directory && (flags & O_DIRECTORY)) return -ENOTDIR;
    if ((flags & O_TRUNC) && node.data !== null) this.files.resize(node, 0);
    let number = 3;
    while (this.descriptors.has(number)) number++;
    this.descriptors.set(number, { node, path, offset: 0, flags: flags & (O_ACCMODE | O_APPEND | O_NONBLOCK), entries: null });
    if (flags & O_CLOEXEC) this.closing.add(number);
    return number;
  }
  duplicate(number, lowest) {
    const open = this.descriptors.get(number);
    if (open === undefined) return -EBADF;
    while (this.descriptors.has(lowest)) lowest++;
    this.descriptors.set(lowest, open);
    return lowest;
  }
  close(number) {
    this.closing.delete(number);
    return this.descriptors.delete(number) ? 0 : -EBADF;
  }
  control(number, command, argument) {
    const open = this.descriptors.get(number);
    if (open === undefined) return -EBADF;
    switch (command) {
      case 0: return this.duplicate(number, argument); // F_DUPFD
      case 1030: { // F_DUPFD_CLOEXEC
        const copy = this.duplicate(number, argument);
        this.closing.add(copy);
        return copy;
      }
      case 1: return this.closing.has(number) ? 1 : 0; // F_GETFD
      case 2: if (argument & 1) this.closing.add(number); else this.closing.delete(number); return 0;
      case 3: return open.flags ?? (open.stream === 0 ? 0 : 1); // F_GETFL
      case 4: open.flags = (open.flags ?? 1) & O_ACCMODE | argument & (O_APPEND | O_NONBLOCK); return 0;
      default: return 0; // Locks: no other process can hold one.
    }
  }
  permissions(path, mode) {
    const node = this.files.nodes.get(path);
    if (node === undefined) return -ENOENT;
    node.mode = node.mode & ~0o7777 | mode & 0o7777;
    return 0;
  }
  read(number, address, size, offset) {
    const open = this.descriptors.get(number);
    if (open === undefined) return -EBADF;
    if (open.stream !== undefined) {
      const chunk = typeof this.input === 'function' ? this.input(size)
        : this.input.subarray(this.inputRead, this.inputRead + size);
      this.bytes.set(chunk, address);
      this.inputRead += chunk.length;
      return chunk.length;
    }
    if (open.node.directory) return -EISDIR;
    if (open.node.device) return open.node.device === 'null' ? 0 : this.random(address, size);
    const start = offset === undefined ? open.offset : offset;
    const chunk = open.node.data.subarray(start, Math.min(open.node.size, start + size));
    this.bytes.set(chunk, address);
    if (offset === undefined) open.offset += chunk.length;
    return chunk.length;
  }
  write(number, address, size, offset) {
    const open = this.descriptors.get(number);
    if (open === undefined) return -EBADF;
    const chunk = this.bytes.slice(address, address + size);
    if (open.stream !== undefined) {
      this.output(open.stream === 2 ? 2 : 1, chunk);
      return size;
    }
    if (open.node.device) return size;
    const start = offset !== undefined ? offset : open.flags & O_APPEND ? open.node.size : open.offset;
    if (start + size > open.node.size) this.files.resize(open.node, start + size);
    open.node.data.set(chunk, start);
    open.node.changed = Date.now();
    if (offset === undefined) open.offset = start + size;
    return size;
  }
  vectors(address, count, action) {
    let done = 0;
    for (let index = 0; index < count; index++) {
      const start = Number(this.data.getBigInt64(address + index * 16, true));
      const size = Number(this.data.getBigInt64(address + index * 16 + 8, true));
      const moved = action(start, size);
      if (moved < 0) return done || moved;
      done += moved;
      if (moved < size) break;
    }
    return done;
  }
  seek(number, offset, whence) {
    const open = this.descriptors.get(number);
    if (open === undefined) return -EBADF;
    if (open.stream !== undefined) return -ESPIPE;
    const base = whence === 0 ? 0 : whence === 1 ? open.offset : open.node.size;
    if (whence > 2 || base + offset < 0) return -EINVAL;
    open.offset = base + offset;
    return open.offset;
  }
  // struct stat of x86-64 Linux, 144 bytes.
  status(node, address) {
    this.bytes.fill(0, address, address + 144);
    const view = this.data;
    view.setBigInt64(address, 1n, true);
    view.setBigInt64(address + 8, BigInt(node ? node.inode : 1), true);
    view.setBigInt64(address + 16, 1n, true);
    view.setInt32(address + 24, node ? node.mode : S_IFCHR | 0o620, true);
    view.setBigInt64(address + 48, BigInt(node ? node.size : 0), true);
    view.setBigInt64(address + 56, 4096n, true);
    view.setBigInt64(address + 64, BigInt(Math.ceil((node ? node.size : 0) / 512)), true);
    const changed = node ? node.changed : Date.now();
    for (const offset of [72, 88, 104]) this.time(address + offset, changed);
    return 0;
  }
  statusOf(path, address) {
    const node = this.files.nodes.get(path);
    return node === undefined ? -ENOENT : this.status(node, address);
  }
  entries(number, address, size) {
    const open = this.descriptors.get(number);
    if (open === undefined) return -EBADF;
    if (!open.node || !open.node.directory) return -ENOTDIR;
    if (open.entries === null) open.entries = ['.', '..', ...this.files.children(open.path)];
    let done = 0;
    while (open.offset < open.entries.length) {
      const name = open.entries[open.offset];
      const text = encoder.encode(name);
      const length = (19 + text.length + 1 + 7) & ~7;
      if (done + length > size) return done || -EINVAL;
      const node = this.files.nodes.get(this.files.resolve(open.path + '/' + name));
      const at = address + done;
      this.data.setBigInt64(at, BigInt(node.inode), true);
      this.data.setBigInt64(at + 8, BigInt(open.offset + 1), true);
      this.data.setUint16(at + 16, length, true);
      this.bytes[at + 18] = node.directory ? 4 : 8;
      this.bytes.set(text, at + 19);
      this.bytes.fill(0, at + 19 + text.length, at + length);
      done += length;
      open.offset++;
    }
    return done;
  }
  remove(path, directory) {
    const node = this.files.nodes.get(path);
    if (node === undefined) return -ENOENT;
    if (directory !== node.directory) return directory ? -ENOTDIR : -EISDIR;
    if (directory && this.files.children(path).length) return -ENOTEMPTY;
    this.files.nodes.delete(path);
    return 0;
  }
  rename(from, to) {
    const node = this.files.nodes.get(from);
    if (node === undefined || !this.files.nodes.has(this.files.parent(to))) return -ENOENT;
    const moved = [...this.files.nodes].filter(([name]) => name === from || name.startsWith(from + '/'));
    for (const [name] of moved) this.files.nodes.delete(name);
    for (const [name, item] of moved) this.files.nodes.set(to + name.slice(from.length), item);
    return 0;
  }
  makeDirectory(path) {
    if (this.files.nodes.has(path)) return -EEXIST;
    if (!this.files.nodes.has(this.files.parent(path))) return -ENOENT;
    this.files.nodes.set(path, this.files.directory());
    return 0;
  }

  // Time

  clock(id) {
    // CLOCK_REALTIME and its coarse form count from 1970; the others from here.
    return id === 0 || id === 5 ? performance.timeOrigin + performance.now() : performance.now() - this.started;
  }
  sleep(milliseconds) {
    // Blocking is all a synchronous call can do. A browser's main thread may
    // not wait on an Atomics cell, so it spins there.
    const end = performance.now() + milliseconds;
    try {
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, milliseconds);
    } catch { /* The loop below waits instead. */ }
    while (performance.now() < end);
    return 0;
  }
  duration(address) {
    return Number(this.data.getBigInt64(address, true)) * 1000 + Number(this.data.getBigInt64(address + 8, true)) / 1e6;
  }
  /** Files and standard streams are always ready; nothing else can become so. */
  poll(records, count, timeout) {
    let ready = 0;
    for (let index = 0; index < count; index += 1) {
      const record = records + index * 8;
      const descriptor = this.data.getInt32(record, true);
      let events = 0;
      if (descriptor >= 0) events = this.descriptors.has(descriptor) ? this.data.getInt16(record + 4, true) & 5 : 32;
      this.data.setInt16(record + 6, events, true);
      if (events !== 0) ready += 1;
    }
    if (ready !== 0 || timeout === 0) return ready;
    if (timeout < 0) throw new Error('deadlock: the only thread waits for an event that cannot come');
    this.sleep(timeout);
    return 0;
  }
  random(address, size) {
    for (let done = 0; done < size; done += 65536) {
      crypto.getRandomValues(this.bytes.subarray(address + done, address + Math.min(size, done + 65536)));
    }
    return size;
  }

  call(number, a, b, c, d, e) {
    switch (number) {
      case 0: return this.read(a, b, c);
      case 1: return this.write(a, b, c);
      case 2: return this.open(this.path(AT_FDCWD, a), b, c);
      case 3: return this.close(a);
      case 4: case 6: return this.statusOf(this.path(AT_FDCWD, a), b);
      case 5: { const open = this.descriptors.get(a); return open === undefined ? -EBADF : this.status(open.node, b); }
      case 7: return this.poll(a, b, c);
      case 8: return this.seek(a, b, c);
      case 9: return e !== -1 && !(d & 32) ? -ENOSYS : this.map(b);
      case 10: return 0; // mprotect: linear memory has no page rights
      case 11: return this.unmap(a, b);
      case 13: return this.signalAction(a, b, c);
      case 131: return 0;
      case 14: return this.signalMask(a, b, c, d);
      case 127: this.data.setBigUint64(a, this.pending, true); return 0;
      case 128: return -EAGAIN;
      case 16: return -ENOTTY;
      case 17: return this.read(a, b, c, d);
      case 18: return this.write(a, b, c, d);
      case 19: return this.vectors(b, c, (start, size) => this.read(a, start, size));
      case 20: return this.vectors(b, c, (start, size) => this.write(a, start, size));
      case 21: return this.files.nodes.has(this.path(AT_FDCWD, a)) ? 0 : -ENOENT;
      case 24: return 0;
      case 28: if (c === 4) this.bytes.fill(0, a, a + b); return 0;
      case 32: return this.duplicate(a, 3);
      case 33: {
        const open = this.descriptors.get(a);
        if (open === undefined || b < 0) return -EBADF;
        if (a !== b) { this.close(b); this.descriptors.set(b, open); }
        return b;
      }
      case 35: return this.sleep(this.duration(a));
      case 39: case 186: return 1;
      case 60: case 231: throw new ExitStatus(a & 255);
      case 62: case 200: return a === 1 ? this.signal(b) : -ESRCH;
      case 234: return a === 1 && b === 1 ? this.signal(c) : -ESRCH;
      case 63: {
        this.bytes.fill(0, a, a + 390);
        ['Linux', 'wasm', '1', 'pcc', 'wasm64'].forEach((name, index) => this.bytes.set(encoder.encode(name), a + index * 65));
        return 0;
      }
      case 72: return this.control(a, b, c);
      case 74: case 75: return this.descriptors.has(a) ? 0 : -EBADF;
      case 77: { const open = this.descriptors.get(a); if (!open || !open.node) return -EBADF; this.files.resize(open.node, b); return 0; }
      case 79: {
        const name = encoder.encode(this.directory + '\0');
        if (b < name.length) return -ERANGE;
        this.bytes.set(name, a);
        return name.length;
      }
      case 80: {
        const path = this.path(AT_FDCWD, a), node = this.files.nodes.get(path);
        if (node === undefined || !node.directory) return node === undefined ? -ENOENT : -ENOTDIR;
        this.directory = path;
        return 0;
      }
      case 82: return this.rename(this.path(AT_FDCWD, a), this.path(AT_FDCWD, b));
      case 264: return this.rename(this.path(a, b), this.path(c, d));
      case 83: return this.makeDirectory(this.path(AT_FDCWD, a));
      case 84: return this.remove(this.path(AT_FDCWD, a), true);
      case 87: return this.remove(this.path(AT_FDCWD, a), false);
      case 89: return this.files.nodes.has(this.path(AT_FDCWD, a)) ? -EINVAL : -ENOENT;
      case 90: return this.permissions(this.path(AT_FDCWD, a), b);
      case 91: { const open = this.descriptors.get(a); return open && open.path ? this.permissions(open.path, b) : -EBADF; }
      case 96: { const now = this.clock(0); this.time(a, now); this.data.setBigInt64(a + 8, BigInt(Math.floor(now % 1000 * 1000)), true); return 0; }
      case 102: case 104: case 107: case 108: return 1000;
      case 202: {
        // One thread: nobody can wake a sleeper, so only a timed wait ends.
        if ((b & 127) !== 0) return 0;
        if (this.data.getInt32(a, true) !== c) return -EAGAIN;
        if (d === 0) throw new Error('deadlock: the only thread waits for another one');
        this.sleep(this.duration(d));
        return -ETIMEDOUT;
      }
      case 204: if (b < 8) return -EINVAL; this.bytes.fill(0, c, c + 8); this.bytes[c] = 1; return 8;
      case 217: return this.entries(a, b, c);
      case 228: this.time(b, this.clock(a)); return 0;
      case 229: if (b) this.time(b, 0.001); return 0;
      case 230: return this.sleep(this.duration(c) - (b & 1 ? this.clock(a) : 0));
      case 257: return this.open(this.path(a, b), c, d);
      case 258: return this.makeDirectory(this.path(a, b));
      case 262: {
        if (this.bytes[b] === 0) { const open = this.descriptors.get(a); return open === undefined ? -EBADF : this.status(open.node, c); }
        return this.statusOf(this.path(a, b), c);
      }
      case 263: return this.remove(this.path(a, b), Boolean(c & AT_REMOVEDIR));
      case 268: return this.permissions(this.path(a, b), c);
      case 269: return this.files.nodes.has(this.path(a, b)) ? 0 : -ENOENT;
      case 318: return this.random(a, b);
      default:
        if (this.options.trace) this.options.trace(number);
        return -ENOSYS;
    }
  }

  /** argc, argv, envp and their strings, as a kernel leaves them. */
  initialBlock(args, environment) {
    this.files.put('/proc/self/cmdline', encoder.encode(args.map((word) => word + '\0').join('')));
    const strings = [...args, null, ...Object.entries(environment).map(([key, value]) => key + '=' + value), null];
    const encoded = strings.map((item) => item === null ? null : encoder.encode(item));
    const words = 1 + encoded.length + 2;
    let size = words * 8;
    for (const item of encoded) if (item !== null) size += item.length + 1;
    const block = this.map(size);
    let text = block + words * 8;
    this.data.setBigInt64(block, BigInt(args.length), true);
    encoded.forEach((item, index) => {
      if (item === null) return;
      this.data.setBigInt64(block + 8 + index * 8, BigInt(text), true);
      this.bytes.set(item, text);
      text += item.length + 1;
    });
    return BigInt(block);
  }
}

/** Whole lines to the console; Node and Deno write their own streams. */
function consoleWriter() {
  const process = globalThis.process;
  if (process && process.stdout && process.stdout.write) {
    return (stream, chunk) => { (stream === 2 ? process.stderr : process.stdout).write(chunk); };
  }
  const pending = ['', '', ''];
  const decoders = [null, new TextDecoder(), new TextDecoder()];
  const show = (stream, line) => (stream === 2 ? console.error : console.log)(line);
  const write = (stream, chunk) => {
    const lines = (pending[stream] + decoders[stream].decode(chunk, { stream: true })).split('\n');
    pending[stream] = lines.pop();
    for (const line of lines) show(stream, line);
  };
  write.end = () => pending.forEach((line, stream) => { if (line) show(stream, line); pending[stream] = ''; });
  return write;
}

/**
 * Compile and link one pcc module without running it.
 *
 * `source` is bytes, a compiled module, or a Response (or a promise of one).
 * Options: `args`, `env`, `stdin` (text, bytes, or a function from a size to
 * at most that many bytes), `files` (path to text or bytes),
 * `write(stream, bytes)`, and `imports`, extra functions the program declares.
 */
export async function instantiate(source, options = {}) {
  const host = new Host(options);
  const imports = { env: {
    pcc_host_syscall: (number, a, b, c, d, e, f) =>
      BigInt(host.call(Number(number), Number(a), Number(b), Number(c), Number(d), Number(e), Number(f))),
    ...(options.imports || {}),
  } };
  source = await source;
  let module = source;
  if (!(source instanceof WebAssembly.Module)) {
    module = typeof Response !== 'undefined' && source instanceof Response
      ? await WebAssembly.compile(await source.arrayBuffer()) : await WebAssembly.compile(source);
  }
  const instance = await WebAssembly.instantiate(module, imports);
  host.attach(instance.exports.memory, instance.exports.__indirect_function_table, Number(instance.exports.__heap_base.value));
  return { instance, exports: instance.exports, host, files: host.files };
}

/** The bytes of a module that is written as text: gzip data in base64. */
export async function unpack(text) {
  const bytes = Uint8Array.fromBase64
    ? Uint8Array.fromBase64(text) : Uint8Array.from(atob(text), (letter) => letter.charCodeAt(0));
  return new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
}

/** Run a program to its end and return its exit status. */
export async function run(source, options = {}) {
  const program = await instantiate(source, options);
  const block = program.host.initialBlock(options.args || ['program'], options.env || {});
  try {
    program.exports._start(block);
  } catch (error) {
    if (error instanceof ExitStatus) return error.status;
    throw error;
  } finally {
    if (program.host.output.end) program.host.output.end();
  }
  return 0;
}
