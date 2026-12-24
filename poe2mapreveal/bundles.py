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

    def redirect(self, files, bundle_name):
        """Point the given files at one new bundle. Returns (bundle content, new index), both unpacked."""
        raw, content = bytearray(self.raw), b""
        for path, data in files.items():
            struct.pack_into("<III", raw, self.find(path)[0] + 8, len(self.names), len(content), len(data))
            content += data
        name = bundle_name.encode()
        raw[self.names_end:self.names_end] = struct.pack("<I", len(name)) + name + struct.pack("<I", len(content))
        struct.pack_into("<I", raw, 0, len(self.names) + 1)
        return content, bytes(raw)
