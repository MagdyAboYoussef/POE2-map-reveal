"""Path of Exile 2's bundle files: reading them, and packing our own.

The game keeps its files in Bundles2/*.bundle.bin. One index, Bundles2/_.index.bin, says which bundle
holds each file. Both use the same container: a header, a table of block sizes, then 256 KB blocks.
"""
import struct

import ooz  # pip install pyooz

CHUNK = 0x40000


class Problem(Exception):
    """Something we can explain to the user in a sentence or two."""


def unpack(data, start=0, size=None):
    """The content of a bundle, or only `size` bytes of it from `start` on."""
    head = struct.unpack_from("<I", data, 8)[0]
    total, _, count, block = struct.unpack_from("<QQII", data, 20)
    sizes = struct.unpack_from(f"<{count}I", data, 60)
    end = total if size is None else start + size
    out, pos = [], 12 + head
    for i, packed in enumerate(sizes):
        if start < (i + 1) * block and i * block < end:
            out.append(ooz.decompress(data[pos:pos + packed], min(block, total - i * block)))
        pos += packed
    first = start // block * block
    return b"".join(out)[start - first:end - first]


def pack(raw):
    """Stored blocks (CC 06 + raw bytes), the way the game itself saves data that doesn't compress."""
    blocks = [b"\xcc\x06" + raw[i:i + CHUNK] for i in range(0, len(raw), CHUNK)]
    size, n = sum(map(len, blocks)), len(blocks)
    return b"".join([
        struct.pack("<IIIIIQQII16x", len(raw), size, 48 + 4 * n, 8, 1, len(raw), size, n, CHUNK),
        struct.pack(f"<{n}I", *map(len, blocks)), *blocks])


def path_hash(path):
    """MurmurHash64A of the lowercase path, with the game's seed."""
    mul, mask = 0xC6A4A7935BD1E995, (1 << 64) - 1
    data = path.lower().encode()
    h, end = 0x1337B33F ^ (len(data) * mul & mask), len(data) // 8 * 8
    for i in range(0, end, 8):
        k = int.from_bytes(data[i:i + 8], "little") * mul & mask
        h = (h ^ ((k ^ k >> 47) * mul & mask)) * mul & mask
    if data[end:]:
        h = (h ^ int.from_bytes(data[end:], "little")) * mul & mask
    h = (h ^ h >> 47) * mul & mask
    return h ^ h >> 47


class Index:
    """The unpacked index: bundle names, then one 20-byte record per file (hash, bundle, offset, size)."""

    def __init__(self, raw):
        self.raw, self.names, pos = raw, [], 4
        self._found, self._contents = {}, {}            # what was looked up before, by path
        for _ in range(struct.unpack_from("<I", raw)[0]):
            n = struct.unpack_from("<I", raw, pos)[0]
            self.names.append(raw[pos + 4:pos + 4 + n].decode())
            pos += 8 + n
        self.names_end = pos
        self.files = pos + 4
        self.files_end = self.files + 20 * struct.unpack_from("<I", raw, pos)[0]

    def find(self, path):
        """(position of the record, bundle number, offset, size), or None. Searches millions of records, but only once."""
        if path not in self._found:
            key = struct.pack("<Q", path_hash(path))
            at = self.raw.find(key, self.files, self.files_end)
            while at >= 0 and (at - self.files) % 20:
                at = self.raw.find(key, at + 1, self.files_end)
            self._found[path] = None if at < 0 else (at, *struct.unpack_from("<III", self.raw, at + 8))
        return self._found[path]

    def read(self, load, path):
        """load: gives the content of a file in Bundles2. Each file is only read once."""
        if path not in self._contents:
            found = self.find(path)
            if not found:
                raise Problem("A game update moved this file, so this option needs an update.")
            _, bundle, offset, size = found
            self._contents[path] = unpack(load(f"{self.names[bundle]}.bundle.bin"), offset, size)
        return self._contents[path]

    def paths(self, start):
        """Every file in the folder `start`, like "metadata/", and in the folders inside it. The index lists its five
        million files folder by folder, so a folder whose first file is somewhere else is skipped as a whole."""
        start, pos = start.encode(), self.files_end
        count = struct.unpack_from("<I", self.raw, pos)[0]
        names, out = unpack(self.raw[pos + 4 + 20 * count:]), []
        for _, at, size, _ in struct.iter_unpack("<QIII", memoryview(self.raw)[pos + 4:pos + 4 + 20 * count]):
            end, bases, building = at + size, [], False
            while at <= end - 4:
                number = struct.unpack_from("<I", names, at)[0]
                at += 4
                if not number:                          # a zero switches between "beginnings of names" and "names"
                    building = not building
                    if building:
                        bases = []
                    continue
                stop = names.index(b"\0", at)
                name, at = names[at:stop], stop + 1
                if number <= len(bases):
                    name = bases[number - 1] + name
                if building:
                    bases.append(name)
                elif name.startswith(start):
                    out.append(name.decode())
                else:
                    break
        return out

    def find_many(self, paths):
        """{path: what find gives}, for the ones that exist. Many paths take one pass over the records, not one each."""
        if len(paths) < 50:
            return {path: found for path in paths if (found := self.find(path))}
        wanted = {path_hash(path): path for path in paths}
        return {wanted[key]: (self.files + 20 * i, *where)
                for i, (key, *where) in enumerate(struct.iter_unpack("<QIII", memoryview(self.raw)[self.files:self.files_end]))
                if key in wanted}

    def read_many(self, load, paths):
        """(path, content) of each file that exists. Every bundle is loaded and unpacked once."""
        bundles = {}
        for path, (_, bundle, offset, size) in self.find_many(paths).items():
            bundles.setdefault(bundle, []).append((path, offset, size))
        for bundle, files in bundles.items():
            content = unpack(load(f"{self.names[bundle]}.bundle.bin"))
            for path, offset, size in files:
                yield path, content[offset:offset + size]

    def redirect(self, files, bundle_name):
        """Point the given files at one new bundle. Returns (bundle content, new index), both unpacked."""
        raw, found, offset = bytearray(self.raw), self.find_many(files), 0
        for path, data in files.items():
            struct.pack_into("<III", raw, found[path][0] + 8, len(self.names), offset, len(data))
            offset += len(data)
        name = bundle_name.encode()
        raw[self.names_end:self.names_end] = struct.pack("<I", len(name)) + name + struct.pack("<I", offset)
        struct.pack_into("<I", raw, 0, len(self.names) + 1)
        return b"".join(files.values()), bytes(raw)
