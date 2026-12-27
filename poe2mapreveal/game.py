"""Finds the game, switches features on, and puts the original files back.

The game's own bundles are never edited. Changed files go into one new bundle, and the index is replaced by
a copy that points at it. Steam and Epic keep these files in a Bundles2 folder: FolderGame. The standalone
version keeps them inside Content.ggpk: PackedGame.
"""
import ctypes
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
from pathlib import Path

from .bundles import Index, Problem, pack, unpack
from .features import FEATURES
from .ggpk import Ggpk

DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "POE2MapReveal"
STEAM_ID = 2694490                                   # Path of Exile 2 on Steam
OURS = "POE2MapReveal"                               # the name of every bundle of ours starts with this


def with_values(chosen):
    """{feature id: value of its setting, or None}, from such a dict or from just the ids."""
    values = chosen if isinstance(chosen, dict) else {}
    features = {f.id: f for f in FEATURES}
    return {id: features[id].fit(values.get(id)) if id in features else None for id in chosen}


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


def registry(path, name):
    """A text value of the current user, or ""."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return str(winreg.QueryValueEx(key, name)[0])
    except (ImportError, OSError):
        return ""


def drives():
    """The hard drives of this PC, without network drives, USB sticks and discs."""
    try:
        return [Path(d) for d in os.listdrives() if ctypes.windll.kernel32.GetDriveTypeW(d) == 3]
    except (AttributeError, OSError):
        return []


def epic_games():
    """[(folder, the address that starts it)] of every Path of Exile 2 that the Epic launcher knows."""
    epic, games = Path(os.environ.get("ProgramData") or r"C:\ProgramData") / "Epic/EpicGamesLauncher/Data/Manifests", []
    for manifest in sorted(epic.glob("*.item")):
        try:
            app = json.loads(manifest.read_text(encoding="utf-8"))
            if "path of exile 2" in app["DisplayName"].lower():
                name = "%3A".join(app.get(key, "") for key in ("CatalogNamespace", "CatalogItemId", "AppName"))
                games.append((Path(app["InstallLocation"]), f"com.epicgames.launcher://apps/{name}?action=launch&silent=true"))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
    return games


def installed_games():
    """Where the standalone version says it is, and its usual place."""
    installed = registry(r"Software\GrindingGearGames\Path of Exile 2", "InstallLocation")
    programs = Path(os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)")
    return ([Path(installed)] if installed else []) + sorted((programs / "Grinding Gear Games").glob("Path of Exile 2*"))


def start_game(folder):
    """Starts the game the usual way: through Steam or Epic, or its own program for the standalone version."""
    folder = Path(folder)
    if game_running():
        raise Problem("Path of Exile is already running.")
    if [part.lower() for part in folder.parts[-3:-1]] == ["steamapps", "common"]:
        target = f"steam://rungameid/{STEAM_ID}"
    elif (folder / ".egstore").is_dir():
        target = next((address for where, address in epic_games() if where == folder), None)
    elif folder in installed_games():
        target = next((str(folder / name) for name in ("PathOfExile.exe", "PathOfExile_x64.exe") if (folder / name).is_file()), None)
    else:
        target = None                               # found by its name only, so its programs could be anybody's
    try:
        if not target:
            raise OSError
        os.startfile(target, cwd=str(folder))
    except OSError:
        raise Problem("The game couldn't be started from here. Your options are ready, so start it the way you always do.")


def find_games():
    """Every Path of Exile 2 on this PC: from Steam, standalone and from Epic."""
    programs = Path(os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)")
    libraries = [Path(p) for p in (registry(r"Software\Valve\Steam", "SteamPath"), programs / "Steam") if p]
    for root in list(libraries):
        try:
            text = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
            libraries += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
        except OSError:
            pass
    games = [library / "steamapps" / "common" / "Path of Exile 2" for library in libraries]

    games += installed_games()
    games += [folder for folder, _ in epic_games()]

    # A standalone game that was moved or copied has no registry entry. The one updated last is the one in use.
    moved = [folder for drive in drives() for where in ("", "*/", "*/Grinding Gear Games/")
             for folder in drive.glob(where + "Path of Exile 2*") if (folder / "Content.ggpk").is_file()]
    games += sorted(moved, key=lambda folder: (folder / "Content.ggpk").stat().st_mtime, reverse=True)
    return list(dict.fromkeys(game for game in games if is_game(game)))


def is_game(folder):
    return (Path(folder) / "Bundles2").is_dir() or (Path(folder) / "Content.ggpk").is_file()


def open_game(folder):
    if not folder or not is_game(folder):
        raise Problem("That isn't a Path of Exile 2 folder. Pick the one with Bundles2 or Content.ggpk inside.")
    loose = (Path(folder) / "Bundles2" / "_.index.bin").exists() or not (Path(folder) / "Content.ggpk").exists()
    return (FolderGame if loose else PackedGame)(folder)


class Game:
    """What both kinds have in common. It remembers what it has read, so use a new one for every click. Each kind adds:

    _load()      reads the game: (Index of the original files, {feature id: value} of what is on now)
    _file(name)  the content of an original file in Bundles2
    _write()     puts our bundle and our index in place
    _undo()      puts the original index back
    """

    def __init__(self, folder):
        self.folder = Path(folder)
        # One backup per game folder, so two installs never mix.
        self.backup = DATA / "backup" / sha(str(self.folder.resolve()).lower().encode())[:12]
        self._parsed = None, None                                   # (sha, Index) of the last index

    def _state(self, needed=True):
        try:
            return json.loads((self.backup / "state.json").read_text())
        except (OSError, ValueError):
            if not needed:
                return {}
            raise Problem("The backup of your original files is missing. " + self.repair)

    def _parse(self, data, digest):
        """The Index in this data. Unpacking one is the slowest step of all, so the last one is kept."""
        if self._parsed[0] != digest:
            self._parsed = digest, Index(unpack(data))
        return self._parsed[1]

    def _changed_by_others(self):
        return Problem("Another tool changed the game after this one. Switch that tool off first. "
                       "If that doesn't help: " + self.repair)

    def status(self):
        """{"on": [feature ids], "values": {feature id: value}, "problems": {feature id: why it can't be used}}"""
        index, on = self._load()
        problems = {}
        for feature in FEATURES:
            try:
                feature.build(lambda path: index.read(self._file, path))
            except Problem as e:
                problems[feature.id] = str(e)
            except (OSError, UnicodeError):
                problems[feature.id] = "This game file can't be read."
        return {"on": list(on), "values": {id: value for id, value in on.items() if value is not None}, "problems": problems}

    def _check_ready(self):
        if game_running():
            raise Problem("Path of Exile is running. Close it, then try again.")

    def apply(self, wanted, step=lambda number, total, text: None):
        """wanted: the feature ids to switch on, or {feature id: value}. Returns what is on now, with the values.
        Always starts from the original files, so changes never stack."""
        self._check_ready()
        wanted = with_values(wanted)
        chosen = [f for f in FEATURES if f.id in wanted]
        if not chosen:
            return self.restore(step)
        DATA.mkdir(parents=True, exist_ok=True)
        if any(shutil.disk_usage(p).free < 1 << 30 for p in (self.folder, DATA)):
            raise Problem("There is less than 1 GB free on your disk. Make some room, then try again.")

        step(1, 5, "Reading the game's index")
        index, _ = self._load()
        step(2, 5, "Changing the files")
        on, files = {f.id: wanted[f.id] for f in chosen}, {}
        for feature in chosen:
            try:                                                        # two features can change the same file
                files.update(feature.build(lambda path: files[path] if path in files else index.read(self._file, path),
                                           on[feature.id]))
                if feature.search:
                    files.update(feature.search(index, self._file))
            except Problem as e:
                raise Problem(f"{feature.title}: {e}")
        name = self._new_name()
        content, raw_index = index.redirect(files, name)
        bundle, new_index = pack(content), pack(raw_index)

        step(3, 5, "Checking the result")
        again, stored = Index(unpack(new_index)), unpack(bundle)
        found = again.find_many(files)
        for path, data in files.items():
            _, number, offset, size = found.get(path) or (0, 0, 0, 0)          # a file that isn't found fails below
            if again.names[number] != name or stored[offset:offset + size] != data:
                raise Problem("The self-check failed, so nothing was changed.")
        self._write(name, bundle, new_index, on, step)
        return on

    def ensure(self, wanted, step=lambda number, total, text: None):
        """Like apply, but does nothing if exactly this is on already."""
        on = self._load()[1]
        return on if with_values(wanted) == on else self.apply(wanted, step)

    def restore(self, step=lambda number, total, text: None):
        self._check_ready()
        step(1, 2, "Reading the backup")
        _, on = self._load()
        step(2, 2, "Putting the original files back")
        self._undo(on)
        shutil.rmtree(self.backup, ignore_errors=True)
        return {}


class FolderGame(Game):
    """Steam and Epic. The backup is a copy of the original index."""

    NAMES = (OURS + "/0", OURS + "/1")        # two names, so a new bundle never overwrites the one in use

    def __init__(self, folder):
        super().__init__(folder)
        epic = (self.folder / ".egstore").is_dir()
        self.repair = ("In the Epic Games Launcher, open your Library, click the three dots next to Path of Exile 2, then "
                       "Manage > Verify." if epic else
                       "In Steam, open Path of Exile 2 > Properties > Installed Files > Verify integrity of game files.")
        self.bundles = self.folder / "Bundles2"
        self.index_file = self.bundles / "_.index.bin"
        if not self.index_file.exists():
            raise Problem(f"The game's index is missing. If {'Epic' if epic else 'Steam'} is updating or checking the game, "
                          "wait until it's done. If not: " + self.repair)

    def _file(self, name):
        return (self.bundles / name).read_bytes()

    def _load(self):
        current = self.index_file.read_bytes()
        self._current_sha, self._on = sha(current), {}
        self._in_use = self._state(needed=False).get("names", {}).get(self._current_sha)
        if not self._in_use:                                            # not an index that we know, so look inside
            index = self._parse(current, self._current_sha)
            self._in_use = next((name for name in self.NAMES if name in index.names), None)
            if not self._in_use:
                self._original, self._original_sha = current, self._current_sha
                return index, {}
        state = self._state()
        try:
            self._original = (self.backup / "_.index.bin").read_bytes()
        except OSError:
            raise Problem("The backup of your original files is missing. " + self.repair)
        if self._current_sha not in state["patched"]:
            raise self._changed_by_others()
        self._original_sha = sha(self._original)
        if self._original_sha != state["original"]:
            raise Problem("The backup of your original files is damaged. " + self.repair)
        self._on = with_values(state["patched"][self._current_sha])
        return self._parse(self._original, self._original_sha), self._on

    def _new_name(self):
        return next(name for name in self.NAMES if name != self._in_use)

    def _write(self, name, bundle, new_index, on, step):
        step(4, 5, "Saving a backup")
        saved = self.backup / "_.index.bin"
        if not self._on and not (saved.exists() and sha(saved.read_bytes()) == self._original_sha):
            write(saved, self._original)
            if sha(saved.read_bytes()) != self._original_sha:
                raise Problem("The backup didn't save correctly, so nothing was changed.")

        step(5, 5, "Writing to the game")
        # The state knows both the index in place and the next one, so a power cut at any point leaves
        # something we can still recognise and restore.
        new_sha = sha(new_index)
        patched, names = {new_sha: on}, {new_sha: name}
        if self._on:
            patched[self._current_sha], names[self._current_sha] = self._on, self._in_use
        write(self.bundles / f"{name}.bundle.bin", bundle)
        write(self.backup / "state.json",
              json.dumps({"original": self._original_sha, "patched": patched, "names": names}).encode())
        write(self.index_file, new_index)
        self._remove_bundles(keep=name)

    def _undo(self, on):
        if on:
            write(self.index_file, self._original)
        self._remove_bundles()

    def _remove_bundles(self, keep=None):
        for name in self.NAMES:
            if name != keep:
                (self.bundles / f"{name}.bundle.bin").unlink(missing_ok=True)
        folder = self.bundles / OURS
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()


class PackedGame(Game):
    """Standalone. Our files go at the end of Content.ggpk, together with a new copy of the Bundles2 folder that
    lists them. Nothing of the original is overwritten except one number: where Bundles2 is. Restoring puts that
    number back and cuts our part off, which gives exactly the original file.

    At every start the game compares the digests of the files directly in Bundles2 with its server, and downloads
    what differs. So our index keeps the original's digest: otherwise the original would come back at the next start.
    A real update has a new digest and is still downloaded. Our bundle goes into Folders, which the game only looks
    into when that folder's own digest has changed."""

    repair = "Run PackCheck.exe in the game folder, then start the game."

    def __init__(self, folder):
        super().__init__(folder)
        self.archive = self.folder / "Content.ggpk"

    def _bundles(self, pack_file):
        """(position of the Bundles2 folder, where in the archive that number is written)"""
        found = pack_file.find(pack_file.root, "Bundles2")
        if not found:
            raise Problem("This Content.ggpk has no Bundles2 folder, so it can't be used.")
        return found

    def _index(self, pack_file, position):
        try:
            data = pack_file.load(pack_file.folder(position), "_.index.bin")
        except FileNotFoundError:
            raise Problem("The game's index is missing. Start the game so that it can finish updating, close it, "
                          "then try again. If that doesn't help: " + self.repair)
        return self._parse(data, sha(data))

    def _is_ours(self, pack_file, here, state):
        """Whether the part we added is still in use, exactly as we wrote it."""
        return bool(state) and here == state["ours"] and state["end"] <= pack_file.size() and \
            sha(pack_file.read(state["start"], state["end"] - state["start"])) == state["added"]

    def _file(self, name):
        with Ggpk(self.archive) as pack_file:
            return pack_file.load(pack_file.folder(self._original), name)

    def _load(self):
        with Ggpk(self.archive) as pack_file:
            here, _ = self._bundles(pack_file)
            state = self._state(needed=False)
            if not self._is_ours(pack_file, here, state):
                index = self._index(pack_file, here)
                self._original, self._end = here, None
                if any(OURS in name for name in index.names):
                    self._state()                                       # says so if the backup is missing
                    raise self._changed_by_others()
                return index, {}                                        # never changed, or a game update replaced our part
            self._original, self._end = state["original"], state["end"]
            return self._index(pack_file, self._original), with_values(state["on"])

    def _new_name(self):
        return f"Folders/{OURS}_0"

    def _write(self, name, bundle, new_index, on, step):
        self._undo(on=self._end)                                        # back to the original first, so parts never pile up
        with Ggpk(self.archive, change=True) as pack_file:
            here, slot = self._bundles(pack_file)
            start = pack_file.size()
            bundles2 = pack_file.folder(here)
            added, ours = pack_file.overlay(bundles2, {
                "_.index.bin": (new_index, pack_file.digest(bundles2, "_.index.bin")),
                f"{name}.bundle.bin": (bundle, hashlib.sha256(bundle).digest())})
            write(self.backup / "state.json", json.dumps(
                {"original": here, "ours": ours, "start": start, "end": start + len(added), "added": sha(added), "on": on}).encode())

            step(4, 5, "Adding the new files")
            try:
                pack_file.write(start, added)
                if sha(pack_file.read(start, len(added))) != sha(added):
                    raise Problem("The new files didn't save correctly, so nothing was changed.")
            except (OSError, Problem):
                pack_file.cut(start)
                raise
            step(5, 5, "Switching them on")
            pack_file.write(slot, struct.pack("<q", ours))              # until this number changes, the game is the original

    def _undo(self, on):
        if not on:
            return
        with Ggpk(self.archive, change=True) as pack_file:
            pack_file.write(self._bundles(pack_file)[1], struct.pack("<q", self._original))
            if pack_file.size() == self._end:                           # if something was added after our part, leave it all
                pack_file.cut(self._state()["start"])
