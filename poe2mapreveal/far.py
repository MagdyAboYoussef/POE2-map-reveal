"""Far icons: places that show on the minimap before the server tells your game about them.

The server only sends a waypoint, an exit or a boss room once you are near it. But the room files that every zone is built
from say where they are. So each such place gets a second object in its room file, one that only your own game makes.
It carries a minimap icon. When the real object arrives, the icon goes and the game's own icon takes over.
"""
import re

ROOMS = ("metadata/terrain/maps/", "metadata/terrain/gallows/", "metadata/terrain/leagues/")
MODEL = "Metadata/Terrain/Doodads/Tools/marker1.ao"         # draws nothing. The game's own room markers use it too
MARKER = "Metadata/Terrain/Gallows/Leagues/Incursion/Objects/MinimapIcons/IncursionRoomMinimapIcon"
SPOT = "Metadata/MiscellaneousObjects/ServerDoodadNoBlocking"
SUPPLIES = "metadata/chests/conquerors/supplieschestbase.ot"
OBJECTS, TEST = "metadata/miscellaneousobjects/", "Metadata/Terrain/TestAreas/"

# kind: (icon, the object that carries it, a part of that object as the game ships it, what it marks: these objects and
# every object built on them). A carrier is an object that only the developers' own test rooms use, because the game
# can't be given new ones.
# The boss room gets the game's own icon for it. The others get loot filter shapes: a marker made by your own game
# only draws those. Marking the spot as explored, as the game does for its checkpoints, makes them go: don't.
KINDS = {
    "boss": ("LootFilterLargeRedUpsideDownHouse", TEST + "DesignerTestArea/Objects/spot1", "object_size = 3",
             (OBJECTS + "bossroomminimapicon.ot", OBJECTS + "bossroomminimapiconsecond.ot",
              OBJECTS + "checkpoints/checkpoint_endgame_boss.ot")),
    "checkpoint": ("LootFilterSmallCyanSquare", TEST + "DesignerTestArea/Objects/spot3", "object_size = 3",
                   (OBJECTS + "checkpointbase.ot", OBJECTS + "checkpoints/checkpoint_endgame.ot",
                    OBJECTS + "checkpoints/checkpoint_incursion.ot")),
    "waypoint": ("LootFilterLargeBlueDiamond", TEST + "DesignerTestArea/Objects/spot4", "object_size = 3",
                 (OBJECTS + "waypoint.ot", OBJECTS + "waypoint_longactivationradius.ot")),
    "exit": ("LootFilterLargeOrangeKite", TEST + "Programming/Objects/zoom_node", "CreateCameraZoomNode( 50, 75, 2 )",
             (OBJECTS + "areatransition.ot",)),
    "landmark": ("LootFilterLargePurpleHexagon", TEST + "DesignLite/Objects/Ruler", "MayaRuler.ao",
                 (OBJECTS + "secretroomminimapicon.ot",)),
    "breach": ("LootFilterSmallRedMoon", TEST + "DesignLite/Objects/Lever2", "InternalUseDesignMorning",
               (OBJECTS + "breach/endgamebreach.ot", OBJECTS + "brequel/brequelstabiliserfortress.ot",
                OBJECTS + "brequel/brequelstabiliser.ot", OBJECTS + "brequel/brequelinitiator.ot")),
    "supplies": ("LootFilterLargeGreenStar", TEST + "DomesFilming/Objects/CrowdChair", "Chair01.ao", ()),   # found by its room
}
# The game shows no icon of its own for a secret room, and none for a checkpoint until you touch it. So their far
# icons stay when the real object arrives: a secret room's for good, a checkpoint's until it is touched.
STAY = ("checkpoint", "landmark")
CHECKPOINTS = KINDS["checkpoint"][3]
TOUCHED = "SetMinimapIcon( Checkpoint );"          # what a checkpoint does when it is touched, or was before you came
# the real objects that take over
ARRIVING = [root for kind, (*_, roots) in KINDS.items() if kind not in STAY for root in roots] + [SUPPLIES]
OURS = ("mapreveal_far",)           # in a file, this says the far icons are in it already
STRICT = ("exit", "landmark")       # these also leave out an object that ever hides its icon itself, like a locked door

# The carrier. Its icon is a second object, made later: an icon made while the zone is still being built never shows.
CARRIER = """version 3
extends "nothing"

Positioned
{
	object_size = 0
	blocking = false
}

BaseEvents
{
	client_only = true
	no_serialise = true
}

client
{
	BaseEvents
	{
		post_generation =
		{
			this.mapreveal_far_on = 1;
			globals.mapreveal_far_any = this;
			globals.mapreveal_far += this;
		}
	}

	Functions
	{
		mapreveal_far_show =
		{
			IfExists( this.mapreveal_far_icon, {}, ()
			{
				this.mapreveal_far_icon = SpawnObject( '%s' );
				this.mapreveal_far_icon.SetLocation( this.GetLocation(), 1 );
				this.mapreveal_far_icon.SetMinimapIcon( %%s );
			} );
			If( this.mapreveal_far_on == 1, () { this.mapreveal_far_icon.ShowMinimapIcon(); } );
			If( this.mapreveal_far_on == 0, () { this.mapreveal_far_icon.HideMinimapIcon(); } );
		}

		mapreveal_far_again =
		{
			IfExists( this.mapreveal_far_icon, ()
			{
				this.mapreveal_far_icon.HideMinimapIcon();
				this.mapreveal_far_icon.Delete();
				this.mapreveal_far_icon = null;
			} );
			Call( mapreveal_far_show );
		}

		mapreveal_far_hide =
		{
			this.mapreveal_far_on = 0;
			IfExists( this.mapreveal_far_icon, () { this.mapreveal_far_icon.HideMinimapIcon(); } );
		}
	}
}""" % MARKER

# The next two are code for the moment an object appears. features.py puts it in the object's handler for that.

# Every character that appears makes the icons, so they are there the moment you arrive. Yours makes them once more a
# little later, in case the first time was too early. A timer only starts to run once you move, so it can't be the only one.
CHARACTER = """
			IfExists( globals.mapreveal_far_any, () { globals.mapreveal_far.Call( mapreveal_far_show ); } );
			local mapreveal_far_me = this;
			Delay( 4.0,
			{
				If( IsLocalPlayer( mapreveal_far_me ), ()
				{
					IfExists( globals.mapreveal_far_any, () { globals.mapreveal_far.Call( mapreveal_far_again ); } );
				} );
			} );
"""

# The far icon on this spot goes.
GONE = ("IfExists( globals.mapreveal_far_any, () { ForEachInRangeInVariableGroup( 3, globals.mapreveal_far, "
        "( mapreveal_far_mark ) { mapreveal_far_mark.Call( mapreveal_far_hide ); } ); } );")

# The real object has arrived. It hides the far icon on its spot and marks the spot as explored, the way the game does
# for a checkpoint, because the game only shows its own waypoint and exit icons on explored ground.
ARRIVED = f"""
			{GONE}
			RevealMinimapInRadius( 20 );
"""

# A line of a room file that places an object: x y ... "model" "object type" 0 ...
OBJECT = re.compile(r'(-?\d+ -?\d+ [^"\r\n]*)"[^"\r\n]*" "([^"\r\n]*)" \d+[^\r\n]*')
SETTINGS = re.compile(r"^MinimapIcon\s*{(.*?)^}", re.M | re.S)
HIDDEN = re.compile(r"start_hidden\s*=\s*true|_flag\s*=|_on_transition\s*=\s*true")


def places(objects):
    """{object type in lower case: kind}, for every object that belongs to a kind and shows its icon from the start.
    objects: {path: text} of the game's object files."""
    family = {}

    def line(path):
        """The object and everything it is built on, nearest first."""
        if path not in family:
            family[path] = [path]                           # so a loop ends
            for parent in re.findall(r'^extends "([^"]+)"', objects[path], re.M):
                parent = parent.lower() + ".ot"
                family[path] += [p for p in (line(parent) if parent in objects else []) if p not in family[path]]
        return family[path]

    found = {}
    for path in objects:
        kind = next((kind for kind, (*_, roots) in KINDS.items() if any(root in line(path) for root in roots)), None)
        texts = [objects[p] for p in line(path)]
        if kind and not any(HIDDEN.search(settings) for text in texts for settings in SETTINGS.findall(text)) and \
                not (kind in STRICT and any(re.search(r"\b(Hide|Show)MinimapIcon\b", text) for text in texts)):
            found[path.removesuffix(".ot")] = kind
    return found


def mark(text, kinds, supplies=False):
    """The room with a carrier added for each place in it, or None if it has none or isn't written the way we know.
    kinds: what `places` gives. supplies: this is a supply room, where the chest comes on the first SPOT."""
    lines = text.split("\n")
    objects = [i for i, row in enumerate(lines) if OBJECT.fullmatch(row.rstrip("\r"))]
    # One list of objects, closed by a line that says -1. The carriers go at its end: the server builds the same room
    # from the original file, and the lines after the list point at its objects by number.
    if not objects or lines[0].rstrip() != "version 36" or objects[-1] - objects[0] != len(objects) - 1 or \
            objects[-1] + 1 == len(lines) or lines[objects[-1] + 1].rstrip("\r") != "-1":
        return None
    added = []
    for i in objects:
        where, kind = OBJECT.fullmatch(lines[i].rstrip("\r")).groups()
        if kind.startswith(TEST):                           # somebody's carriers are in here already
            return None
        if supplies and kind == SPOT:
            kind, supplies = "supplies", False
        else:
            kind = kinds.get(kind.lower())
        if kind:
            added.append(f'{where}"{MODEL}" "{KINDS[kind][1]}" 0' + "\r" * lines[i].endswith("\r"))
    return "\n".join(lines[:objects[-1] + 1] + added + lines[objects[-1] + 1:]) if added else None


def rooms(index, load):
    """{path: new content} of every room file that gets a far icon. Reads every room and object file of the game."""
    paths = index.paths("metadata/")
    kinds = places({path: data.decode("utf-16", "replace")
                    for path, data in index.read_many(load, [p for p in paths if p.endswith(".ot")])})
    changed = {}
    for path, data in index.read_many(load, [p for p in paths if p.endswith(".arm") and p.startswith(ROOMS)]):
        try:
            new = mark(data.decode("utf-16"), kinds, "/conquerors/encounters/" in path and "supplies" in path.rsplit("/", 1)[-1])
        except UnicodeError:
            continue
        if new:
            changed[path] = new.encode("utf-16")
    return changed
