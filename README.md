# POE2 Map Reveal

A free Windows app with four small features for Path of Exile 2.

This project is shared for educational purposes. Some people already use features like these through paid subscriptions. The goal is to spread awareness, so that they are either accessible to everyone or fixed by GGG.

## Features

| Option | What it does |
|---|---|
| **Map reveal** | Shows the whole zone on your minimap from the start. Unexplored parts are drawn faintly, at 18% brightness. |
| **Map device reveal** | Clears the fog over the Atlas. Places the server hasn't sent you yet stay empty. |
| **Delirium reveal** | Removes the grey fog and the falling ash during Delirium. |
| **Zoom out** | Moves the camera further away from your character, to 2.4× the normal distance. |

![The app, with all four features switched on](docs/app.png)

![A marsh in the game with the whole zone layout drawn over it](docs/map-reveal.jpg)

*Map reveal in the game. The outlines past the blue lines are places that haven't been explored yet.*

### The app also

- finds your Steam install by itself, and lets you choose another folder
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

Click **Restore original** to undo everything. Do this before you use another tool that changes the game.

**After a game update** your options are usually switched off, because the update replaces the game's index. Open the app and click **Apply** again.

### What you need

- Windows 10 or 11, with Microsoft Edge WebView2. Windows 11 already has it.
- The Steam version of the game. Any install that has a `Bundles2` folder should work. The standalone version, which keeps everything in one `Content.ggpk` file, isn't supported.
- About 1 GB of free disk space.

### If something goes wrong

In Steam, open **Path of Exile 2 > Properties > Installed Files > Verify integrity of game files**. Steam then puts its own files back.

## How it works

Nothing touches the running game or its servers. The four options change five small files that the game reads from disk:

| Option | File | Change |
|---|---|---|
| Map reveal | `shaders/minimap_visibility_pixel.hlsl` | Gives unexplored floor a minimum brightness |
| Map device reveal | `metadata/materials/environment/worldmap/worldmap_fogofwar.fxgraph` | Empties the shader graph that draws the fog |
| Delirium reveal | `fogattachment.ao` and `ashes.ao` in `metadata/effects/environment/league_affliction` | Keeps both objects, but they draw nothing |
| Zoom out | `metadata/characters/character.ot` | Sets the camera distance when your character appears |

The game stores its files in bundles, and one index says which bundle holds each file. The app never edits the game's own bundles. It writes the changed files into one new bundle and replaces the index with a copy that points there. Restoring puts the original index back and deletes that bundle.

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
| `poe2mapreveal/features.py` | The four options. **Fix this one when a game update breaks something** |
| `poe2mapreveal/game.py` | Finding the game, applying, backup and restoring |
| `poe2mapreveal/bundles.py` | The game's bundle and index formats |
| `poe2mapreveal/app.py`, `ui/` | The window |

To use another brightness or camera distance, change `BRIGHTNESS` or `DISTANCE` at the top of `features.py`.

Each edit checks that the game file still looks the way it expects, and stops if it doesn't. Please keep those checks strict when you change one.
