"""The five features. Each one changes the text of one or two game files.

After a game update this is the file to fix. Every edit first checks that the game file still looks the way
it expects, and raises Problem if not, so a changed file is never edited blindly.
"""
import json
from dataclasses import dataclass

from .bundles import Problem

OTHER_TOOL = "Another tool already changed this. Switch it off there first."
MOVED = "A game update changed this file, so this option needs an update."

BRIGHTNESS = 0.18     # how visible unexplored parts of the minimap are, from 0 to 1
DISTANCE = 2.4        # camera distance, where 1 is the normal game


def insert(text, anchor, line, after, ours):
    """Put a line before or after an anchor that must appear exactly once."""
    if ours in text:
        raise Problem(OTHER_TOOL)
    if text.count(anchor) != 1:
        raise Problem(MOVED)
    return text.replace(anchor, anchor + line if after else line + anchor)


def map_reveal(text):
    # The minimap shader draws unexplored floor fully transparent. Give it a minimum brightness instead.
    return insert(text, "\tif(visibility_walkable_revealed", f"\tres_color = max(res_color, {BRIGHTNESS:.4f}f);\r\n",
                  after=False, ours="\tres_color = max(res_color,")


def zoom_out(text):
    # Runs once when your character appears. The two 5000s switch the game's own distance limits out of the way.
    return insert(text, "\tteam = 1\r\n",
                  f"\ton_initial_position_set = {{ CreateCameraZoomNode(5000.0, 5000.0, {DISTANCE:.1f}); }}\r\n",
                  after=True, ours="CreateCameraZoomNode")


def life_bars(text):
    # The game shows a monster's life bar once it has lost some life. One extra point of maximum life and energy shield,
    # known only to your own game, makes every monster look hurt, so every bar stays on.
    if "base_maximum_energy_shield = 1" in text:
        raise Problem(OTHER_TOOL)
    return insert(text, "\titem_drop_slots = 1\r\n", "\tbase_maximum_life = 1\r\n\tbase_maximum_energy_shield = 1\r\n",
                  after=True, ours="base_maximum_life = 1")


def atlas_fog(text):
    # The fog over the Atlas is a shader graph. With no nodes and no links it draws nothing.
    try:
        graph = json.loads(text)
        nodes, links = graph["nodes"], graph["links"]
    except (ValueError, KeyError, TypeError):
        raise Problem(MOVED)
    if not nodes and not links:
        raise Problem(OTHER_TOOL)
    graph["nodes"], graph["links"] = [], []
    return json.dumps(graph, indent=4)


def replace_object(text, expected, new):
    """Swap a whole object file, as long as it still holds the parts we know."""
    if text.split() == new.split():
        raise Problem(OTHER_TOOL)
    if not all(part in text for part in expected):
        raise Problem(MOVED)
    return new.replace("\n", "\r\n")


def delirium_fog(text):
    # The object that covers the screen in fog and turns it grey. It stays, but draws nothing.
    return replace_object(text, ('extends "Metadata/FmtParent"', "RenderPasses", "fogAttachment_ao_pass0.mat"), """version 3
extends "Metadata/FmtParent"

client
{
	AnimatedRender
	{
		cannot_be_disabled = true
	}
}""")


def delirium_ash(text):
    # The falling ash around you. The skeleton stays for anything that attaches to it.
    return replace_object(text, ('extends "Metadata/Parent"', "ParticleEffects", "weather/ashes/box.pet"), """version 3
extends "Metadata/Parent"

BaseAnimationEvents
{
}

AnimationController
{
	metadata = "Art/Models/Effects/enviro_effects/weather_attachments/generic_rig/weather_rig.amd"
}

client
{
	ClientAnimationController
	{
		skeleton = "Art/Models/Effects/enviro_effects/weather_attachments/generic_rig/weather_rig.ast"
	}

	BoneGroups
	{
		bone_group = "box false aux_box1 aux_box2 aux_box3 "
	}
}""")


@dataclass
class Feature:
    id: str
    title: str
    description: str
    files: dict          # path -> (encoding, edit function)

    def build(self, read):
        """{path: new bytes}. `read(path)` returns the game's original bytes."""
        return {path: edit(read(path).decode(encoding)).encode(encoding)
                for path, (encoding, edit) in self.files.items()}


FEATURES = [
    Feature("map", "Map reveal", "Shows the whole zone on your minimap from the start.",
            {"shaders/minimap_visibility_pixel.hlsl": ("ascii", map_reveal)}),
    Feature("atlas", "Map device reveal", "Clears the fog over the Atlas. Places the server hasn't sent you stay empty.",
            {"metadata/materials/environment/worldmap/worldmap_fogofwar.fxgraph": ("utf-16", atlas_fog)}),
    Feature("delirium", "Delirium reveal", "Removes the grey fog and the falling ash during Delirium.",
            {"metadata/effects/environment/league_affliction/fogattachment.ao": ("utf-16", delirium_fog),
             "metadata/effects/environment/league_affliction/ashes.ao": ("utf-16", delirium_ash)}),
    Feature("zoom", "Zoom out", "Moves the camera further away from your character.",
            {"metadata/characters/character.ot": ("utf-16", zoom_out)}),
    Feature("life", "Life bars", "Keeps a life bar over every monster and minion, not just hurt ones. "
                                 "Turn life bars on in the game's options.",
            {"metadata/monsters/monster.ot": ("utf-16", life_bars)}),
]
