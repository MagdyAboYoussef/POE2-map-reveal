"""Runs the whole tool on a tiny made-up game. No real game files are needed or used.

  python -m unittest discover tests
"""
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from poe2mapreveal import game as g
from poe2mapreveal.bundles import Index, Problem, pack, path_hash, unpack
from poe2mapreveal.features import FEATURES, MOVED, OTHER_TOOL

PATHS = {f.id: list(f.files) for f in FEATURES}
SHADER, ATLAS, ZOOM = PATHS["map"][0], PATHS["atlas"][0], PATHS["zoom"][0]
FOG, ASH = PATHS["delirium"]
ALL = [f.id for f in FEATURES]

FILES = {                                         # only the lines the tool looks for
    SHADER: "float4 x;\r\n\tif(visibility_walkable_revealed > 0)\r\n\t\treturn x;\r\n".encode("ascii"),
    ATLAS: json.dumps({"version": 3, "nodes": [{"a": 1}], "links": [{"b": 2}]}).encode("utf-16"),
    ZOOM: "Positioned\r\n{\r\n\tteam = 1\r\n}\r\n".encode("utf-16"),
    FOG: 'version 3\r\nextends "Metadata/FmtParent"\r\nRenderPasses = \'x/fogAttachment_ao_pass0.mat\''.encode("utf-16"),
    ASH: 'version 3\r\nextends "Metadata/Parent"\r\nParticleEffects { "x/weather/ashes/box.pet" }'.encode("utf-16"),
    "data/untouched.txt": b"hello",
}


def make_game(folder, files):
    """Two bundles and an index, in the game's own format."""
    records, names, bundles = [], ["Tiny.A", "Folders/b"], [b"", b""]
    for i, (path, data) in enumerate(files.items()):
        n = i % 2
        records.append(struct.pack("<QIII", path_hash(path), n, len(bundles[n]), len(data)))
        bundles[n] += data
    raw = struct.pack("<I", len(names))
    for name, content in zip(names, bundles):
        raw += struct.pack("<I", len(name)) + name.encode() + struct.pack("<I", len(content))
        out = folder / "Bundles2" / f"{name}.bundle.bin"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(pack(content))
    raw += struct.pack("<I", len(records)) + b"".join(records) + b"the folder list, which must stay as it is"
    (folder / "Bundles2" / "_.index.bin").write_bytes(pack(raw))


class ToolTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "game"
        for target, value in (("DATA", self.root / "data"), ("game_running", lambda: False)):
            patch = mock.patch.object(g, target, value)
            patch.start()
            self.addCleanup(patch.stop)
        make_game(self.folder, FILES)
        self.index_file = self.folder / "Bundles2" / "_.index.bin"
        self.original = self.snapshot()
        self.game = g.Game(self.folder)

    def snapshot(self):
        return {p.relative_to(self.folder).as_posix(): p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}

    def read(self, path, encoding="utf-16"):
        return Index(unpack(self.index_file.read_bytes())).read(self.folder / "Bundles2", path).decode(encoding)

    def test_all_features_on_and_off(self):
        self.assertEqual(self.game.status(), {"on": [], "problems": {}})
        steps = []
        self.game.apply(ALL, lambda n, total, text: steps.append((n, total)))
        self.assertEqual(steps, [(i, 5) for i in range(1, 6)])
        self.assertIn("\tres_color = max(res_color, 0.1800f);\r\n\tif(visibility_walkable_revealed", self.read(SHADER, "ascii"))
        self.assertEqual(json.loads(self.read(ATLAS)), {"version": 3, "nodes": [], "links": []})
        self.assertIn("\tteam = 1\r\n\ton_initial_position_set = { CreateCameraZoomNode(5000.0, 5000.0, 2.4); }\r\n", self.read(ZOOM))
        self.assertNotIn("RenderPasses", self.read(FOG))
        self.assertNotIn("ParticleEffects", self.read(ASH))
        self.assertEqual(self.read("data/untouched.txt", "ascii"), "hello")
        self.assertEqual(self.game.status()["on"], ALL)
        now = self.snapshot()
        for path, data in self.original.items():   # the game's own bundles are never edited
            if not path.endswith("_.index.bin"):
                self.assertEqual(now[path], data)
        self.game.restore()
        self.assertEqual(self.snapshot(), self.original)
        self.assertFalse(self.game.backup.exists())

    def test_changing_a_choice_starts_from_the_original(self):
        self.game.apply(ALL)
        self.game.apply(["zoom"])
        self.assertEqual(self.read(ZOOM).count("CreateCameraZoomNode"), 1)
        self.assertIn("RenderPasses", self.read(FOG))
        self.assertEqual(len(list((self.folder / "Bundles2" / "POE2MapReveal").iterdir())), 1)
        self.game.apply([])                        # nothing chosen = everything off
        self.assertEqual(self.snapshot(), self.original)

    def test_state_from_version_1_0(self):
        """Version 1.0 had sliders and saved a value with each option."""
        self.game.apply(["map", "zoom"])
        state = json.loads((self.game.backup / "state.json").read_text())
        state["patched"] = {key: {"map": 0.3, "zoom": 3.0} for key in state["patched"]}
        (self.game.backup / "state.json").write_text(json.dumps(state))
        self.assertEqual(self.game.status()["on"], ["map", "zoom"])
        self.game.apply(ALL)
        self.game.restore()
        self.assertEqual(self.snapshot(), self.original)

    def test_power_cut_while_applying(self):
        """Stop at every single write, then restore must still work."""
        real = g.write
        for first in ([], ["zoom"]):
            for cut in range(1, 5):
                if first:
                    self.game.apply(first)
                count = 0

                def write(path, data):
                    nonlocal count
                    count += 1
                    if count == cut:
                        raise OSError("power cut")
                    real(path, data)
                with mock.patch.object(g, "write", write):
                    try:
                        self.game.apply(ALL)
                    except OSError:
                        pass
                self.game.status()
                self.game.restore()
                self.assertEqual(self.snapshot(), self.original, (first, cut))

    def test_game_update_after_applying(self):
        self.game.apply(ALL)
        self.index_file.write_bytes(self.original["Bundles2/_.index.bin"])   # what a Steam update does
        self.assertEqual(self.game.status()["on"], [])
        self.game.apply(["map"])
        self.game.restore()
        self.assertEqual(self.snapshot(), self.original)

    def test_update_that_changes_a_file_only_stops_that_feature(self):
        make_game(self.folder, {**FILES, ZOOM: "Positioned { team = 2 }".encode("utf-16")})
        self.assertEqual(self.game.status()["problems"], {"zoom": MOVED})
        before = self.snapshot()
        with self.assertRaisesRegex(Problem, "Zoom out"):
            self.game.apply(ALL)
        self.assertEqual(self.snapshot(), before)
        self.game.apply(["map"])

    def test_missing_file(self):
        make_game(self.folder, {k: v for k, v in FILES.items() if k != ATLAS})
        self.assertIn("atlas", self.game.status()["problems"])

    def test_changes_from_another_tool(self):
        other = {}
        for feature in FEATURES:
            other.update(feature.build(FILES.__getitem__))
        make_game(self.folder, {**FILES, **other})
        self.assertEqual(self.game.status()["problems"], {f.id: OTHER_TOOL for f in FEATURES})

    def test_another_tool_changed_the_index_after_us(self):
        self.game.apply(ALL)
        self.index_file.write_bytes(self.index_file.read_bytes() + b"x")
        before = self.snapshot()
        for action in (self.game.status, self.game.restore, lambda: self.game.apply(["map"])):
            with self.assertRaisesRegex(Problem, "Another tool"):
                action()
        self.assertEqual(self.snapshot(), before)

    def test_missing_or_damaged_backup(self):
        self.game.apply(ALL)
        saved = self.game.backup / "_.index.bin"
        saved.write_bytes(b"damaged")
        self.assertRaisesRegex(Problem, "damaged", self.game.restore)
        saved.unlink()
        self.assertRaisesRegex(Problem, "missing", self.game.restore)

    def test_game_running(self):
        with mock.patch.object(g, "game_running", lambda: True):
            self.assertRaisesRegex(Problem, "running", self.game.apply, ALL)
            self.assertRaisesRegex(Problem, "running", self.game.restore)
        self.assertEqual(self.snapshot(), self.original)

    def test_steam_is_updating(self):
        """Steam removes the index while it checks or updates the game."""
        self.index_file.unlink()
        self.assertRaisesRegex(Problem, "Steam is updating", g.Game, self.folder)

    def test_wrong_folder(self):
        self.assertRaisesRegex(Problem, "Bundles2", g.Game, self.root)


if __name__ == "__main__":
    unittest.main()
