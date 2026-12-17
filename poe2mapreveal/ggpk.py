"""Content.ggpk, the one big file in which the standalone version keeps its Bundles2 folder.

It is a row of records. Each starts with its length and a four-letter tag: GGPK (the header), PDIR (a folder, which
lists the positions of everything inside it), FILE and FREE. We only add records at the end. A single number, the
position of the Bundles2 folder, then decides whether the game sees its original files or ours.
"""
import os
import struct
from collections import namedtuple

from .bundles import Problem

Folder = namedtuple("Folder", "position name digest entries slots")      # entries: [(name hash, position)]


def name_hash(name):
    """MurmurHash2 of the lowercase name in UTF-16."""
    data, mul, mask = name.lower().encode("utf-16-le"), 0x5BD1E995, 0xFFFFFFFF
    h, end = len(data), len(data) // 4 * 4
    for i in range(0, end, 4):
        k = int.from_bytes(data[i:i + 4], "little") * mul & mask
        h = h * mul & mask ^ (k ^ k >> 24) * mul & mask
    if data[end:]:
        h = (h ^ int.from_bytes(data[end:], "little")) * mul & mask
    h = (h ^ h >> 13) * mul & mask
    return h ^ h >> 15


class Ggpk:
    def __init__(self, path, change=False):
        try:
            self.file = open(path, "r+b" if change else "rb")
        except PermissionError:
            raise Problem("Windows didn't allow opening Content.ggpk. Close the game and its launcher, then try again. "
                          "If that doesn't help, run this app as administrator.")
        try:
            _, tag, version, root = struct.unpack("<I4sIq", self.read(0, 20))
            if tag != b"GGPK" or version not in (2, 3, 4):
                raise Problem("This Content.ggpk has a format that this app doesn't know.")
            self.width, self.encoding = (4, "utf-32-le") if version == 4 else (2, "utf-16-le")
            self.root = self.folder(root)
        except BaseException:
            self.file.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.file.close()

    # ---- reading
    def size(self):
        return self.file.seek(0, os.SEEK_END)

    def read(self, position, size):
        if position < 0 or position + size > self.size():
            raise Problem("Content.ggpk is damaged or still being updated.")
        self.file.seek(position)
        return self.file.read(size)

    def _record(self, position, tag, fields):
        """(values after the tag, digest, name, position and size of what follows the name)"""
        head = struct.calcsize(fields)
        length, found, *values = struct.unpack("<I4s" + fields[1:], self.read(position, 8 + head))
        if found != tag:
            raise Problem("Content.ggpk is damaged or still being updated.")
        text = position + 8 + head + 32
        body = text + values[0] * self.width
        name = self.read(text, values[0] * self.width).decode(self.encoding).rstrip("\0")
        return values, self.read(text - 32, 32), name, body, position + length - body

    def folder(self, position):
        (_, count), digest, name, body, _ = self._record(position, b"PDIR", "<II")
        return Folder(position, name, digest, list(struct.iter_unpack("<Iq", self.read(body, 12 * count))),
                      [body + 12 * i + 4 for i in range(count)])

    def find(self, folder, name):
        """(position of the record, place in the folder where that position is written), or None."""
        wanted = name_hash(name)
        return next(((at, slot) for (h, at), slot in zip(folder.entries, folder.slots) if h == wanted), None)

    def _inside(self, folder, name):
        """The position of something that must be in the folder."""
        found = self.find(folder, name)
        if not found:
            raise FileNotFoundError(name)
        return found[0]

    def load(self, folder, path):
        """The content of a file, for example "Folders/a.bundle.bin" inside Bundles2."""
        *folders, name = path.split("/")
        for part in folders:
            folder = self.folder(self._inside(folder, part))
        _, _, _, body, size = self._record(self._inside(folder, name), b"FILE", "<I")
        return self.read(body, size)

    def digest(self, folder, name):
        """The SHA-256 that is written next to a file."""
        return self._record(self._inside(folder, name), b"FILE", "<I")[1]

    # ---- changing
    def overlay(self, folder, files):
        """A copy of the folder with files added or replaced, as records for the end of the archive.
        files: {path in the folder: (content, digest)}. Returns (the records, the position of the new folder).
        Writes nothing."""
        added = bytearray()
        position = self._copy(folder, files, added, self.size())
        return bytes(added), position

    def _copy(self, folder, files, added, end):
        entries, deeper = dict(folder.entries), {}
        for path, (data, digest) in files.items():
            name, _, rest = path.partition("/")
            if rest:
                deeper.setdefault(name, {})[rest] = data, digest
            else:
                entries[name_hash(name)] = end + len(added)
                added += self._pack(b"FILE", name, (), digest, data)
        for name, inside in deeper.items():
            entries[name_hash(name)] = self._copy(self.folder(self._inside(folder, name)), inside, added, end)
        position = end + len(added)
        # The folder keeps its digest. The game compares it with the server's to see whether there is an update.
        added += self._pack(b"PDIR", folder.name, (len(entries),), folder.digest,
                            b"".join(struct.pack("<Iq", *e) for e in sorted(entries.items())))     # sorted by name hash
        return position

    def _pack(self, tag, name, values, digest, body):
        text = (name + "\0").encode(self.encoding)
        fields = struct.pack(f"<I{len(values)}I", len(text) // self.width, *values)
        return struct.pack("<I4s", 8 + len(fields) + 32 + len(text) + len(body), tag) + fields + digest + text + body

    def write(self, position, data):
        self.file.seek(position)
        self.file.write(data)
        self.file.flush()
        os.fsync(self.file.fileno())

    def cut(self, size):
        self.file.truncate(size)
        self.file.flush()
        os.fsync(self.file.fileno())
