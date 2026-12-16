"""Finds the game, switches features on, and puts the original files back.

The game's own bundles are never edited. Changed files go into one new bundle, and the index is replaced by
a copy that points at it. Restoring means putting the original index back and deleting our bundle.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from .bundles import Index, Problem, pack, unpack
from .features import FEATURES

DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "POE2MapReveal"
OURS = ("POE2MapReveal/0", "POE2MapReveal/1")        # two names, so a new bundle never overwrites the one in use
VERIFY = "In Steam, open Path of Exile 2 > Properties > Installed Files > Verify integrity of game files."


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(path, data):
    """Write to a temporary file first, so a crash never leaves half a file behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def game_running():
    # full path: a bare name would run any tasklist.exe lying next to the app
    tasklist = Path(os.environ.get("SystemRoot") or r"C:\Windows") / "System32" / "tasklist.exe"
    out = subprocess.run([str(tasklist)], capture_output=True, text=True, errors="replace",
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    return "pathofexile" in out.lower()


def find_games():
    """Every Steam library that holds Path of Exile 2."""
    roots = [Path(r"C:\Program Files (x86)\Steam")]
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            roots.insert(0, Path(winreg.QueryValueEx(key, "SteamPath")[0]))
    except (ImportError, OSError):
        pass
    libraries = list(roots)
    for root in roots:
        try:
            text = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
            libraries += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
        except OSError:
            pass
    games = [lib / "steamapps" / "common" / "Path of Exile 2" for lib in libraries]
    return list(dict.fromkeys(g for g in games if (g / "Bundles2").is_dir()))


class Game:
    def __init__(self, folder):
        self.bundles = Path(folder) / "Bundles2"
        self.index_file = self.bundles / "_.index.bin"
        if self.bundles.is_dir() and not self.index_file.exists():
            raise Problem("The game's index is missing. If Steam is updating or checking the game, wait until it's done. "
                          "If not: " + VERIFY)
        if not self.index_file.exists():
            raise Problem("That isn't a Path of Exile 2 folder. Pick the one with Bundles2 inside.")
        # One backup per game folder, so two installs never mix.
        self.backup = DATA / "backup" / sha(str(Path(folder).resolve()).lower().encode())[:12]

    def _load(self):
        """(original index bytes, Index of the original, what is on now, names in the current index). Reads only."""
        current = self.index_file.read_bytes()
        index = Index(unpack(current))
        if not any(name in index.names for name in OURS):
            return current, index, [], index.names
        try:
            state = json.loads((self.backup / "state.json").read_text())
            original = (self.backup / "_.index.bin").read_bytes()
        except (OSError, ValueError):
            raise Problem("The backup of your original files is missing. " + VERIFY)
        if sha(current) not in state["patched"]:
            raise Problem("Another tool changed the game after this one. Switch that tool off first. "
                          "If that doesn't help: " + VERIFY)
        if sha(original) != state["original"]:
            raise Problem("The backup of your original files is damaged. " + VERIFY)
        return original, Index(unpack(original)), list(state["patched"][sha(current)]), index.names

    def status(self):
        """{"on": [feature ids], "problems": {feature id: why it can't be used}}"""
        _, index, on, _ = self._load()
        problems = {}
        for feature in FEATURES:
            try:
                feature.build(lambda path: index.read(self.bundles, path))
            except Problem as e:
                problems[feature.id] = str(e)
            except (OSError, UnicodeError):
                problems[feature.id] = "This game file can't be read."
        return {"on": on, "problems": problems}

    def _check_ready(self):
        if game_running():
            raise Problem("Path of Exile is running. Close it, then try again.")

    def apply(self, wanted, step=lambda number, total, text: None):
        """wanted: the feature ids to switch on. Always starts from the original files, so changes never stack."""
        self._check_ready()
        chosen = [f for f in FEATURES if f.id in wanted]
        if not chosen:
            return self.restore(step)
        DATA.mkdir(parents=True, exist_ok=True)
        if any(shutil.disk_usage(p).free < 1 << 30 for p in (self.bundles, DATA)):
            raise Problem("There is less than 1 GB free on your disk. Make some room, then try again.")

        step(1, 5, "Reading the game's index")
        original, index, on_before, in_use = self._load()
        step(2, 5, "Changing the files")
        on, files = [f.id for f in chosen], {}
        for feature in chosen:
            try:
                files.update(feature.build(lambda path: index.read(self.bundles, path)))
            except Problem as e:
                raise Problem(f"{feature.title}: {e}")
        name = next(n for n in OURS if n not in in_use)
        content, raw_index = index.redirect(files, name)
        bundle, new_index = pack(content), pack(raw_index)

        step(3, 5, "Checking the result")
        again, stored = Index(unpack(new_index)), unpack(bundle)
        for path, data in files.items():
            _, number, offset, size = again.find(path)
            if again.names[number] != name or stored[offset:offset + size] != data:
                raise Problem("The self-check failed, so nothing was changed.")

        step(4, 5, "Saving a backup")
        saved = self.backup / "_.index.bin"
        if not saved.exists() or sha(saved.read_bytes()) != sha(original):
            write(saved, original)
            if sha(saved.read_bytes()) != sha(original):
                raise Problem("The backup didn't save correctly, so nothing was changed.")

        step(5, 5, "Writing to the game")
        # The state knows both the index in place and the next one, so a power cut at any point leaves
        # something we can still recognise and restore.
        patched = {sha(new_index): on}
        if on_before:
            patched[sha(self.index_file.read_bytes())] = on_before
        write(self.bundles / f"{name}.bundle.bin", bundle)
        write(self.backup / "state.json", json.dumps({"original": sha(original), "patched": patched}).encode())
        write(self.index_file, new_index)
        self._remove_bundles(keep=name)
        return on

    def restore(self, step=lambda number, total, text: None):
        self._check_ready()
        step(1, 2, "Reading the backup")
        original, _, on, _ = self._load()
        step(2, 2, "Putting the original files back")
        if on:
            write(self.index_file, original)
        self._remove_bundles()
        shutil.rmtree(self.backup, ignore_errors=True)
        return []

    def _remove_bundles(self, keep=None):
        for name in OURS:
            if name != keep:
                (self.bundles / f"{name}.bundle.bin").unlink(missing_ok=True)
        folder = self.bundles / "POE2MapReveal"
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
