"""Check the documentation, compiled command registry and every public route."""

import json
import subprocess

import pytest

from agent.actions import ACTIONS
from agent.catalog import ROOT, render, source_commands
from agent.schema import SCHEMAS, TOOLS


def test_catalog_matches_build():
    assert (ROOT / "agent/COMMANDS.md").read_text() == render()
    entries = source_commands()
    names = [name for name, _ in entries]
    native = json.loads(subprocess.check_output([ROOT / "build/agent/src/nethack", "--commands"]))
    assert [e["name"] for e in native] == [n for n in names if n not in ("bugreport", "saveoptions")]
    assert set(ACTIONS) - set(names) == {"move", "attack"}
    disabled = {name for name, entry in entries if any(
        flag in entry for flag in ("WIZMODECMD", "CMD_NOT_AVAILABLE", "INTERNALCMD"))}
    assert not (disabled & (ACTIONS.keys() | TOOLS.keys()))
    for validator in SCHEMAS.values():
        validator.check_schema(validator.schema)


@pytest.mark.parametrize("action", ACTIONS)
def test_action_entry(call, engine, action):
    """A native refusal (no stairs here, no special power, etc.) is valid.
    The full effect of each command is tested separately where applicable."""
    engine.fixture = "tools" if action in ("invoke", "rub", "tip") else "items"
    state = call("new_game")
    spec = ACTIONS[action]
    args = {"direction": [1, 0], "target": [36, 10], "spell_id": 1}
    # Supply useful inputs even when optional, and prepare equipment.
    if "item_id" in spec.fields:
        cls = {
            "eat": "food", "throw": "food", "quiver": "food", "quaff": "potion",
            "read": "spellbook", "apply": "tool", "zap": "wand", "dip": "food",
            "invoke": "tool", "wield": "weapon", "wear": "armor", "takeoff": "armor",
            "puton": "ring", "remove": "ring", "engrave": "weapon", "drop": "food",
            "rub": "tool", "tip": "tool", "offer": "food",
        }[action]
        match = {"invoke": "orb", "rub": "lamp", "tip": "bag"}.get(action, "")
        uid = next(i["item_id"] for i in state["inventory"]
                   if i["class"] == cls and match in i["name"])
        if action == "wear":
            call("takeoff", item_id=uid)
        elif action == "remove":
            request = call("act", action="puton", item_id=uid)["pending"]
            call("answer", request_id=request["request_id"], choice="left")
        args["item_id"] = uid
    args = {k: v for k, v in args.items() if k in spec.fields}
    result = call("act", action=action, **args)
    for _ in range(5):
        if result["status"] != "pending":
            break
        result = call("cancel", request_id=result["pending"]["request_id"])
    assert result["status"] == "ready"
