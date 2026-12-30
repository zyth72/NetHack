"""One argument contract for the individual tools and generic act calls."""

from jsonschema import Draft202012Validator
from mcp.types import Tool

from .actions import ACTIONS, GROUPS


def obj(fields, required=()):
    return {"type": "object", "properties": fields, "required": list(required),
            "additionalProperties": False}


def integer(low, high):
    return {"type": "integer", "minimum": low, "maximum": high}


def enum(*values):
    return {"type": "string", "enum": list(values)}


def directions(planar=False):
    values = [[x, y] for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y]
    if not planar:
        values += [[0, 0], [0, 0, -1], [0, 0, 1]]
    return {"type": "array", "items": integer(-1, 1), "enum": values,
            "description": "[dx,dy], east +x, south +y." + ("" if planar else
                            " Self [0,0], up [0,0,-1], down [0,0,1].")}


COUNT = integer(1, 2147483647)
SLOT = {"type": "string", "pattern": "^[a-zA-Z0-9_-]{1,32}$(?![\\s\\S])", "default": "default"}
FIELDS = {
    "item_id": {**integer(1, 4294967295), "description": "Current inventory instance ID."},
    "spell_id": integer(1, 52),
    "direction": directions(),
    "target": {"type": "array", "prefixItems": [integer(1, 79), integer(0, 20)],
               "minItems": 2, "maxItems": 2, "description": "Absolute [x,y] on this level."},
    "cautious": {"type": "boolean"},
    "force": {"type": "boolean", "description": "Override the single-turn wait/search safety check near danger."},
    "turns": integer(1, 1000),
    "count": COUNT,
    "request_id": {"type": "string", "minLength": 1, "maxLength": 64},
    "choice": {"type": "string", "minLength": 1, "maxLength": 64},
    "selections": {"type": "array", "items": obj(
        {"option_id": COUNT, "count": COUNT}, ["option_id"])},
    "text": {"type": "string", "maxLength": 255, "pattern": "^[ -~]*$(?![\\s\\S])"},
}
ANSWERS = ["request_id", "choice", "item_id", "count", "direction", "target",
           "selections", "text"]
ROLES = ["archeologist", "barbarian", "caveman", "healer", "knight", "monk",
         "priest", "ranger", "rogue", "samurai", "tourist", "valkyrie", "wizard"]

TOOLS = {}
SCHEMAS = {}
READ_ONLY = {"list_actions", "list_saves", "observe", "inspect"}
DECISION = {"type": "string", "minLength": 1, "maxLength": 100,
            "description": "Optional short public caption for spectators. Describe your "
            "goal or next move using only information known to the player."}


def advertised_tools(live):
    """Only advertise a public caption when a spectator stream is enabled."""
    for tool in TOOLS.values():
        if live and tool.name not in READ_ONLY:
            schema = tool.inputSchema
            schema = {**schema, "properties": {**schema["properties"], "decision": DECISION}}
            yield tool.model_copy(update={"inputSchema": schema})
        else:
            yield tool


def register(name, description, schema, *, tool=True):
    SCHEMAS[name] = Draft202012Validator(schema)
    if tool:
        TOOLS[name] = Tool(name=name, description=description, inputSchema=schema)


register("list_actions", "Discover semantic actions by group, including those only available via act.",
         obj({"group": enum(*GROUPS)}))
register("new_game", "Start one game in a free slot. Defaults to a Healer. Save or quit before starting another.",
         obj({"slot": SLOT, "name": {"type": "string", "pattern": "^[a-zA-Z][a-zA-Z0-9_]{0,19}$(?![\\s\\S])",
                                     "default": "Agent"},
              "role": {**enum(*ROLES), "default": "healer"},
              "race": enum("human", "elf", "dwarf", "gnome", "orc"),
              "gender": enum("male", "female"),
              "alignment": enum("lawful", "neutral", "chaotic")}))
register("list_saves", "List available save slots and characters.", obj({}))
register("load_game", "Resume a saved game. A successful load consumes that save.",
         obj({"slot": SLOT}))
register("save_game", "Save the current game in its slot and stop the game process.", obj({}))
register("observe", "Read the known map, nearby cells, visible and sensed monsters, inventory and spells. Radius and visible_only filter map cells only. Costs no time.",
         obj({"radius": integer(0, 79), "visible_only": {"type": "boolean", "default": False}}))
register("inspect", "Inspect one known location or one inventory item. Costs no time.",
         {**obj({k: FIELDS[k] for k in ("target", "item_id")}),
          "minProperties": 1, "maxProperties": 1})
register("answer", "Use pending.request_id. For choice send choice from options and include count for amount. "
         "For item send item_id with optional count if allow_count, or choice='hands' if offered. "
         "For menu send selections=[{option_id, count?}] with count only for entries showing quantity. "
         "Use direction or target for those kinds, and text for text or wish.",
         obj({k: FIELDS[k] for k in ANSWERS}, ["request_id"]))
register("cancel", "Cancel the current request by request_id. Does not undo costs already incurred.",
         obj({"request_id": FIELDS["request_id"]}, ["request_id"]))
register("act", "Run one named action, answer or cancel. Use list_actions for the arguments of each action.",
         obj({"action": enum(*ACTIONS, "answer", "cancel"), **FIELDS}, ["action"]))

for name, action in ACTIONS.items():
    fields = {k: FIELDS[k] for k in action.fields}
    if name in ("move", "attack", "run", "rush"):
        fields["direction"] = directions(planar=True)
    schema = obj(fields, action.required)
    if "count" in fields and "item_id" not in action.required:
        schema["dependentRequired"] = {"count": ["item_id"]}
    register(name, action.description, schema, tool=action.tool)


def valid_answer(pending, fields):
    """A rejected answer must never resume the C stack."""
    kind = pending["kind"]
    if kind == "choice":
        choice = fields.get("choice")
        keys = {"choice", "count"} if choice == "amount" else {"choice"}
        return choice in pending["options"] and fields.keys() == keys
    if kind == "item":
        for option in pending["options"]:
            if fields == {"choice": "hands"} and "choice" in option:
                return True
            if "item_id" in option and fields.get("item_id") == option["item_id"]:
                if "count" in fields and not pending["allow_count"]:
                    return False
                return fields.keys() <= {"item_id", "count"} and (
                    fields.get("count", 1) <= option["quantity"])
        return False
    if kind == "menu":
        if fields.keys() != {"selections"}:
            return False
        choices = {o["option_id"]: o for o in pending["options"]}
        selections = fields["selections"]
        if not pending["multiple"] and len(selections) != 1:
            return False
        for selection in selections:
            option = choices.pop(selection["option_id"], None)
            if not option or ("count" in selection and
                              selection["count"] > option.get("quantity", 0)):
                return False
        return True
    if kind in ("text", "wish"):
        return fields.keys() == {"text"} and len(fields["text"]) <= pending["max_length"]
    return kind in ("target", "direction") and fields.keys() == {kind}
