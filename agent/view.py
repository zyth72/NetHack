"""Compare only public snapshots. Never track a monster beyond observation."""


def index(rows, key="position"):
    return {tuple(r[key]) if key == "position" else r[key]: r for r in rows}


def distance(dx, dy):
    return max(abs(dx), abs(dy))


def relative(monster, origin):
    x, y = monster["position"]
    dx, dy = x - origin[0], y - origin[1]
    steps = distance(dx, dy)
    result = {**monster, "offset": [dx, dy], "distance": steps}
    if steps and (not dx or not dy or abs(dx) == abs(dy)):
        result["direction"] = [dx // steps, dy // steps]
    return result


def surroundings(state):
    """Attach perceived occupants locally, even if the terrain is unknown."""
    cells = index(state["map"])
    for group, field in (("visible_monsters", "visible_monster"),
                         ("sensed_monsters", "sensed_monster")):
        for monster in state[group]:
            pos = tuple(monster["position"])
            cells[pos] = {**cells.get(pos, {"position": list(pos)}), field: monster}
    x, y = state["player"]["position"]
    neighbors = []
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            cell = cells.get((x + dx, y + dy))
            if cell and (dx or dy):
                neighbors.append({"direction": [dx, dy], **cell})
    return {"here": cells.get((x, y), {"position": [x, y]}), "adjacent": neighbors}


def update(packet, previous):
    """Return state changes, plus a complete current list of perceived creatures."""
    result = {k: packet[k] for k in ("status", "messages", "pending", "result",
                                     "error", "detections", "finances",
                                     "monster_reports") if k in packet}
    for overlay in packet.get("detections", []):
        for key in ("visible_monsters", "sensed_monsters"):
            overlay[key] = [relative(m, overlay["origin"]) for m in overlay[key]]
    if "state" not in packet:
        turn = packet["result"]["turn"]
        return {**result, "turn": turn, "turns_elapsed": turn - previous["turn"]}
    state = packet["state"]
    origin = state["player"]["position"]
    reset = not previous or previous["level"] != state["level"]
    old_map = {} if reset else index(previous["map"])
    cells = index(state["map"])
    changes = {
        "reset": reset,
        "cells": [c for p, c in cells.items() if c != old_map.get(p)],
        "forgotten": [list(p) for p in old_map if p not in cells],
    }
    for k in ("visible_monsters", "sensed_monsters"):
        state[k] = [relative(mon, origin) for mon in state[k]]
    old_visible = {} if reset else index(previous["visible_monsters"])
    new_visible = index(state["visible_monsters"])
    lost = [dict(last_position=list(pos), name=m["name"]) for pos, m in old_visible.items()
            if new_visible.get(pos, {}).get("name") != m["name"]]
    result.update({k: state[k] for k in ("turn", "level", "player", "visible_monsters",
                                        "sensed_monsters")})
    result.update(turns_elapsed=state["turn"] - previous["turn"] if previous else 0,
                  map_changes=changes, no_longer_visible_at=lost, **surroundings(state))
    if previous:
        items = index(state["inventory"], "item_id")
        old = index(previous["inventory"], "item_id")
        result["inventory_changes"] = {
            "items": [item for i, item in items.items() if item != old.get(i)],
            "removed_ids": [i for i in old if i not in items],
        }
    else:
        result["inventory"] = state["inventory"]
    if not previous or state["spells"] != previous["spells"]:
        result["spells"] = state["spells"]
    return result


def observe(state, radius=None, visible_only=False):
    result = {**state, **surroundings(state)}
    if radius is not None or visible_only:
        x, y = state["player"]["position"]
        result["map"] = [c for c in state["map"]
                         if (not visible_only or c["visible"])
                         and (radius is None or distance(c["position"][0] - x,
                                                        c["position"][1] - y) <= radius)]
    return result


def inspect(state, item_id=None, target=None):
    if item_id is not None:
        item = index(state["inventory"], "item_id").get(item_id)
        return {"item": item} if item else {"error": "item_not_in_inventory"}
    pos = tuple(target)
    result = {}
    for field, key in (("map", "cell"), ("visible_monsters", "visible_monster"),
                       ("sensed_monsters", "sensed_monster")):
        row = index(state[field]).get(pos)
        if row:
            result[key] = row
    return result or {"error": "unknown_location"}
