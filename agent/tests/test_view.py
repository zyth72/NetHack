"""Verify the client's map update rules with snapshots of player knowledge."""

from agent.view import index, update


def state(turn, cells):
    return {"level": {"branch": "Test", "depth": 1}, "turn": turn,
            "player": {"position": [10, 10]}, "map": cells,
            "visible_monsters": [], "sensed_monsters": [], "inventory": [], "spells": []}


def test_replacement_and_forgetting():
    floor = {"position": [10, 10], "terrain": "floor", "visible": True}
    removed = {"position": [11, 10], "object": "food", "visible": False}
    old = state(1, [dict(floor, object="tool"), removed])
    new = state(2, [floor])
    packet = {"status": "ready", "state": new, "messages": [], "_test": {}, "extra": 1}
    result = update(packet, old)
    assert "_test" not in result and "extra" not in result
    changes = result["map_changes"]
    assert changes == {"reset": False, "cells": [floor], "forgotten": [[11, 10]]}
    memory = index(old["map"])
    for pos in changes["forgotten"]:
        del memory[tuple(pos)]
    memory.update(index(changes["cells"]))
    assert memory == index(new["map"])
