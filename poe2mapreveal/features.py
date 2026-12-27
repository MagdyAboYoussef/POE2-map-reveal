"""The eight features. Each one changes the text of a few game files. Far icons also add a line to many room files: far.py.

After a game update this is the file to fix. Every edit first checks that the game file still looks the way
it expects, and raises Problem if not, so a changed file is never edited blindly.
"""
import json
import re
from dataclasses import dataclass, field
from functools import partial
from itertools import accumulate

from . import far
from .bundles import Problem

OTHER_TOOL = "Another tool already changed this. Switch it off there first."
MOVED = "A game update changed this file, so this option needs an update."


@dataclass(frozen=True)
class Setting:
    """A slider on an option."""
    label: str
    low: float
    high: float
    step: float
    default: float

    def fit(self, value):
        """The value if it can be used, or else the nearest one. Anything that isn't a number becomes the default."""
        if type(value) not in (int, float) or value != value:
            return self.default
        return round(min(max(value, self.low), self.high), 3)


BRIGHTNESS = Setting("Brightness", 0.05, 1, 0.01, 0.18)     # how visible unexplored parts of the minimap are, from 0 to 1
DISTANCE = Setting("Distance", 1.1, 3, 0.1, 2.4)            # camera distance, where 1 is the normal game
REFRESH = Setting("Refresh rate", 5, 30, 5, 20)             # how many times a second an icon follows its moving monster


def insert(text, anchor, line, after, ours):
    """Put a line before or after an anchor that must appear exactly once."""
    if ours in text:
        raise Problem(OTHER_TOOL)
    if text.count(anchor) != 1:
        raise Problem(MOVED)
    return text.replace(anchor, anchor + line if after else line + anchor)


def map_reveal(text, brightness):
    # The minimap shader draws unexplored floor fully transparent. Give it a minimum brightness instead.
    return insert(text, "\tif(visibility_walkable_revealed", f"\tres_color = max(res_color, {brightness:.4f}f);\r\n",
                  after=False, ours="\tres_color = max(res_color,")


def zoom_out(text, distance):
    # Runs once when your character appears. The two 5000s switch the game's own distance limits out of the way.
    return insert(text, "\tteam = 1\r\n",
                  f"\ton_initial_position_set = {{ CreateCameraZoomNode(5000.0, 5000.0, {distance:.1f}); }}\r\n",
                  after=True, ours="CreateCameraZoomNode")


def life_bars(text):
    # The game shows a monster's life bar once it has lost some life. One extra point of maximum life and energy shield,
    # known only to your own game, makes every monster look hurt, so every bar stays on.
    if "base_maximum_energy_shield = 1" in text:
        raise Problem(OTHER_TOOL)
    return insert(text, "\titem_drop_slots = 1\r\n", "\tbase_maximum_life = 1\r\n\tbase_maximum_energy_shield = 1\r\n",
                  after=True, ours="base_maximum_life = 1")


# Content icons. These objects have an icon that the game only shows once you have explored their spot. This marks the
# spot as explored as soon as your game knows about the object, the way the game does it for its own checkpoints.
REVEAL = "\t\t\tDelay( 0.1, { RevealMinimapInRadius( 20 ); } );"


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


def touched(text):
    """A checkpoint's far icon goes at the moment the checkpoint gets its own icon."""
    if any(word in text for word in far.OURS):
        raise Problem(OTHER_TOOL)
    if far.TOUCHED not in text:
        raise Problem(MOVED)
    return text.replace(far.TOUCHED, f"{far.TOUCHED} {far.GONE}")


APPEARS = re.compile(r"^[ \t]*on_construction_complete\s*=\s*{", re.M)
COMMENT = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)


def client_script(text, script="", others=("MinimapIcon", "SpawnObject"), start=""):
    """Add a script at the end of an object's client part, or in a new one if it has none. `others` are words that are
    only in the file when a tool has already changed it. `start` is code for the moment the object appears. An object
    has one handler for that, so the code goes into the one that is there, or else into a new one."""
    if any(word in text for word in others):
        raise Problem(OTHER_TOOL)
    text, script, start = text.rstrip(), script.strip("\n").replace("\n", "\r\n"), start.strip("\n").replace("\n", "\r\n")
    parts = re.split(r"^(client\s*{)", text, flags=re.M)        # what comes before, the start of the client part, the part
    code = COMMENT.sub("", parts[-1])                          # the game leaves old handlers behind in comments
    if start and len(parts) == 3 and "on_construction_complete" in code:
        if not len(APPEARS.findall(parts[2])) == len(APPEARS.findall(code)) == code.count("on_construction_complete"):
            raise Problem(MOVED)
        parts[2] = APPEARS.sub(lambda handler: f"{handler[0]}\r\n{start}", parts[2])
        text = "".join(parts)
    elif start:
        script = "\r\n\r\n".join(filter(None, (
            f"\tBaseEvents\r\n\t{{\r\n\t\ton_construction_complete =\r\n\t\t{{\r\n{start}\r\n\t\t}}\r\n\t}}", script)))
    if len(parts) == 1 and 'extends "nothing"' in text:
        return f"{text}\r\n\r\nclient\r\n{{\r\n{script}\r\n}}\r\n"
    # The client part has to come last: the bracket that closes it is the last character of the file.
    depths = list(accumulate((1 if bracket == "{" else -1 for bracket in re.findall("[{}]", parts[-1])), initial=1))
    if len(parts) != 3 or not text.endswith("}") or depths[-1] != 0 or 0 in depths[:-1]:
        raise Problem(MOVED)
    return f"{text[:-1]}\r\n{script}\r\n}}\r\n" if script else f"{text}\r\n"


# Elite monsters. Your character carries two invisible trackers, one for rare and one for unique monsters. They use the
# same search as one of the game's own pets. A monster they find gets a marker, an object that is only a minimap icon.
MARKER = "Metadata/Terrain/Gallows/Leagues/Incursion/Objects/MinimapIcons/IncursionRoomMinimapIcon"
TRACKER = "Metadata/MiscellaneousObjects/TargetMarker"      # 2 and 3 are free. The game itself uses 1 and 4.
TRACKERS = {2: (4, "LootFilterLargeYellowTriangle"),        # number: (the game's code for the rarity, icon). Rare
            3: (8, "LootFilterLargeRedTriangle")}           # unique

# Finds monsters up to 250 away, forgets them at 320, skips dead ones and looks every 250 ms.
TRACKER_SCRIPT = """
	BaseEvents
	{
		on_construction_complete = { AddNamedTask( EnemiesNearbyTracker, 250, 320, %d, 1, 250 ); }
	}

	Functions
	{
		on_enemy_entered_range =
		{
			local enemy = target;
			IfExists( enemy.mapreveal_monster, ()
			{
				IfExists( enemy.mapreveal_skip, {}, ()
				{
					IfExists( enemy.mapreveal_icon, ()
					{
						enemy.mapreveal_icon.SetLocation( enemy.GetLocation(), 1 );
					}, ()
					{
						enemy.mapreveal_icon = SpawnObject( '%s' );
						enemy.mapreveal_icon.SetLocation( enemy.GetLocation(), 1 );
					} );
					enemy.mapreveal_icon.SetMinimapIcon( %s );
					enemy.mapreveal_icon.ShowMinimapIcon();
				} );
			} );
		}
		on_enemy_exited_range =
		{
			local enemy = target;
			IfExists( enemy.mapreveal_icon, ()
			{
				enemy.mapreveal_icon.HideMinimapIcon();
				enemy.mapreveal_icon.Delete();
				enemy.mapreveal_icon = null;
			} );
		}
	}
"""

# Creates the trackers and keeps them where you are.
CHARACTER_SCRIPT = """
	StateMachine
	{
		define_state = "mapreveal_follow"
		on_timer_mapreveal_follow =
		{
			IfExists( this.mapreveal_2, () { this.mapreveal_2.SetLocation( this.GetLocation(), 1 ); } );
			IfExists( this.mapreveal_3, () { this.mapreveal_3.SetLocation( this.GetLocation(), 1 ); } );
			StartStateTimer( mapreveal_follow, 0.1 );
		}
	}

	BaseEvents
	{
		on_construction_complete =
		{
			local me = this;
			Delay( 1.0, { If( IsLocalPlayer( me ), () { Call( mapreveal_start ); } ); } );
		}
	}

	Functions
	{
		mapreveal_start =
		{
			IfExists( this.mapreveal_2, {}, ()
			{
				this.mapreveal_2 = SpawnObject( '%s2' );
				this.mapreveal_2.SetLocation( this.GetLocation(), 1 );
			} );
			IfExists( this.mapreveal_3, {}, ()
			{
				this.mapreveal_3 = SpawnObject( '%s3' );
				this.mapreveal_3.SetLocation( this.GetLocation(), 1 );
			} );
			StartStateTimer( mapreveal_follow, 0.1 );
		}
	}
""" % (TRACKER, TRACKER)

# Moves the icon along with its monster and removes it when the monster dies. Skipped are minions, and monsters to which
# the game gives an icon of its own. Only what runs this script is marked, because walls that players make also count as
# enemies. INTERVAL is the time between two moves, in seconds.
MONSTER_SCRIPT = """
	BaseEvents
	{
		on_construction_complete =
		{
			this.mapreveal_monster = 1;
			IfExists( this.owner, () { this.mapreveal_skip = 1; } );
			IfStat( monster_minimap_icon, 0, {}, { this.mapreveal_skip = 1; } );
		}
		on_delete = { Call( mapreveal_clear ); }
	}

	Life
	{
		on_death = { Call( mapreveal_clear ); }
	}

	StateMachine
	{
		define_state = "mapreveal_moving"
		define_state = "mapreveal_follow"
		on_timer_mapreveal_follow =
		{
			IfState( mapreveal_moving, 1, ()
			{
				IfExists( this.mapreveal_icon, ()
				{
					this.mapreveal_icon.SetLocation( this.GetLocation(), 1 );
					StartStateTimer( mapreveal_follow, INTERVAL );
				} );
			} );
		}
	}

	Positioned
	{
		on_position_set = { Call( mapreveal_move ); }
		on_movement_started =
		{
			SetStateTo( mapreveal_moving, 1 );
			IfExists( this.mapreveal_icon, ()
			{
				this.mapreveal_icon.SetLocation( this.GetLocation(), 1 );
				StartStateTimer( mapreveal_follow, INTERVAL );
			} );
		}
		on_movement_finished =
		{
			Call( mapreveal_move );
			SetStateTo( mapreveal_moving, 0 );
		}
	}

	Functions
	{
		mapreveal_move = { IfExists( this.mapreveal_icon, () { this.mapreveal_icon.SetLocation( this.GetLocation(), 1 ); } ); }
		mapreveal_clear =
		{
			IfExists( this.mapreveal_icon, ()
			{
				this.mapreveal_icon.HideMinimapIcon();
				this.mapreveal_icon.Delete();
				this.mapreveal_icon = null;
			} );
		}
	}
"""


def elite_monsters(text, refresh, script):
    return client_script(text, script.replace("INTERVAL", f"{1 / refresh:.3f}"))


def named(*names):
    """How a name is stored in the game's tables."""
    return [f"\0{name}\0".encode("utf-16-le") for name in names]


@dataclass
class Feature:
    id: str
    title: str
    description: str
    files: dict          # path -> (encoding, edit function). With a setting, the function also gets its value.
    needs: dict = field(default_factory=dict)       # path -> what must be in that file. These files aren't changed.
    setting: Setting | None = None
    search: object = None       # (index, load) -> {path: new bytes}: files that first have to be found. Only when applying.

    def fit(self, value):
        return self.setting.fit(value) if self.setting else None

    def build(self, read, value=None):
        """{path: new bytes}. `read(path)` returns the game's original bytes."""
        for path, parts in self.needs.items():
            data = read(path)
            if not all(part in data for part in parts):
                raise Problem(MOVED)
        values = [self.fit(value)] if self.setting else []
        return {path: edit(read(path).decode(encoding), *values).encode(encoding)
                for path, (encoding, edit) in self.files.items()}


FEATURES = [
    Feature("map", "Map reveal", "Shows the whole zone on your minimap from the start.",
            {"shaders/minimap_visibility_pixel.hlsl": ("ascii", map_reveal)}, setting=BRIGHTNESS),
    Feature("atlas", "Map device reveal", "Clears the fog over the Atlas. Places the server hasn't sent you stay empty.",
            {"metadata/materials/environment/worldmap/worldmap_fogofwar.fxgraph": ("utf-16", atlas_fog)}),
    Feature("delirium", "Delirium reveal", "Removes the grey fog and the falling ash during Delirium.",
            {"metadata/effects/environment/league_affliction/fogattachment.ao": ("utf-16", delirium_fog),
             "metadata/effects/environment/league_affliction/ashes.ao": ("utf-16", delirium_ash)}),
    Feature("zoom", "Zoom out", "Moves the camera further away from your character.",
            {"metadata/characters/character.ot": ("utf-16", zoom_out)}, setting=DISTANCE),
    Feature("elite", "Elite monsters", "Shows nearby rare (yellow) and unique (red) monsters on the minimap.",
            {"metadata/characters/character.ot": ("utf-16", partial(elite_monsters, script=CHARACTER_SCRIPT)),
             "metadata/monsters/monster.ot": ("utf-16", partial(elite_monsters, script=MONSTER_SCRIPT)),
             **{f"{TRACKER}{n}.ot".lower(): ("utf-16", partial(elite_monsters, script=TRACKER_SCRIPT % (code, MARKER, icon)))
                for n, (code, icon) in TRACKERS.items()}},
            needs={f"{MARKER}.ot".lower(): ["MinimapIcon\r\n{".encode("utf-16-le")],
                   "data/balance/minimapicons.datc64": named(*(icon for _, icon in TRACKERS.values())),
                   "data/balance/stats.datc64": named("monster_minimap_icon")}, setting=REFRESH),
    Feature("life", "Life bars", "Keeps a life bar over every monster and minion, not just hurt ones. "
                                 "Turn life bars on in the game's options.",
            {"metadata/monsters/monster.ot": ("utf-16", life_bars)}),
    Feature("content", "Content icons", "Shows strongboxes, shrines, essences and supplies on the minimap before you reach them.",
            {f"metadata/{name}.ot": ("utf-16", partial(client_script, start=REVEAL, others=("RevealMinimapInRadius",))) for name in (
                "chests/strongboxes/strongbox", "chests/strongboxes/gemstrongbox", "chests/conquerors/supplieschestbase",
                "shrines/shrine", "miscellaneousobjects/monolith", "miscellaneousobjects/monolith_landmark")}),
    Feature("far", "Far icons", "Shows boss rooms, exits, waypoints, checkpoints and supplies on the minimap from the start.",
            {"metadata/characters/character.ot": ("utf-16", partial(client_script, start=far.CHARACTER, others=far.OURS)),
             **{f"{carrier}.ot".lower(): ("utf-16", partial(replace_object, expected=[original], new=far.CARRIER % icon))
                for icon, carrier, original, _ in far.KINDS.values()},
             **{path: ("utf-16", partial(client_script, start=far.ARRIVED, others=far.OURS)) for path in far.ARRIVING},
             **{path: ("utf-16", touched) for path in far.CHECKPOINTS}},
            needs={f"{far.MARKER}.ot".lower(): ["MinimapIcon\r\n{".encode("utf-16-le")], far.MODEL.lower(): []},
            search=far.rooms),
]
