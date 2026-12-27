# POE2 Map Reveal

A free, open-source Windows app for Path of Exile 2 (PoE 2) with eight features: map reveal, map device reveal, Delirium reveal, zoom out, elite monster icons, always-on life bars, content icons and far icons. It works with the Steam, Epic and standalone versions.

**[Download the latest version](../../releases/latest).** It needs no installation and no account.

This project is shared for educational purposes. Some people already use features like these through paid subscriptions. The goal is to spread awareness, so that they are either accessible to everyone or fixed by GGG.

<img src="docs/app.png" width="520" alt="The app, with all eight features switched on">

## Features

### Map reveal

Shows the whole zone layout on your minimap from the start, often called a maphack. Unexplored parts are drawn faintly, at 18% brightness. A slider sets how bright.

<img src="docs/map-reveal.jpg" width="480" alt="A marsh in the game with the whole zone layout drawn over it">

*The outlines past the blue lines are places that haven't been explored yet.*

### Map device reveal

Clears the fog over the Atlas, the endgame map you open with the map device. Places the server hasn't sent you yet stay empty.

<img src="docs/map-device-reveal.jpg" width="480" alt="The World map with Map device reveal switched on">

### Delirium reveal

Removes the grey fog and the falling ash during Delirium.

### Zoom out

Moves the camera further away from your character, to 2.4× the normal distance, so you see more of the area around you. A slider sets the distance, from 1.1× to 3×.

### Elite monsters

Marks nearby rare monsters with a yellow triangle and unique monsters with a red one, on the minimap and the large map. It only finds monsters at about minimap range, and the marks of a few bosses can lag behind them when they move. A slider sets how often a mark follows a moving monster, from 5 to 30 times a second. It starts at 20. Lower is less work for the game.

<img src="docs/elite-monsters.jpg" width="400" alt="A ship deck with the zone layout drawn over it and a yellow triangle on a rare monster"> <img src="docs/elite-monsters-close.jpg" width="200" alt="A closer look at the yellow triangle">

### Life bars

Shows a life (health) bar over every monster and minion all the time, not just after they've been hit. Turn on the game's own life bars for enemies and allies in its options first.

<img src="docs/life-bars.jpg" width="480" alt="A red life bar over every monster in a cave">

### Content icons

Shows strongboxes, shrines, essences and supply chests on your minimap a little before you reach them. Each of them already has an icon in the game, but the game only draws it on ground you have explored. With this option, the ground around one counts as explored as soon as your game knows about it. The server only tells your game about them when you are fairly close, so they can't be shown from across the zone.

### Far icons

Marks these places on your minimap from the moment you enter a zone, before you have been near them:

| Place | Mark |
|---|---|
| Boss room | Red upside-down house, the game's own boss room icon |
| Checkpoint | Small cyan square, until you touch the checkpoint |
| Waypoint | Blue diamond |
| Exit to another area | Orange kite |
| Secret room | Purple hexagon |
| Supplies | Green star |
| Breach with a fixed place | Small red moon |

The marks are the coloured shapes that loot filters use, because the game draws no other icon for a place it hasn't sent you yet. When you get close, the mark goes and the game's own icon takes over. Only places that belong to a zone's fixed rooms can be marked. What the server places at random, like most strongboxes, shrines and essences, can't. It was tested in the campaign on the Steam version.

## The app also

- finds your Steam, Epic or standalone install by itself, and lets you choose another folder
- saves a backup before it changes anything, and checks its own work
- refuses to touch the game while it is running
- tells you when a game update has switched your options off, or when an option no longer fits the new game files

It makes no network connections, has no account or key, and collects nothing.

## Install and use

1. Download `POE2-Map-Reveal.exe` from [Releases](../../releases/latest). It needs no installation.
2. Windows may warn about an unknown app, because the file isn't signed. Choose **More info**, then **Run anyway**.
3. Close Path of Exile 2.
4. Open the app, switch on what you want, and click **Apply**.
5. Start the game.

**Apply and play** does the last two steps in one click. A standalone game that was moved to another folder has to be started by hand.

Click **Restore original** to undo everything. Do this before you use another tool that changes the game.

**After a game update** your options are usually switched off, because the update replaces the game's index. Open the app and click **Apply** again.

### Shortcuts

Make a shortcut to `POE2-Map-Reveal.exe` and add one of these at the end of its **Target**:

| Add | What the shortcut does |
|---|---|
| `--play` | Switches your last choices back on if a game update switched them off, then starts the game. No window opens |
| `--restore` | Restores the original files |

If Steam or Epic still has to install a game update, it does that after you click the shortcut, and your options are off. Close the game and click it again.

On the standalone version, click **Restore original** before you update the game if you can. Otherwise about 180 MB of unused data stays in `Content.ggpk` each time.

### What you need

- Windows 10 or 11, with Microsoft Edge WebView2. Windows 11 already has it.
- Path of Exile 2 from Steam, from the Epic Games Store, or the standalone version from the game's website.
- About 1 GB of free disk space.

On the standalone version, use 1.2.1 or newer: with 1.2.0 the game undid every change the next time it started. It was tested on a real standalone install, where the options stay on when the game starts. The Epic version was tested with the real game's files, but not yet on a real Epic install. If you use it, please [tell us how it went](../../issues).

### If something goes wrong

Let the game repair its own files:

| Version | What to do |
|---|---|
| Steam | Open **Path of Exile 2 > Properties > Installed Files > Verify integrity of game files** |
| Epic | In your Library, click the three dots next to the game, then **Manage > Verify** |
| Standalone | Run `PackCheck.exe` in the game folder, then start the game |

## How it works

Nothing touches the running game or its servers. The options change files that the game reads from disk. Seven of them change a few small files, and Far icons also adds a line to about 2,300 room files:

| Option | File | Change |
|---|---|---|
| Map reveal | `shaders/minimap_visibility_pixel.hlsl` | Gives unexplored floor a minimum brightness |
| Map device reveal | `metadata/materials/environment/worldmap/worldmap_fogofwar.fxgraph` | Empties the shader graph that draws the fog |
| Delirium reveal | `fogattachment.ao` and `ashes.ao` in `metadata/effects/environment/league_affliction` | Keeps both objects, but they draw nothing |
| Zoom out | `metadata/characters/character.ot` | Sets the camera distance when your character appears |
| Elite monsters | `metadata/characters/character.ot`, `metadata/monsters/monster.ot`, and `targetmarker2.ot` and `targetmarker3.ot` in `metadata/miscellaneousobjects` | Gives your character two invisible trackers. They find nearby rare and unique monsters and put a minimap icon on each one, which follows the monster and goes away when it dies |
| Life bars | `metadata/monsters/monster.ot` | Adds 1 to every monster's maximum life and energy shield, only in your game. The game then treats every monster as hurt and keeps its life bar on |
| Content icons | `strongbox.ot` and `gemstrongbox.ot` in `metadata/chests/strongboxes`, `metadata/chests/conquerors/supplieschestbase.ot`, `metadata/shrines/shrine.ot`, and `monolith.ot` and `monolith_landmark.ot` in `metadata/miscellaneousobjects` | Marks the ground around each one as explored when it appears, the way the game does for a checkpoint. The game then draws the object's own icon |
| Far icons | About 2,300 room files (`.arm`), `metadata/characters/character.ot`, seven unused test objects in `metadata/terrain/testareas`, and the game's waypoint, exit, checkpoint, boss room, Breach and supplies objects | Every room file that holds one of these places gets one more line: an invisible marker that only your game creates. When your character appears, each marker gets a minimap icon. The real object hides that icon when it arrives, a checkpoint when you touch it |

The game stores its files in bundles, and one index says which bundle holds each file. The app never edits the game's own bundles. It writes the changed files into one new bundle and replaces the index with a copy that points there. Restoring puts the original index back and deletes that bundle.

The standalone version keeps all of this inside one file, `Content.ggpk`. There the app adds the new bundle and index at the end of the file, and then changes a single number: the position of the `Bundles2` folder. Restoring puts that number back and cuts the added part off, so the file is exactly the original again.

The standalone game also checks its files every time it starts. It compares the checksum stored with each file against its server, and downloads the original again if they differ. So the changed index keeps the checksum of the original one, and your options stay on. A real game update has a new checksum, so it's still downloaded, and `PackCheck.exe` can still find and repair the changed index.

The backup and your settings are in `%LOCALAPPDATA%\POE2MapReveal`.

## Build it yourself

You need Python 3.12 or newer.

```bat
python -m pip install -r requirements.txt
python run.py
```

| Task | Command |
|---|---|
| Run the tests (they use a tiny made-up game) | `python -m unittest discover tests` |
| Build the `.exe` into `dist` | `build.cmd` |
| Work on the design | Open `poe2mapreveal/ui/index.html?demo` in Edge or Chrome |

| File | What it holds |
|---|---|
| `poe2mapreveal/features.py` | The options. **Fix this one when a game update breaks something** |
| `poe2mapreveal/far.py` | Far icons: finding the places in the room files and marking them |
| `poe2mapreveal/game.py` | Finding the game, applying, backup and restoring |
| `poe2mapreveal/bundles.py` | The game's bundle and index formats |
| `poe2mapreveal/ggpk.py` | The standalone version's `Content.ggpk` |
| `poe2mapreveal/app.py`, `ui/` | The window |

The range and the starting value of each slider are at the top of `features.py`. The recommended value shown under each slider is in `ui/app.js`.

Each edit checks that the game file still looks the way it expects, and stops if it doesn't. Please keep those checks strict when you change one.
