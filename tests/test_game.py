"""Runs the whole tool on a tiny made-up game, once as a folder (Steam, Epic) and once as Content.ggpk (standalone).
No real game files are needed or used.

  python -m unittest discover tests
"""
import hashlib
import importlib
import json
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from poe2mapreveal import far, game as g
from poe2mapreveal.bundles import Index, Problem, pack, path_hash, unpack
from poe2mapreveal.features import FEATURES, MOVED, OTHER_TOOL
from poe2mapreveal.ggpk import Ggpk, name_hash

sys.modules["webview"] = mock.Mock()                      # the tests never open the window
app = importlib.import_module("poe2mapreveal.app")

PATHS = {f.id: list(f.files) for f in FEATURES}
SHADER, ATLAS, ZOOM = PATHS["map"][0], PATHS["atlas"][0], PATHS["zoom"][0]
FOG, ASH = PATHS["delirium"]
CHARACTER, MONSTER, *TRACKERS = PATHS["elite"]            # CHARACTER is the same file as ZOOM
CONTENT = PATHS["content"]
ROOM = "metadata/terrain/maps/tiny/rooms/entrance.arm"       # far icons find it by looking through the game
PLACE = '10 20 0 -0 0 0 0 1 0 0 0 1 "%s" "%s" 0\n'              # a line of a room file
NEEDS = next(f.needs for f in FEATURES if f.id == "elite")
ALL = [f.id for f in FEATURES]
DEFAULTS = {f.id: f.setting.default for f in FEATURES if f.setting}

FILES = {                                         # only the lines the tool looks for
    SHADER: "float4 x;\r\n\tif(visibility_walkable_revealed > 0)\r\n\t\treturn x;\r\n".encode("ascii"),
    ATLAS: json.dumps({"version": 3, "nodes": [{"a": 1}], "links": [{"b": 2}]}).encode("utf-16"),
    ZOOM: "Positioned\r\n{\r\n\tteam = 1\r\n}\r\n\r\nclient\r\n{\r\n\tLife\r\n\t{\r\n\t\ton_death = { HideWeapons(); }\r\n\t}\r\n}".encode("utf-16"),
    MONSTER: "Stats\r\n{\r\n\titem_drop_slots = 1\r\n\tbase_maximum_mana = 200\r\n}\r\n\r\nclient\r\n{\r\n\tBuffOrbs\r\n\t{\r\n\t}\r\n}".encode("utf-16"),
    **{path: 'version 3\r\nextends "nothing"\r\n\r\nPositioned\r\n{\r\n\tteam = 1\r\n}'.encode("utf-16") for path in TRACKERS},
    **{path: b"..".join(part for f in FEATURES for part in f.needs.get(path, [])) for f in FEATURES for path in f.needs},
    **{path: 'version 3\r\nextends "nothing"\r\n\r\nMinimapIcon\r\n{\r\n\ticon = 9\r\n}\r\n\r\nclient\r\n{\r\n\tRender {}\r\n}'.encode("utf-16")
       for path in far.ARRIVING},
    **{path: ('version 3\r\nextends "nothing"\r\n\r\nclient\r\n{\r\n\tStateMachine\r\n\t{\r\n'
              '\t\ton_state_checkpoint_state_1 = { SetMinimapIcon( Checkpoint ); }\r\n\t}\r\n}').encode("utf-16")
       for path in far.CHECKPOINTS},
    **{f"{carrier}.ot".lower(): f'version 3\r\nextends "nothing"\r\n\r\nPositioned\r\n{{\r\n\t{original}\r\n}}'.encode("utf-16")
       for _, carrier, original, _ in far.KINDS.values()},
    ROOM: ('version 36\n1\n"forcedblank"\n' + PLACE % ("x/Waypoint_01.ao", "Metadata/MiscellaneousObjects/Waypoint") + "-1\n0\n").encode("utf-16"),
    **{path: f'version 3{end}{end}MinimapIcon{end}{{{end}}}{end}{end}client{end}{{{end}\tRender {{}}{end}}}'.encode("utf-16")
       for path, end in zip(CONTENT, ("\r\n", "\n") * 3, strict=True)},           # the game mixes line endings here
    FOG: 'version 3\r\nextends "Metadata/FmtParent"\r\nRenderPasses = \'x/fogAttachment_ao_pass0.mat\''.encode("utf-16"),
    ASH: 'version 3\r\nextends "Metadata/Parent"\r\nParticleEffects { "x/weather/ashes/box.pet" }'.encode("utf-16"),
    "data/untouched.txt": b"hello",
}


class PowerCut(BaseException):
    """Not an Exception, so nothing in the tool gets the chance to clean up."""


def bundles2(files):
    """{name in Bundles2: content}: two bundles and an index, in the game's own format."""
    records, names, bundles = [], ["Tiny.A", "Folders/b"], [b"", b""]
    for i, (path, data) in enumerate(files.items()):
        n = i % 2
        records.append(struct.pack("<QIII", path_hash(path), n, len(bundles[n]), len(data)))
        bundles[n] += data
    raw = struct.pack("<I", len(names))
    for name, content in zip(names, bundles):
        raw += struct.pack("<I", len(name)) + name.encode() + struct.pack("<I", len(content))
    folders, listed, texts = {}, b"", b""                 # the list of every path: one record per folder, then all the names
    for path in files:
        folders.setdefault(path.rpartition("/")[0] + "/", []).append(path)
    for folder, paths in folders.items():                 # 0, the beginning that the names share, 0, then each name's own end
        text = struct.pack("<II", 0, 1) + folder.encode() + b"\0" + struct.pack("<I", 0) + b"".join(
            struct.pack("<I", 1) + path[len(folder):].encode() + b"\0" for path in paths)
        listed += struct.pack("<QIII", path_hash(folder[:-1]), len(texts), len(text), 0)
        texts += text
    raw += struct.pack("<I", len(records)) + b"".join(records) + struct.pack("<I", len(folders)) + listed + pack(texts)
    return {"_.index.bin": pack(raw), **{f"{n}.bundle.bin": pack(b) for n, b in zip(names, bundles)}}


def ggpk(files, version=4):
    """A whole Content.ggpk: the header, a FREE record, then every file and folder, children first."""
    out, code, width = bytearray(28), "utf-32-le" if version == 4 else "utf-16-le", 4 if version == 4 else 2
    out += struct.pack("<I4sq", 40, b"FREE", 0) + bytes(24)

    def record(tag, name, digest, body, *count):
        at, text = len(out), (name + "\0").encode(code)
        fields = struct.pack(f"<I{len(count)}I", len(text) // width, *count) + digest + text
        out.extend(struct.pack("<I4s", 8 + len(fields) + len(body), tag) + fields + body)
        return at, digest

    def folder(name, content):
        entries = sorted((name_hash(n), *(folder(n, c) if isinstance(c, dict) else record(b"FILE", n, hashlib.sha256(c).digest(), c)))
                         for n, c in content.items())
        return record(b"PDIR", name, hashlib.sha256(b"".join(digest for *_, digest in entries)).digest(),
                      b"".join(struct.pack("<Iq", h, at) for h, at, _ in entries), len(entries))
    tree = {"Bundles2": {}, "Art": {"a.txt": b"art"}, "Media": {}}
    for path, data in files.items():
        *parents, name = path.split("/")
        here = tree["Bundles2"]
        for part in parents:
            here = here.setdefault(part, {})
        here[name] = data
    root, _ = folder("", tree)
    struct.pack_into("<I4sIqq", out, 0, 28, b"GGPK", version, root, 28)
    return bytes(out)


class Common:
    """The tests that both kinds of install must pass."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "game"
        self.folder.mkdir()
        for target, value in (("DATA", self.root / "data"), ("game_running", lambda: False)):
            patch = mock.patch.object(g, target, value)
            patch.start()
            self.addCleanup(patch.stop)
        for target, name, value in ((app, "SETTINGS", self.root / "settings.json"), (g, "find_games", lambda: [self.folder]),
                                    (g, "start_game", mock.Mock())):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.start, self.new_app = g.start_game, app.Api
        self.make_game(FILES)
        self.original = self.snapshot()
        self.game = g.open_game(self.folder)

    def snapshot(self):
        return {p.relative_to(self.folder).as_posix(): p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}

    def read(self, path, encoding="utf-16"):
        """A game file, the way the game would see it now."""
        return Index(unpack(self.load("_.index.bin"))).read(self.load, path).decode(encoding)

    def assertPlayable(self, on):
        """Every file can be read, and the changes are exactly those of the options that are on."""
        changed = {path for feature in FEATURES if feature.id in on for path in feature.files} | ({ROOM} if "far" in on else set())
        for path, data in FILES.items():
            now = Index(unpack(self.load("_.index.bin"))).read(self.load, path)
            (self.assertNotEqual if path in changed else self.assertEqual)(now, data, path)

    def test_all_features_on_and_off(self):
        self.assertEqual(self.game.status(), {"on": [], "values": {}, "problems": {}})
        steps = []
        self.game.apply(ALL, lambda n, total, text: steps.append((n, total)))
        self.assertEqual(steps, [(i, 5) for i in range(1, 6)])
        self.assertIn("\tres_color = max(res_color, 0.1800f);\r\n\tif(visibility_walkable_revealed", self.read(SHADER, "ascii"))
        self.assertEqual(json.loads(self.read(ATLAS)), {"version": 3, "nodes": [], "links": []})
        self.assertIn("\tteam = 1\r\n\ton_initial_position_set = { CreateCameraZoomNode(5000.0, 5000.0, 2.4); }\r\n", self.read(ZOOM))
        self.assertNotIn("RenderPasses", self.read(FOG))
        self.assertNotIn("ParticleEffects", self.read(ASH))
        self.assertIn("\titem_drop_slots = 1\r\n\tbase_maximum_life = 1\r\n\tbase_maximum_energy_shield = 1\r\n", self.read(MONSTER))
        self.assertEqual(self.read("data/untouched.txt", "ascii"), "hello")
        self.assertPlayable(ALL)
        self.assertEqual(self.game.status(), {"on": ALL, "values": DEFAULTS, "problems": {}})
        self.game.restore()
        self.assertEqual(self.snapshot(), self.original)
        self.assertFalse(self.game.backup.exists())

    def test_settings(self):
        chosen = {"map": 0.5, "zoom": 1.7, "elite": 10, "life": None}
        self.assertEqual(self.game.apply(chosen), chosen)
        self.assertIn("max(res_color, 0.5000f)", self.read(SHADER, "ascii"))
        self.assertIn("CreateCameraZoomNode(5000.0, 5000.0, 1.7)", self.read(ZOOM))
        self.assertEqual(self.read(MONSTER).count("StartStateTimer( mapreveal_follow, 0.100 )"), 2)
        self.assertNotIn("INTERVAL", self.read(MONSTER) + self.read(CHARACTER))
        self.assertEqual(self.game.status(), {"on": list(chosen), "values": {"map": 0.5, "zoom": 1.7, "elite": 10}, "problems": {}})
        for value in (1.8, 1.9, 2.0):                         # the files keep their size, so only the content tells them apart
            self.game.apply({"zoom": value})
            self.assertIn(f"5000.0, {value})", self.read(ZOOM))
            self.assertEqual(self.game.status()["values"], {"zoom": value})
        self.game.restore()
        self.assertEqual(self.snapshot(), self.original)

    def test_settings_that_make_no_sense(self):
        for value, used in ((99, 3), (-1, 1.1), (float("nan"), 2.4), (float("inf"), 3), (None, 2.4), ("9); Bad(", 2.4), (True, 2.4)):
            self.assertEqual(self.game.apply({"zoom": value}), {"zoom": used})
            self.assertIn(f"5000.0, {used:.1f})", self.read(ZOOM))

    def test_changing_a_choice_starts_from_the_original(self):
        self.game.apply(["zoom"])
        size = sum(map(len, self.snapshot().values()))
        self.game.apply(ALL)
        self.game.apply(["zoom"])
        self.assertEqual(self.read(ZOOM).count("CreateCameraZoomNode"), 1)
        self.assertPlayable(["zoom"])
        self.assertEqual(sum(map(len, self.snapshot().values())), size)       # nothing piles up
        self.game.apply([])                        # nothing chosen = everything off
        self.assertEqual(self.snapshot(), self.original)

    def test_game_update_after_applying(self):
        self.game.apply(ALL)
        newer = {**FILES, "data/new.txt": b"new in this update"}
        self.update(newer)
        self.assertEqual(self.game.status(), {"on": [], "values": {}, "problems": {}})
        before = self.snapshot()
        self.game.apply(["map"])
        self.assertEqual(self.game.status()["on"], ["map"])
        self.assertEqual(self.read("data/new.txt", "ascii"), "new in this update")
        self.game.restore()
        after = self.snapshot()
        self.assertEqual({k: after.get(k) for k in after}, {k: before.get(k) for k in after})

    def test_update_that_changes_a_file_only_stops_that_feature(self):
        self.make_game({**FILES, ZOOM: FILES[ZOOM].decode("utf-16").replace("team = 1", "team = 2").encode("utf-16")})
        self.assertEqual(self.game.status()["problems"], {"zoom": MOVED})
        before = self.snapshot()
        with self.assertRaisesRegex(Problem, "Zoom out"):
            self.game.apply(ALL)
        self.assertEqual(self.snapshot(), before)
        self.game.apply(["map"])

    def test_two_options_in_the_same_file(self):
        self.game.apply(["zoom", "elite"])
        self.assertIn("CreateCameraZoomNode", self.read(CHARACTER))
        self.assertIn("mapreveal_start", self.read(CHARACTER))
        for wanted, there, gone in ((["zoom"], "CreateCameraZoomNode", "mapreveal_start"), (["elite"], "mapreveal_start", "CreateCameraZoomNode")):
            self.game.apply(wanted)
            self.assertIn(there, self.read(CHARACTER))
            self.assertNotIn(gone, self.read(CHARACTER))

    def test_elite_scripts(self):
        self.game.apply(["elite"])
        for path in PATHS["elite"]:
            text = self.read(path)
            self.assertEqual(text.count("{"), text.count("}"), path)
            self.assertEqual(text.count("("), text.count(")"), path)
            self.assertEqual(text.count("\n"), text.count("\r\n"), path)
            self.assertEqual(len(re.findall(r"^client\r\n{", text, re.M)), 1, path)
            before, after = FILES[path].decode("utf-16"), text                   # the original text is all still there
            self.assertTrue(after.startswith(before.removesuffix("}") if "client" in before else before), path)
        self.assertIn("250, 320, 4, 1, 250", self.read(TRACKERS[0]))             # rare
        self.assertIn("250, 320, 8, 1, 250", self.read(TRACKERS[1]))             # unique

    def test_elite_needs_names_that_still_exist(self):
        for path, parts in NEEDS.items():
            for part in parts:
                self.make_game({**FILES, path: FILES[path].replace(part, b"")})
                self.assertEqual(self.game.status()["problems"], {f.id: MOVED for f in FEATURES if part in f.needs.get(path, [])})

    def test_elite_stops_when_the_client_part_changed(self):
        good = FILES[MONSTER].decode("utf-16")
        for text in (good + "\r\nserver {}", good + "\r\n\r\nclient\r\n{\r\n}", good[:-1], good + "}", good.split("\r\n\r\n")[0]):
            self.make_game({**FILES, MONSTER: text.encode("utf-16")})
            self.assertEqual(self.game.status()["problems"], {"elite": MOVED}, text)

    def test_life_bars(self):
        self.game.apply(["life"])
        text, original = self.read(MONSTER), FILES[MONSTER].decode("utf-16")
        self.assertEqual(text.replace("\tbase_maximum_life = 1\r\n\tbase_maximum_energy_shield = 1\r\n", ""), original)
        self.game.apply(["elite", "life"])                     # elite monsters change the same file
        text = self.read(MONSTER)
        self.assertEqual(text.count("base_maximum_life = 1"), 1)
        self.assertIn("mapreveal_clear", text)
        self.game.apply(["elite"])
        self.assertNotIn("base_maximum_life", self.read(MONSTER))

    def test_life_bars_after_an_update_that_moved_the_stats(self):
        moved = FILES[MONSTER].decode("utf-16").replace("item_drop_slots = 1", "item_drop_slots = 2")
        self.make_game({**FILES, MONSTER: moved.encode("utf-16")})
        self.assertEqual(self.game.status()["problems"], {"life": MOVED})
        for other in ("\tbase_maximum_life = 1\r\n", "\tbase_maximum_energy_shield = 1\r\n"):
            changed = FILES[MONSTER].decode("utf-16").replace("\tbase_maximum_mana", other + "\tbase_maximum_mana")
            self.make_game({**FILES, MONSTER: changed.encode("utf-16")})
            self.assertEqual(self.game.status()["problems"], {"life": OTHER_TOOL})

    def test_content_icons(self):
        self.game.apply(["content"])
        for path in CONTENT:
            text = self.read(path)
            self.assertRegex(text, r"client\s+{\s+Render {}\s+BaseEvents\s+{\s+on_construction_complete =\s+{\s+Delay\( 0.1, { RevealMinimapInRadius\( 20 \); } \);\s+}\s+}\s+}\s*$")
            self.assertEqual(text.count("{"), text.count("}"), path)
        own = FILES[CONTENT[0]].decode("utf-16").replace("Render {}", "BaseEvents\r\n\t{\r\n\t\ton_construction_complete = { Own(); }\r\n\t}")
        self.make_game({**FILES, CONTENT[0]: own.encode("utf-16")})          # the game's own handler stays, with ours in it
        self.game.apply(["content"])
        self.assertRegex(self.read(CONTENT[0]), r"on_construction_complete = {\s+Delay\( 0.1, { RevealMinimapInRadius\( 20 \); } \); Own\(\); }")
        self.assertEqual(self.read(CONTENT[0]).count("on_construction_complete"), 1)
        old = own.replace("on_construction_complete = { Own(); }", "/* on_construction_complete = { Own(); } */")
        self.make_game({**FILES, CONTENT[0]: old.encode("utf-16")})          # one that is commented out doesn't count
        self.game.apply(["content"])
        self.assertRegex(self.read(CONTENT[0]), r"\*/\s+}\s+BaseEvents\s+{\s+on_construction_complete =\s+{\s+Delay")
        self.make_game({**FILES, CONTENT[0]: FILES[CONTENT[0]].decode("utf-16").replace("client", "server").encode("utf-16")})
        self.assertEqual(self.game.status()["problems"], {"content": MOVED})

    def test_far_icons(self):
        self.game.apply(["far"])
        waypoint = PLACE % (far.MODEL, far.KINDS["waypoint"][1])
        self.assertEqual(self.read(ROOM), FILES[ROOM].decode("utf-16").replace('" 0\n-1\n', '" 0\n' + waypoint + "-1\n"))
        for icon, carrier, *_ in far.KINDS.values():
            self.assertIn(f"SetMinimapIcon( {icon} );", self.read(f"{carrier}.ot".lower()))
            self.assertNotIn("RevealMinimapInRadius", self.read(f"{carrier}.ot".lower()))
        for path in far.CHECKPOINTS:                          # its far icon stays until it is touched, and no ring
            self.assertIn(f"{far.TOUCHED} {far.GONE}", self.read(path))
            self.assertNotIn("RevealMinimapInRadius", self.read(path))
        self.assertNotIn(far.OBJECTS + "secretroomminimapicon.ot", next(f.files for f in FEATURES if f.id == "far"))
        for path in next(f.files for f in FEATURES if f.id == "far"):
            text = self.read(path)
            self.assertEqual(text.count("{"), text.count("}"), path)
            self.assertEqual(text.count("("), text.count(")"), path)
            self.assertEqual(len(re.findall(r"^client\s*{", text, re.M)), 1, path)
            self.assertIn("mapreveal_far", text, path)
            self.assertLessEqual(text.count("on_construction_complete"), 1, path)
        self.game.apply(["zoom", "elite", "content", "far"])            # they share the character and the supplies chest
        for words in ("CreateCameraZoomNode", "mapreveal_start", "mapreveal_far_again"):
            self.assertIn(words, self.read(CHARACTER))
        self.assertEqual(self.read(far.SUPPLIES).count("RevealMinimapInRadius"), 2)
        for path in (CHARACTER, far.SUPPLIES):                # an object runs one handler when it appears: all the code is in it
            self.assertEqual(self.read(path).count("on_construction_complete"), 1, path)
            self.assertEqual(self.read(path).count("{"), self.read(path).count("}"), path)
        self.game.apply(["map"])
        self.assertEqual(self.read(ROOM), FILES[ROOM].decode("utf-16"))
        odd = FILES[ZOOM].decode("utf-16").replace("on_death = { HideWeapons(); }", 'on_construction_complete = "HideWeapons();"')
        self.make_game({**FILES, ZOOM: odd.encode("utf-16")})          # a handler written in a way we can't add to
        self.assertEqual(self.game.status()["problems"], {"far": MOVED})

    def test_far_icons_skip_a_room_they_cant_read(self):
        for room in (FILES[ROOM].replace("version 36".encode("utf-16-le"), "version 37".encode("utf-16-le")), b"\xff\xfe\x00", b""):
            self.make_game({**FILES, ROOM: room})
            self.assertEqual(self.game.status()["problems"], {})
            g.open_game(self.folder).apply(["far"])
            self.assertEqual(self.read(ROOM, "latin-1"), room.decode("latin-1"))
            g.open_game(self.folder).restore()

    def test_missing_file(self):
        self.make_game({k: v for k, v in FILES.items() if k != ATLAS})
        self.assertIn("atlas", self.game.status()["problems"])

    def test_changes_from_another_tool(self):
        other = {}
        for feature in FEATURES:
            other.update(feature.build(lambda path: other.get(path, FILES[path])))
        self.make_game({**FILES, **other})
        self.assertEqual(self.game.status()["problems"], {f.id: OTHER_TOOL for f in FEATURES})

    def test_another_tool_changed_the_index_after_us(self):
        self.game.apply(ALL)
        self.touch_index()
        before = self.snapshot()
        for action in (self.game.status, self.game.restore, lambda: self.game.apply(["map"])):
            with self.assertRaisesRegex(Problem, "Another tool"):
                action()
        self.assertEqual(self.snapshot(), before)

    def test_missing_backup(self):
        self.game.apply(ALL)
        (self.game.backup / "state.json").unlink()
        self.assertRaisesRegex(Problem, "missing", self.game.restore)

    def test_nothing_is_read_twice_in_one_click(self):
        """The index of the real game is 180 MB, so unpacking it is what takes the time."""
        def click(action):
            game, indexes, files, real = g.open_game(self.folder), [], [], g.unpack

            def unpack(data):
                indexes.append(data)
                return real(data)

            def file(name, real=game._file):
                files.append(name)
                return real(name)
            with mock.patch.object(g, "unpack", unpack), mock.patch.object(game, "_file", file):
                action(game)
                game.status()
            return len(indexes), len(files)
        different = len({path for f in FEATURES for path in (*f.files, *f.needs)})
        self.assertEqual(click(lambda game: None), (1, different))
        for wanted in ([id for id in ALL if id != "far"], ["map"]):          # far icons go through the bundles once more
            self.assertEqual(click(lambda game: game.apply(wanted)), (3, different))          # the original, and the check of both new files
        self.assertEqual(click(lambda game: game.restore()), (1, different))

    # ---- the window's buttons, and the shortcuts --play and --restore
    def test_play(self):
        self.assertFalse(self.new_app().has_choices())
        self.assertNotIn("error", self.new_app().apply({"map": 0.4, "life": None}))
        self.assertTrue(self.new_app().has_choices())
        with mock.patch.object(g.Game, "apply") as apply:                       # nothing to do, so it only starts the game
            self.assertNotIn("error", self.new_app().play())
        apply.assert_not_called()
        self.update({**FILES, "data/new.txt": b"new in this update"})
        self.assertNotIn("error", self.new_app().play())
        self.assertEqual(g.open_game(self.folder).status()["values"], {"map": 0.4})
        self.assertPlayable(["map", "life"])
        self.assertEqual(self.start.call_count, 2)
        self.assertNotIn("error", self.new_app().restore())
        self.assertPlayable([])
        self.assertNotIn("error", self.new_app().play())                       # restoring doesn't forget the choices
        self.assertPlayable(["map", "life"])

    def test_play_after_an_update_that_broke_an_option(self):
        self.new_app().apply({"map": 0.4, "zoom": 2})
        self.update({**FILES, ZOOM: FILES[ZOOM].decode("utf-16").replace("team = 1", "team = 20").encode("utf-16")})
        self.assertRegex(self.new_app().play()["error"], "starting.*Zoom out")
        self.assertEqual(g.open_game(self.folder).status()["on"], ["map"])
        self.start.assert_called_once()
        self.assertEqual(self.new_app()._settings["choices"], ["map", "zoom"])  # it comes back once the app is fixed

    def test_play_doesnt_start_a_game_it_couldnt_change(self):
        self.new_app().apply({"map": 0.4})
        self.touch_index()
        self.assertIn("Another tool", self.new_app().play()["error"])
        self.start.assert_not_called()

    def test_apply_and_play(self):
        self.assertNotIn("error", self.new_app().apply({"zoom": 2}, True))
        self.assertEqual(g.open_game(self.folder).status()["values"], {"zoom": 2})
        self.start.assert_called_once_with(str(self.folder))

    def test_game_running(self):
        with mock.patch.object(g, "game_running", lambda: True):
            self.assertRaisesRegex(Problem, "running", self.game.apply, ALL)
            self.assertRaisesRegex(Problem, "running", self.game.restore)
        self.assertEqual(self.snapshot(), self.original)


class FolderTest(Common, unittest.TestCase):
    """Steam and Epic."""

    def make_game(self, files):
        for name, data in bundles2(files).items():
            path = self.folder / "Bundles2" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.index_file = self.folder / "Bundles2" / "_.index.bin"

    update = make_game

    def load(self, name):
        return (self.folder / "Bundles2" / name).read_bytes()

    def touch_index(self):
        self.index_file.write_bytes(self.index_file.read_bytes() + b"x")

    def test_the_games_own_bundles_are_never_edited(self):
        self.game.apply(ALL)
        now = self.snapshot()
        for path, data in self.original.items():
            if not path.endswith("_.index.bin"):
                self.assertEqual(now[path], data)
        self.assertEqual(len(list((self.folder / "Bundles2" / "POE2MapReveal").iterdir())), 1)

    def test_state_from_version_1_0(self):
        """Version 1.0 had sliders and saved a value with each option."""
        self.game.apply(["map", "zoom"])
        state = json.loads((self.game.backup / "state.json").read_text())
        state["patched"] = {key: {"map": 0.3, "zoom": 3.0} for key in state["patched"]}
        (self.game.backup / "state.json").write_text(json.dumps(state))
        self.assertEqual(self.game.status()["on"], ["map", "zoom"])
        self.assertEqual(self.game.status()["values"], {"map": 0.3, "zoom": 3.0})
        self.game.apply(ALL)
        self.game.restore()
        self.assertEqual(self.snapshot(), self.original)

    def test_state_from_version_1_4(self):
        """Up to version 1.4 the state didn't say which bundle belongs to which index."""
        self.game.apply(["map"])
        state = json.loads((self.game.backup / "state.json").read_text())
        del state["names"]
        state["patched"] = {key: list(on) for key, on in state["patched"].items()}          # and there were no values
        (self.game.backup / "state.json").write_text(json.dumps(state))
        self.assertEqual(self.game.status()["on"], ["map"])
        self.assertEqual(self.game.status()["values"], {"map": 0.18})
        self.game.apply(ALL)
        self.assertPlayable(ALL)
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
                        raise PowerCut
                    real(path, data)
                with mock.patch.object(g, "write", write):
                    try:
                        self.game.apply(ALL)
                    except PowerCut:
                        pass
                self.assertPlayable(self.game.status()["on"])
                self.game.restore()
                self.assertEqual(self.snapshot(), self.original, (first, cut))

    def test_damaged_backup(self):
        self.game.apply(ALL)
        saved = self.game.backup / "_.index.bin"
        saved.write_bytes(b"damaged")
        self.assertRaisesRegex(Problem, "damaged", self.game.restore)
        saved.unlink()
        self.assertRaisesRegex(Problem, "missing", self.game.restore)

    def test_launcher_is_updating(self):
        """Steam removes the index while it checks or updates the game."""
        self.index_file.unlink()
        self.assertRaisesRegex(Problem, "Steam is updating", g.open_game, self.folder)
        (self.folder / ".egstore").mkdir()
        self.assertRaisesRegex(Problem, "Epic is updating", g.open_game, self.folder)


class PackedTest(Common, unittest.TestCase):
    """Standalone, where everything is inside Content.ggpk."""

    version = 4

    def make_game(self, files):
        self.archive = self.folder / "Content.ggpk"
        self.archive.write_bytes(ggpk(bundles2(files), self.version))

    def put(self, files):
        """New records go to the end, and the folders above them get new positions."""
        with Ggpk(self.archive, change=True) as a:
            here, slot = a.find(a.root, "Bundles2")
            added, position = a.overlay(a.folder(here), {n: (data, hashlib.sha256(data).digest()) for n, data in files.items()})
            a.write(a.size(), added)
            a.write(slot, struct.pack("<q", position))

    def start_game(self, files):
        """What the game does at every start: it compares the digest of each file directly in Bundles2 with its server,
        looks into a folder only when the digest of that folder differs, and downloads what is different."""
        server = Path(self.root / "server.ggpk")
        server.write_bytes(ggpk(bundles2(files), self.version))
        with Ggpk(server) as s, Ggpk(self.archive) as a:
            theirs, ours = (p.folder(p.find(p.root, "Bundles2")[0]) for p in (s, a))
            self.assertEqual(ours.digest, hashlib.sha256(b"".join(
                (a._record(at, b"FILE", "<I") if a.read(at + 4, 4) == b"FILE" else a._record(at, b"PDIR", "<II"))[1]
                for _, at in ours.entries)).digest())
            self.assertEqual(len(ours.entries), len(theirs.entries))
            old = {n: s.load(theirs, n) for n in ("_.index.bin", "Tiny.A.bundle.bin") if s.digest(theirs, n) != a.digest(ours, n)}
            if s.folder(s.find(theirs, "Folders")[0]).digest != a.folder(a.find(ours, "Folders")[0]).digest:
                old["Folders/b.bundle.bin"] = s.load(theirs, "Folders/b.bundle.bin")
        if old:
            self.put(old)
        return sorted(old)

    def update(self, files):
        self.assertIn("_.index.bin", self.start_game(files))

    def load(self, name):
        with Ggpk(self.archive) as a:
            return a.load(a.folder(a.find(a.root, "Bundles2")[0]), name)

    def touch_index(self):
        self.put({"_.index.bin": self.load("_.index.bin") + b"x"})

    def test_options_stay_on_when_the_game_starts(self):
        self.assertEqual(self.start_game(FILES), [])
        self.game.apply(ALL)
        self.assertEqual(self.start_game(FILES), [])          # nothing to download
        self.assertPlayable(ALL)
        self.assertEqual(self.game.status()["on"], ALL)
        self.game.restore()
        self.assertEqual(self.snapshot(), self.original)

    def test_only_one_number_of_the_original_changes(self):
        self.game.apply(ALL)
        before, after = self.original["Content.ggpk"], self.archive.read_bytes()
        different = [i for i in range(len(before)) if before[i] != after[i]]
        self.assertTrue(different)
        self.assertLess(different[-1] - different[0], 8)
        with Ggpk(self.archive) as a:                         # what the game compares with its server stays the same
            old = a.folder(json.loads((self.game.backup / "state.json").read_text())["original"])
            new = a.folder(a.find(a.root, "Bundles2")[0])
            self.assertEqual(a.digest(new, "_.index.bin"), a.digest(old, "_.index.bin"))
            folders, before = (a.folder(a.find(f, "Folders")[0]) for f in (new, old))
        self.assertEqual((new.name, new.digest), (old.name, old.digest))
        self.assertEqual([h for h, _ in new.entries], [h for h, _ in old.entries])
        self.assertEqual((folders.name, folders.digest), (before.name, before.digest))
        self.assertEqual([h for h, _ in folders.entries],
                         sorted([h for h, _ in before.entries] + [name_hash("POE2MapReveal_0.bundle.bin")]))

    def test_power_cut_at_every_write(self):
        """Also in the middle of a write. The game must stay playable, and everything can be switched off again."""
        real_write, real_cut, cuts = Ggpk.write, Ggpk.cut, 0
        for first in ([], ["zoom"]):
            for half in (False, True):
                for stop in range(1, 9):
                    self.archive.write_bytes(self.original["Content.ggpk"])
                    g.shutil.rmtree(self.game.backup, ignore_errors=True)
                    if first:
                        self.game.apply(first)
                    count = 0

                    def due():
                        nonlocal count
                        count += 1
                        return count == stop

                    def write(archive, position, data):
                        if due():
                            if half and len(data) > 8:
                                real_write(archive, position, data[:len(data) // 2])
                            raise PowerCut
                        real_write(archive, position, data)

                    def cut(archive, size):
                        if due():
                            raise PowerCut
                        real_cut(archive, size)

                    def save(path, data, real=g.write):
                        if due():
                            raise PowerCut
                        real(path, data)
                    with mock.patch.object(Ggpk, "write", write), mock.patch.object(Ggpk, "cut", cut), mock.patch.object(g, "write", save):
                        try:
                            self.game.apply(ALL)
                        except PowerCut:
                            cuts += 1
                    self.assertPlayable(self.game.status()["on"])
                    self.game.apply(["map"])
                    self.assertPlayable(["map"])
                    self.game.restore()
                    self.assertPlayable([])
                    was, now = self.original["Content.ggpk"], self.archive.read_bytes()
                    self.assertEqual(now[:len(was)], was, (first, half, stop))
        self.assertEqual(cuts, 2 * (3 + 5))                   # new: save, add, switch. Change: switch back and cut first

    def test_full_disk(self):
        real = Ggpk.write

        def write(archive, position, data):
            real(archive, position, data[:100])
            if len(data) > 100:
                raise OSError("No space left on device")
        with mock.patch.object(Ggpk, "write", write):
            self.assertRaises(OSError, self.game.apply, ALL)
        self.assertEqual(self.snapshot(), self.original)

    def test_something_was_added_after_our_part(self):
        """Then it isn't ours to cut off. The original files are still put back."""
        self.game.apply(ALL)
        with open(self.archive, "ab") as f:
            f.write(struct.pack("<I4s", 16, b"FREE") + bytes(8))
        self.assertEqual(self.game.status()["on"], ALL)
        self.game.restore()
        self.assertPlayable([])
        self.assertEqual(self.game.status()["on"], [])

    def test_unfinished_update(self):
        files = bundles2(FILES)
        del files["_.index.bin"]
        self.archive.write_bytes(ggpk(files))
        self.assertRaisesRegex(Problem, "finish updating", self.game.status)
        self.archive.write_bytes(self.original["Content.ggpk"][:-30])
        self.assertRaisesRegex(Problem, "damaged", self.game.status)
        self.archive.write_bytes(b"something else entirely, but long enough")
        self.assertRaisesRegex(Problem, "format", self.game.status)

    def test_in_use(self):
        with mock.patch("builtins.open", side_effect=PermissionError):
            self.assertRaisesRegex(Problem, "Close the game", Ggpk, self.archive)


class OlderPackedTest(PackedTest):
    """Archives up to version 3 write names in UTF-16."""

    version = 3


class FindTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def install(self, path, packed=False):
        folder = self.root / path
        (folder if packed else folder / "Bundles2").mkdir(parents=True)
        if packed:
            (folder / "Content.ggpk").write_bytes(ggpk(bundles2(FILES)))
        return folder

    def test_every_kind_of_install(self):
        steam = self.install("library/steamapps/common/Path of Exile 2")
        custom = self.install("my games/poe2", packed=True)
        usual = self.install("programs/Grinding Gear Games/Path of Exile 2 - poe2_production", packed=True)
        epic = self.install("epic/PathOfExile2")
        (self.root / "programs/Grinding Gear Games/Path of Exile").mkdir()                 # the first game, never ours
        (self.root / "steam/steamapps").mkdir(parents=True)
        (self.root / "steam/steamapps/libraryfolders.vdf").write_text('"path"  "%s"' % str(self.root / "library").replace("\\", "\\\\"))
        manifests = self.root / "data/Epic/EpicGamesLauncher/Data/Manifests"
        manifests.mkdir(parents=True)
        for i, (name, where) in enumerate((("Path of Exile 2", epic), ("Path of Exile", steam), ("Path of Exile 2", self.root / "gone"))):
            (manifests / f"{i}.item").write_text(json.dumps({"DisplayName": name, "InstallLocation": str(where)}))
        (manifests / "broken.item").write_text("{")
        values = {"SteamPath": str(self.root / "steam"), "InstallLocation": str(custom) + "\\"}
        with mock.patch.object(g, "registry", lambda path, name: values[name]), mock.patch.object(g, "drives", lambda: []), \
                mock.patch.dict(g.os.environ, {"ProgramFiles(x86)": str(self.root / "programs"), "ProgramData": str(self.root / "data")}):
            self.assertEqual(g.find_games(), [steam, custom, usual, epic])
        self.assertIsInstance(g.open_game(custom), g.PackedGame)

    def test_moved_installs(self):
        old = self.install("e/Games/Path of Exile 2", packed=True)
        new = self.install("c/Path of Exile 2", packed=True)
        self.install("c/Games/Path of Exile", packed=True)                                 # the first game, never ours
        (self.root / "c/Clips/Path of Exile 2").mkdir(parents=True)                        # a folder that only has the name
        g.os.utime(old / "Content.ggpk", (1, 1))
        with mock.patch.object(g, "registry", lambda path, name: ""), \
                mock.patch.object(g, "drives", lambda: [self.root / "e", self.root / "c", self.root / "gone"]), \
                mock.patch.dict(g.os.environ, {"ProgramFiles(x86)": str(self.root / "no"), "ProgramData": str(self.root / "no")}):
            self.assertEqual(g.find_games(), [new, old])

    def test_starting_the_game(self):
        steam = self.install("library/steamapps/common/Path of Exile 2")
        epic = self.install("epic/PathOfExile2")
        (epic / ".egstore").mkdir()
        alone = self.install("poe2", packed=True)
        planted = self.install("c/Path of Exile 2", packed=True)                           # only looks like the game
        for folder in (alone, planted):
            (folder / "PathOfExile.exe").touch()
        manifests = self.root / "data/Epic/EpicGamesLauncher/Data/Manifests"
        manifests.mkdir(parents=True)
        (manifests / "1.item").write_text(json.dumps({"DisplayName": "Path of Exile 2", "InstallLocation": str(epic),
                                                      "CatalogNamespace": "a", "CatalogItemId": "b", "AppName": "c"}))
        with mock.patch.object(g.os, "startfile", create=True) as start, mock.patch.object(g, "game_running", lambda: False), \
                mock.patch.object(g, "registry", lambda path, name: str(alone)), \
                mock.patch.dict(g.os.environ, {"ProgramData": str(self.root / "data"), "ProgramFiles(x86)": str(self.root / "no")}):
            for folder, target in ((steam, "steam://rungameid/2694490"), (alone, str(alone / "PathOfExile.exe")),
                                   (epic, "com.epicgames.launcher://apps/a%3Ab%3Ac?action=launch&silent=true")):
                g.start_game(folder)
                start.assert_called_with(target, cwd=str(folder))
            start.reset_mock()
            (alone / "PathOfExile.exe").unlink()
            (manifests / "1.item").unlink()
            for folder in (alone, epic, planted):
                self.assertRaisesRegex(Problem, "start it the way", g.start_game, folder)
            with mock.patch.object(g, "game_running", lambda: True):
                self.assertRaisesRegex(Problem, "already running", g.start_game, steam)
            start.assert_not_called()

    def test_wrong_folder(self):
        for folder in (self.root, self.root / "nothing", ""):
            self.assertRaisesRegex(Problem, "Bundles2 or Content.ggpk", g.open_game, folder)


class FarTest(unittest.TestCase):
    """The parts of the far icons that need no game."""

    def test_which_objects_are_places(self):
        icon, own = 'MinimapIcon\r\n{\r\n\t%s\r\n}\r\n', 'client\r\n{\r\n\tStateMachine\r\n\t{\r\n\t\ton_state_x_1 = { HideMinimapIcon(); }\r\n\t}\r\n}'
        objects = {
            far.OBJECTS + "waypoint.ot": 'extends "nothing"\r\n' + icon % "icon = 9",
            "metadata/a/boat.ot": 'extends "Metadata/MiscellaneousObjects/Waypoint"\r\n',
            "metadata/a/boat2.ot": 'version 3\r\nextends "Metadata/A/Boat"\r\nextends "Metadata/Gone"\r\n',
            "metadata/a/past.ot": 'extends "Metadata/MiscellaneousObjects/Waypoint"\r\n' + icon % 'show_flag = "InThePast"',
            "metadata/a/hidden.ot": 'extends "Metadata/A/Boat"\r\n' + icon % "start_hidden = true",
            far.OBJECTS + "areatransition.ot": 'extends "nothing"\r\n' + icon % "icon = 18",
            "metadata/a/door.ot": 'extends "Metadata/MiscellaneousObjects/AreaTransition"\r\n' + own,
            far.OBJECTS + "checkpointbase.ot": 'extends "nothing"\r\n' + icon % 'icon = "CheckpointNotActive"' + own,
            far.OBJECTS + "checkpoints/checkpoint_endgame_boss.ot": 'extends "nothing"\r\n' + own,
            "metadata/a/loop.ot": 'extends "Metadata/A/Loop2"\r\n', "metadata/a/loop2.ot": 'extends "Metadata/A/Loop"\r\n',
            "metadata/a/chest.ot": 'extends "nothing"\r\n' + icon % 'icon = "Strongbox"',
        }
        self.assertEqual(far.places(objects), {
            "metadata/miscellaneousobjects/waypoint": "waypoint", "metadata/a/boat": "waypoint", "metadata/a/boat2": "waypoint",
            "metadata/miscellaneousobjects/areatransition": "exit", "metadata/miscellaneousobjects/checkpointbase": "checkpoint",
            "metadata/miscellaneousobjects/checkpoints/checkpoint_endgame_boss": "boss"})

    def test_marking_a_room(self):
        kinds = {"metadata/miscellaneousobjects/waypoint": "waypoint", "metadata/a/door": "exit"}
        def line(kind, where="10 20 0 1 ", model="a/b.ao", end="\n"):
            return f'{where}"{model}" "{kind}" 0{end}'
        def ours(kind, where="10 20 0 1 ", end="\n"):
            return line(far.KINDS[kind][1], where, far.MODEL, end)
        door, waypoint, doodad = line("Metadata/A/Door", "-3 7 1 4.5 "), line("Metadata/MiscellaneousObjects/Waypoint"), line("Metadata/Doodad")
        spot, top, bottom = line(far.SPOT, "5 6 0 "), 'version 36\n2 "next"\nk 1 1 0 0\n', '-1\n25 1 "main_chest"\n-1\n0\n'
        room = top + door + doodad + waypoint + bottom
        marked = top + door + doodad + waypoint + ours("exit", "-3 7 1 4.5 ") + ours("waypoint") + bottom
        self.assertEqual(far.mark(room, kinds), marked)
        self.assertEqual(far.mark(room.replace("\n", "\r\n"), kinds), marked.replace("\n", "\r\n"))
        self.assertEqual(far.mark(top + doodad + spot + spot + bottom, kinds, supplies=True), top + doodad + spot + spot + ours("supplies", "5 6 0 ") + bottom)
        for unknown in (marked,                                         # ours are in it already
                        top + doodad + bottom,                          # no place in it
                        top + doodad + spot + bottom,                   # a spot only means supplies in a supply room
                        room.replace("version 36", "version 35"),
                        top + waypoint + "0\n" + door + bottom,         # two lists of objects
                        top + waypoint + "0\n-1\n",                     # the list isn't closed
                        top + waypoint, "", "version 36"):
            self.assertIsNone(far.mark(unknown, kinds), unknown)

    def test_many_files_at_once(self):
        files = {f"metadata/{folder}/{n}.ot": f"{folder}{n}".encode() for folder in ("a", "a/b", "c") for n in range(40)}
        files.update({"art/x.dds": b"art", "metadata.txt": b"not in the folder"})
        game = bundles2(files)
        index = Index(unpack(game["_.index.bin"]))
        inside = {path for path in files if path.startswith("metadata/")}
        self.assertEqual(sorted(index.paths("metadata/")), sorted(inside))
        self.assertEqual(index.paths("art/"), ["art/x.dds"])
        self.assertEqual(index.paths("nothing/"), [])
        for paths in (inside, ["art/x.dds", "metadata/gone.ot"]):       # many: one pass. Few: one search each
            self.assertEqual(index.find_many(paths), {path: index.find(path) for path in paths if path in files})
            loads = []
            self.assertEqual(dict(index.read_many(lambda name: loads.append(name) or game[name], paths)), {p: files[p] for p in paths if p in files})
            self.assertEqual(len(loads), len(set(loads)))
        content, raw = index.redirect({path: b"new " + files[path] for path in inside}, "Ours/0")
        again = Index(unpack(pack(raw)))
        self.assertEqual(dict(again.read_many(lambda name: pack(content) if name == "Ours/0.bundle.bin" else game[name], files)),
                         {path: b"new " + data if path in inside else data for path, data in files.items()})


if __name__ == "__main__":
    unittest.main()
