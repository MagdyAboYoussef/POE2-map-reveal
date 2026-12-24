"""The window. The page in ui/ shows the options, and this class does what its buttons ask for."""
import ctypes
import json
import os
import sys
import threading
from dataclasses import asdict
from pathlib import Path

import webview

from . import game
from .bundles import Problem
from .features import FEATURES

UI = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "poe2mapreveal" / "ui" / "index.html"
SETTINGS = game.DATA / "settings.json"
TITLE = "POE2 Map Reveal"


class Api:
    """Every public method can be called from the page. They all answer with plain data."""

    def __init__(self):
        self._lock, self._window, self._game = threading.Lock(), None, None
        try:
            self._settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._settings = {}
        self._folder = self._settings.get("folder") or ""
        if not self._folder or not game.is_game(self._folder):
            self._folder = str(next(iter(game.find_games()), ""))

    # ---- called from the page
    def start(self):
        saved, values = self._settings.get("choices"), self._settings.get("values", {})
        return {"folder": self._folder,
                "chosen": [f.id for f in FEATURES if saved is None or f.id in saved],
                "values": {f.id: f.fit(values.get(f.id)) for f in FEATURES if f.setting},
                "features": [{"id": f.id, "title": f.title, "description": f.description,
                              "setting": asdict(f.setting) if f.setting else None} for f in FEATURES]}

    def check(self):
        return self._run(lambda: None)

    def browse(self):
        picked = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=self._folder)
        if not picked:
            return self.check()

        def use():
            self._game = game.open_game(picked[0])          # raises Problem when it isn't the game's folder
            self._folder = str(Path(picked[0]))
            self._save(folder=self._folder)
        return self._run(use)

    def apply(self, wanted, play=False):
        def go():
            on = (self._open().ensure if play else self._open().apply)(wanted, self._step)
            values = {id: value for id, value in on.items() if value is not None}
            self._save(folder=self._folder, choices=list(on), values={**self._settings.get("values", {}), **values}, applied=bool(on))
            if play:
                game.start_game(self._folder)
        return self._run(go)

    def restore(self):
        def go():
            self._open().restore(self._step)
            self._save(applied=False)
        return self._run(go)

    # ---- called by a shortcut, without the window
    def has_choices(self):
        return bool(self._folder) and self._settings.get("choices") is not None

    def play(self):
        """Switch on what was chosen last time, if a game update switched it off, and start the game."""
        left_out = []

        def go():
            problems, values = self._open().status()["problems"], self._settings.get("values", {})
            chosen = [f for f in FEATURES if f.id in self._settings["choices"]]
            left_out.extend(f.title for f in chosen if f.id in problems)
            on = self._open().ensure({f.id: values.get(f.id) for f in chosen if f.id not in problems})
            self._save(applied=bool(on))
            game.start_game(self._folder)
        answer = self._run(go)
        if "error" not in answer and left_out:
            answer["error"] = ("The game is starting, but a game update changed it too much for: " + ", ".join(left_out) +
                               ". Everything else is on.")
        return answer

    # ---- helpers
    def _open(self):
        """The game. An action and the check after it share one, so nothing is read twice."""
        self._game = self._game or game.open_game(self._folder)
        return self._game

    def _run(self, action):
        """Do one thing at a time, then tell the page how the game looks now."""
        with self._lock:
            answer, self._game = {"folder": self._folder}, None
            try:
                action()
            except Problem as e:
                answer["error"] = str(e)
            except PermissionError:
                answer["error"] = ("Windows didn't allow changing the game folder. Close the game and its launcher, "
                                   "then try again. If that doesn't help, run this app as administrator.")
            except Exception as e:
                answer["error"] = f"Something unexpected went wrong: {e!r}"
            answer["folder"] = self._folder
            answer["status"] = self._status()
            answer["updated"] = bool(self._settings.get("applied")) and not answer["status"]["on"] and "error" not in answer["status"]
            self._game = None                                       # it holds the whole index, so let it go
            return answer

    def _status(self):
        if not self._folder:
            return {"on": [], "problems": {}}
        try:
            return self._open().status()
        except Problem as e:
            return {"on": [], "problems": {}, "error": str(e)}
        except Exception as e:
            return {"on": [], "problems": {}, "error": f"The game's files can't be read: {e!r}"}

    def _save(self, **changes):
        self._settings.update(changes)
        game.write(SETTINGS, json.dumps(self._settings).encode("utf-8"))

    def _step(self, number, total, text):
        if self._window:
            self._window.evaluate_js(f"onStep({number}, {total}, {json.dumps(text)})")


def colour_title_bar(window):
    """Give the Windows title bar the same colour as the app. Older Windows versions ignore this."""
    try:
        handle = window.native.Handle.ToInt64()
        for attribute, value in ((20, 1), (35, 0x201A0F)):          # dark mode, then the bar colour as 0xBBGGRR
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(handle), attribute,
                                                       ctypes.byref(ctypes.c_int(value)), 4)
    except Exception:
        pass


def has_webview2():
    import winreg
    key = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for root, path in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node" + "\\" + key),
                       (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + key), (winreg.HKEY_CURRENT_USER, "Software\\" + key)):
        try:
            with winreg.OpenKey(root, path) as k:
                if winreg.QueryValueEx(k, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            pass
    return False


def message(text, icon=0x30):
    ctypes.windll.user32.MessageBoxW(None, text, TITLE, icon)


def main():
    api = Api()
    if "--restore" in sys.argv:
        error = api.restore().get("error")
        return message(error) if error else message("Your game files are the originals again.", 0x40)
    if "--play" in sys.argv and api.has_choices():              # without choices, the window opens to make them
        error = api.play().get("error")
        return message(error) if error else None
    if not has_webview2():
        return message("This app needs Microsoft Edge WebView2, which is missing on this PC.\n\n"
                       "Install it from https://go.microsoft.com/fwlink/p/?LinkId=2124703 and start the app again.")
    # WebView2 contacts Microsoft when it starts. Without name lookups it stays offline, like the rest of the app.
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = '--host-resolver-rules="MAP * ~NOTFOUND"'
    window = api._window = webview.create_window(TITLE, UI.as_uri(), js_api=api, width=940, height=720, min_size=(860, 680),
                                                 background_color="#0f1a20")
    window.events.shown += lambda: colour_title_bar(window)
    window.events.closing += lambda: not api._lock.locked()         # never close in the middle of a change
    webview.start(gui="edgechromium")


if __name__ == "__main__":
    main()
