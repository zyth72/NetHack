"""Exercise game rules and compare API output to private, native measurements."""

import pytest

from agent.engine import Engine, EngineError
from agent.schema import ROLES
from agent.view import index, relative


def item(state, cls):
    return next(i for i in state["inventory"] if i["class"] == cls)


def charges(engine):
    return {w["item_id"]: w["charges"] for w in engine.wands}


def test_exact_wand_and_lazy_direction(call, engine):
    engine.fixture = "items"
    game = call("new_game", role="healer")
    first, light, wishing, second = [w["item_id"] for w in engine.wands]
    inventory = index(game["inventory"], "item_id")
    assert inventory[first]["type"] == inventory[second]["type"] == "sleep"
    assert "charges" not in inventory[second]
    for uid in (light, wishing):
        assert not {"charges", "type", "beatitude"} & inventory[uid].keys()
        assert "wishing" not in inventory[uid]["name"]
        assert call("inspect", item_id=uid)["item"] == inventory[uid]
    initial = charges(engine)
    for uid, code in ((4294967295, "item_not_in_inventory"),
                      (item(game, "food")["item_id"], "wrong_item_type")):
        rejected = call("zap", item_id=uid, direction=[1, 0], error=code)
        assert rejected["turns_elapsed"] == 0
        assert charges(engine) == initial
    response = call("act", action="zap", item_id=first, direction=[1, 0])
    assert response["status"] == "ready" and response["turns_elapsed"] == 1
    initial[first] -= 1
    assert charges(engine) == initial
    assert response["inventory_changes"]["items"][0]["charges"] == initial[first]
    call("drop", item_id=first)
    del initial[first]
    call("zap", item_id=first, direction=[1, 0], error="item_not_in_inventory")
    assert charges(engine) == initial
    # Light doesn't read a direction. The next command must still ask.
    assert call("zap", item_id=light, direction=[1, 0])["status"] == "ready"
    initial[light] -= 1
    assert charges(engine) == initial
    prompt = call("zap", item_id=second)["pending"]
    assert prompt["kind"] == "direction"
    initial[second] -= 1
    assert charges(engine) == initial  # original dozap debits before getdir
    call("cancel", request_id=prompt["request_id"])
    assert charges(engine) == initial
    later = call("zap", item_id=second)["pending"]
    call("answer", request_id=prompt["request_id"], direction=[1, 0], error="stale_request")
    call("answer", request_id=later["request_id"], direction=[1, 0])
    initial[second] -= 1
    assert charges(engine) == initial


def test_overloaded_wand_does_not_fire(call, engine):
    engine.fixture = "burden"
    first = call("new_game")
    uid = item(first, "wand")["item_id"]
    before = charges(engine)
    refused = call("zap", item_id=uid, direction=[1, 0])
    assert refused["turns_elapsed"] == 0 and charges(engine) == before
    assert any("carrying so much" in msg for msg in refused["messages"])
    call("drop", item_id=item(first, "boulder_or_statue")["item_id"])
    request = call("zap", item_id=uid)["pending"]
    assert request["kind"] == "direction"
    call("answer", request_id=request["request_id"], direction=[1, 0])
    assert charges(engine)[uid] == before[uid] - 1


@pytest.mark.parametrize("fixture", ["backfire", "empty_wand"])
def test_wand_failure_consumes_turn_but_not_direction(call, engine, fixture):
    engine.fixture = fixture
    first = call("new_game")
    own, other = [i for i in first["inventory"] if i["class"] == "wand"]
    uid = other["item_id"]
    assert other["type"] == own["type"] == "sleep"
    assert not {"charges", "beatitude"}.intersection(other)
    before = charges(engine)
    result = call("zap", item_id=uid, direction=[1, 0])
    assert result["status"] == "ready" and result["turns_elapsed"] == 1
    if fixture == "backfire":
        assert result["player"]["hp"] < first["player"]["hp"]
        assert result["inventory_changes"]["removed_ids"] == [uid]
        assert any("suddenly explodes" in line for line in result["messages"])
        del before[uid]
        call("zap", item_id=uid, error="item_not_in_inventory")
    else:
        assert before[uid] == 0
        assert result["player"]["hp"] == first["player"]["hp"]
        assert "Nothing happens." in result["messages"]
    assert charges(engine) == before
    pending = call("zap", item_id=own["item_id"])["pending"]
    assert pending["kind"] == "direction"
    call("cancel", request_id=pending["request_id"])


def test_unpaid_wand_usage_and_payment(call, engine):
    engine.fixture = "shop"
    first = call("new_game")
    owned = item(first, "wand")
    wallet = item(first, "coin")["quantity"]
    pickup = call("pickup")
    wand = next(i for i in pickup["inventory_changes"]["items"] if i.get("unpaid"))
    uid, price = wand["item_id"], wand["unpaid_price"]
    assert wand["type"] == owned["type"] == "sleep"
    assert uid != owned["item_id"] and "charges" not in wand
    initial = charges(engine)
    assert engine.usage_debt == 0
    call("zap", item_id=item(first, "food")["item_id"], error="wrong_item_type")
    assert charges(engine) == initial and engine.usage_debt == 0
    fired = call("zap", item_id=uid, direction=[1, 0])
    assert fired["turns_elapsed"] == 1 and "finances" not in fired
    initial[uid] -= 1
    assert charges(engine) == initial
    fee = engine.usage_debt
    assert fee == price // 4 > 0
    assert "charges" not in call("inspect", item_id=uid)["item"]
    report = call("act", action="showgold")
    assert report["turns_elapsed"] == 0
    assert report["finances"] == {
        "wallet": wallet, "known_stashed": 0,
        "accounts": [{"shopkeeper": "Ilya", "current": True, "debt": price + fee, "credit": 0}],
    }
    assert "finances" not in call("observe")
    # The shopkeeper collects usage fees before asking which goods to buy.
    pending = call("act", action="pay")["pending"]
    assert engine.usage_debt == 0
    call("cancel", request_id=pending["request_id"])
    after_cancel = call("act", action="showgold")["finances"]
    assert after_cancel["wallet"] == wallet - fee
    assert after_cancel["accounts"][0]["debt"] == price
    pending = call("act", action="pay")["pending"]
    option, = pending["options"]
    assert option["item_id"] == uid and option["price"] == price and not option["used_up"]
    call("answer", request_id=pending["request_id"],
         selections=[{"option_id": option["option_id"]}])
    paid = call("inspect", item_id=uid)["item"]
    assert not {"unpaid", "unpaid_price", "charges"}.intersection(paid)
    final = call("act", action="showgold")["finances"]
    assert final["wallet"] == wallet - fee - price and not final["accounts"]
    assert charges(engine) == initial


def test_wish_and_request_lifetime(call, engine):
    engine.fixture = "items"
    start = call("new_game")
    ask = call("pray")["pending"]
    assert ask["kind"] == "choice" and ask["options"] == ["yes", "no"]
    for tool in ("wait", "save_game"):
        assert call(tool, error="answer_required")["pending"] == ask
    call("answer", request_id=ask["request_id"], choice="other", error="invalid_answer")
    assert call("observe")["pending"] == ask
    assert call("act", action="cancel", request_id=ask["request_id"])["turn"] == start["turn"]
    uid = next(w["item_id"] for w in engine.wands if w["type"] == "wishing")
    wish = call("zap", item_id=uid)["pending"]
    assert wish["kind"] == "wish"
    assert call("cancel", request_id=ask["request_id"], error="stale_request")["pending"] == wish
    call("answer", request_id=wish["request_id"], text="\033", error="invalid_arguments")
    result = call("act", action="answer", request_id=wish["request_id"], text="food ration")
    assert result["status"] == "ready"
    assert any("food ration" in x["name"] for x in result["inventory_changes"]["items"])
    call("answer", request_id=wish["request_id"], text="food ration", error="stale_request")


def test_partial_stack_and_pickup_menu(call, engine):
    engine.fixture = "room"
    start = call("new_game")
    food = item(start, "food")
    uid = food["item_id"]
    call("drop", item_id=uid, count=food["quantity"] + 1, error="invalid_count")
    drop = call("drop", item_id=uid, count=2)
    assert drop["inventory_changes"]["items"][0]["quantity"] == food["quantity"] - 2
    assert index(drop["map_changes"]["cells"])[(35, 10)]["object"] == "food"
    call("drop", item_id=item(start, "tool")["item_id"])
    pending = call("pickup")["pending"]
    assert pending["kind"] == "menu" and pending["multiple"]
    options = {o["class"]: o for o in pending["options"]}
    assert options["food"]["quantity"] == 2
    take_one = {"option_id": options["food"]["option_id"], "count": 1}
    for bad in ([take_one, take_one], [{"option_id": 999}], [{**take_one, "count": 3}]):
        call("answer", request_id=pending["request_id"], selections=bad, error="invalid_answer")
    call("answer", request_id=pending["request_id"],
         selections=[take_one, {"option_id": options["tool"]["option_id"]}])
    assert call("inspect", item_id=uid)["item"]["quantity"] == food["quantity"] - 1
    call("pickup")
    assert call("inspect", item_id=uid)["item"] == food
    call("eat", item_id=uid)
    assert call("inspect", item_id=uid)["item"]["quantity"] == food["quantity"] - 1


def test_equipment_magic_and_movement(call, engine):
    engine.fixture = "room"
    game = call("new_game")
    assert len(game["player"]["attributes"]) == 6
    assert game["spells"][0]["category"] == "healing"
    assert game["spells"][0]["retention"] == "100%"
    assert all(0 <= s["failure_percent"] <= 100 for s in game["spells"])
    gloves = item(game, "armor")["item_id"]
    call("takeoff", item_id=gloves)
    assert "equipped" not in call("inspect", item_id=gloves)["item"]
    call("wear", item_id=gloves)
    assert call("inspect", item_id=gloves)["item"]["equipped"] == "worn"
    call("cast", spell_id=52, direction=[0, 0], error="invalid_spell_id")
    healed = call("cast", spell_id=1, direction=[0, 0])
    assert healed["turns_elapsed"] >= 1
    assert call("search", turns=3)["turns_elapsed"] == 3
    assert call("wait", turns=2)["turns_elapsed"] == 2
    assert call("move", direction=[1, 0], cautious=True)["player"]["position"] == [36, 10]
    route = call("travel", target=[34, 10])
    assert route["player"]["position"] == [34, 10] and route["turns_elapsed"] == 2
    assert call("attack", direction=[0, 1])["turns_elapsed"] == 1
    assert call("observe", radius=1)["turn"] == route["turn"] + 1
    assert len(call("observe", radius=1)["map"]) == 9


def operate_door(call, action, memory=None):
    for _ in range(50):  # a normal door can resist multiple times
        response = call(action, direction=[1, 0])
        changes = response["map_changes"]
        cells = index(changes["cells"])
        if memory is not None:
            assert not changes["reset"]
            for pos in changes["forgotten"]:
                del memory[tuple(pos)]
            memory.update(cells)
            assert memory == index(call("observe")["map"])
        if (36, 10) in cells:
            return response
    pytest.fail("door never changed")


def test_map_and_monster_deltas(call, engine):
    engine.fixture = "door"
    first = call("new_game")
    known = index(first["map_changes"]["cells"])
    assert first["map_changes"]["reset"]
    assert known[(36, 10)]["terrain"] == "closed door"
    assert known[(29, 10)]["terrain"] == "wall"  # secret door
    assert "trap" not in known[(35, 9)]  # hidden pit
    assert not first["visible_monsters"] and not first["sensed_monsters"]
    call("inspect", target=[37, 10], error="unknown_location")
    call("travel", target=[37, 10], error="unknown_location")
    opened = operate_door(call, "open", known)
    assert known[(36, 10)]["terrain"] == "open door"
    assert known[(37, 10)]["visible"]
    monster = call("inspect", target=[37, 10])["visible_monster"]
    assert monster in opened["visible_monsters"]
    assert monster == {"name": "jackal", "attitude": "hostile", "activity": "immobile",
                       "position": [37, 10], "distance": 2, "offset": [2, 0], "direction": [1, 0]}
    closed = operate_door(call, "close", known)
    assert not closed["visible_monsters"]
    assert closed["no_longer_visible_at"] == [{"last_position": [37, 10], "name": "jackal"}]
    assert "visible_monster" not in call("inspect", target=[37, 10])
    assert not known[(37, 10)]["visible"]
    seen = call("observe", visible_only=True)
    assert index(seen["map"]) == {p: c for p, c in known.items() if c["visible"]}
    assert (37, 10) not in index(seen["map"])
    assert "direction" not in relative({"position": [3, 2]}, [1, 1])
    # A real combat decision against a visible occupant.
    operate_door(call, "open")
    stepped = call("move", direction=[1, 0])
    assert stepped["here"]["terrain"] == "open door"
    assert index(stepped["adjacent"])[(37, 10)]["visible_monster"]["distance"] == 1
    attack = call("attack", direction=[1, 0])
    assert attack["turns_elapsed"] == 1 and attack["player"]["position"] == [36, 10]


def test_discover_secret_door_and_pit(call, engine):
    engine.fixture = "discovery"
    first = call("new_game")
    before = index(first["map_changes"]["cells"])
    assert before[29, 10]["terrain"] == "wall" and "trap" not in before[35, 9]
    uid = next(w["item_id"] for w in engine.wands if w["type"] == "secret door detection")
    found = call("zap", item_id=uid)
    revealed = index(found["map_changes"]["cells"])
    assert revealed[29, 10]["terrain"] == "closed door"
    assert revealed[35, 9]["trap"] == "pit"
    assert call("inspect", target=[35, 9])["cell"] == revealed[35, 9]
    assert not found["visible_monsters"] and not found["sensed_monsters"]


def test_discover_trap_under_loot(call, engine):
    engine.fixture = "covered"
    first = call("new_game")
    before = index(first["adjacent"])[35, 9]
    assert before["object"] == "coin" and "trap" not in before
    uid = next(w["item_id"] for w in engine.wands if w["type"] == "secret door detection")
    found = call("zap", item_id=uid)
    cell = index(found["map_changes"]["cells"])[35, 9]
    assert cell == {"position": [35, 9], "visible": True, "terrain": "floor",
                    "object": "coin", "trap": "pit"}
    assert cell == call("inspect", target=[35, 9])["cell"]
    assert index(found["adjacent"])[35, 9] == dict(cell, direction=[0, -1])


def test_drop_preserves_stair_direction(call):
    # Use the starting stairs. Items dropped on downward stairs can fall.
    first = call("new_game")
    stairs = first["here"]["terrain"]
    assert "up" in stairs
    drop = call("drop", item_id=item(first, "food")["item_id"])
    assert drop["here"]["object"] == "food"
    assert drop["here"]["terrain"] == stairs


def test_disguise_only_revealed_on_contact(call, engine):
    engine.fixture = "mimic"
    first = call("new_game")
    disguise = index(first["adjacent"])[36, 10]
    assert disguise["object"] == "tool" and "visible_monster" not in disguise
    assert not first["visible_monsters"] and not first["sensed_monsters"]
    assert "mimic" not in str(call("inspect", target=disguise["position"]))
    bumped = call("move", direction=disguise["direction"])
    assert bumped["player"]["position"] == first["player"]["position"]
    assert index(bumped["visible_monsters"])[36, 10]["name"] == "small mimic"
    assert "object" not in index(bumped["map_changes"]["cells"])[36, 10]


def test_invisible_occupant(call, engine):
    engine.fixture = "invisible"
    call("new_game")
    opened = operate_door(call, "open")
    assert not opened["visible_monsters"] and not opened["sensed_monsters"]
    cell = call("inspect", target=[37, 10])["cell"]
    assert cell["visible"] and "marker" not in cell
    uid = next(w["item_id"] for w in engine.wands if w["type"] == "secret door detection")
    found = call("zap", item_id=uid)
    assert not found["visible_monsters"] and not found["sensed_monsters"]
    assert index(found["map_changes"]["cells"])[37, 10]["marker"] == "unseen_creature"
    assert "jackal" not in str(found)


def test_sensing(call, engine):
    engine.fixture = "sense"
    state = call("new_game")
    assert "blind" in state["player"]["conditions"]
    assert not state["visible_monsters"]
    assert index(state["sensed_monsters"])[(37, 10)]["perceived_by"] == ["telepathy"]


def test_level_reset(call, engine):
    engine.fixture = "stairs"
    first = call("new_game")
    below = call("down")
    assert below["level"]["depth"] == 2
    assert below["map_changes"]["reset"]
    assert below["map_changes"]["cells"] == call("observe")["map"]
    above = call("up")
    assert above["level"] == first["level"]
    assert above["map_changes"]["reset"]
    assert above["player"]["position"] == first["player"]["position"]


def test_ascension(call, engine):
    engine.fixture = "ascension"
    first = call("new_game")
    assert first["level"]["depth"] == -5
    ended = call("offer", item_id=item(first, "amulet")["item_id"])
    assert ended["status"] == "ended" and ended["result"]["outcome"] == "ascended"
    assert call("observe")["result"] == ended["result"]
    print("Astral Plane:", ended["result"])


def test_validation_and_isolation(call, engine, tmp_path):
    call("new_game", race="elf", role="healer", error="invalid_character_combination")
    call("new_game", slot="../elsewhere", error="invalid_arguments")
    call("new_game", fixture="ascension", error="invalid_arguments")
    call("load_game", error="save_not_found")
    started = call("new_game")
    with pytest.raises(EngineError, match="slot_busy"):
        Engine(home=tmp_path).start("default", "B", {"role": "healer"})
    call("new_game", error="game_already_active")
    for args in ({"action": "move", "direction": [0, 0]},
                 {"action": "move", "direction": [1, 4]},
                 {"action": "move", "direction": [0, 0, 1]},
                 {"action": "zap", "item_id": 0}, {"action": "search", "turns": 0},
                 {"action": "pray", "item_id": 2}, {"action": "travel", "target": [80, 3]}):
        call("act", **args, error="invalid_arguments")
    for action in ("shell", "wizwish", "save", "bugreport", "exploremode", "answer_all"):
        call("act", action=action, error="unsupported_action")
    assert call("observe")["turn"] == started["turn"]
    call("save_game")
    call("new_game", error="slot_has_save")
    assert call("list_saves")["saves"] == [{"slot": "default", "name": "Agent"}]


@pytest.mark.parametrize("role", ROLES)
def test_roles(call, role):
    assert call("new_game", role=role)["player"]["role"].lower() == role


def test_temporary_detection(call, engine):
    engine.fixture = "detect"
    first = call("new_game")
    ball = next(i for i in first["inventory"] if i["class"] == "tool" and "type" not in i)
    call("inspect", target=[37, 10], error="unknown_location")
    pending = call("apply", item_id=ball["item_id"])["pending"]
    assert pending["kind"] == "choice"
    assert "dog or other canine" in pending["options"]
    found = call("answer", request_id=pending["request_id"], choice="dog or other canine")
    overlay, = found["detections"]
    assert overlay["origin"] == [35, 10] and overlay["turn"] == first["turn"]
    jackal = next(m for m in overlay["sensed_monsters"] if m["position"] == [37, 10])
    assert jackal["name"] == "jackal" and jackal["distance"] == 2
    assert not found["visible_monsters"] and not found["sensed_monsters"]
    assert "detections" not in call("observe")
    assert "detections" not in call("wait")


def test_hallucinating(call, engine):
    engine.fixture = "hallucination"
    assert "hallucinating" in call("new_game")["player"]["conditions"]
    opened = operate_door(call, "open")
    displayed = index(opened["visible_monsters"])[(37, 10)]
    # A random glyph may even be the true species by chance. Never
    # supplement it with facts obtained from the underlying monster.
    assert displayed["attitude"] == "unknown"
    assert not displayed.keys() & {"activity", "perceived_by", "monster_id"}


def test_stethoscope_uses_displayed_name(call, engine):
    engine.fixture = "hallucination"
    scope = item(call("new_game"), "tool")
    operate_door(call, "open")
    call("move", direction=[1, 0])
    heard = call("apply", item_id=scope["item_id"], direction=[1, 0])
    reading, = heard["monster_reports"]
    assert reading["attitude"] == "unknown"
    assert "type" not in reading and "position" not in reading
    assert any(m.startswith("Status of " + reading["display_name"] + " (")
               for m in heard["messages"])
    assert "monster_reports" not in call("observe")


def test_warning_without_identification(call, engine):
    engine.fixture = "warning"
    first = call("new_game")
    assert not first["visible_monsters"] and not first["sensed_monsters"]
    assert not any("jackal" in message for message in first["messages"])
    cell = call("inspect", target=[37, 10])["cell"]
    assert cell == {"position": [37, 10], "visible": False,
                    "marker": "warning", "warning_level": 4}


@pytest.mark.parametrize("action", ["search", "wait"])
def test_safety_override(call, engine, action):
    engine.fixture = "danger"
    call("new_game")
    assert call(action)["turns_elapsed"] == 0
    assert call(action, force=True)["turns_elapsed"] == 1


def test_accessory_choice(call, engine):
    engine.fixture = "items"
    uid = item(call("new_game"), "ring")["item_id"]
    prompt = call("act", action="puton", item_id=uid)["pending"]
    assert set(prompt["options"]) == {"right", "left"}
    assert call("cancel", request_id=prompt["request_id"])["turns_elapsed"] == 0
    assert "equipped" not in call("inspect", item_id=uid)["item"]
    prompt = call("act", action="puton", item_id=uid)["pending"]
    call("answer", request_id=prompt["request_id"], choice="right")
    assert call("inspect", item_id=uid)["item"]["equipped"] == "right_ring"
    call("act", action="remove", item_id=uid)
    assert "equipped" not in call("inspect", item_id=uid)["item"]


def test_item_then_text(call, engine):
    engine.fixture = "room"
    first = call("new_game")
    tool = call("act", action="engrave")["pending"]
    assert tool["kind"] == "item" and {"choice": "hands"} in tool["options"]
    call("answer", request_id=tool["request_id"], item_id=4294967295, error="invalid_answer")
    request = call("answer", request_id=tool["request_id"], choice="hands")["pending"]
    assert request["kind"] == "text" and request["request_id"] != tool["request_id"]
    call("cancel", request_id=tool["request_id"], error="stale_request")
    call("answer", request_id=request["request_id"], text="bad\n", error="invalid_arguments")
    result = call("answer", request_id=request["request_id"], text="Elbereth")
    assert result["turn"] > first["turn"]
    # NetHack can smudge individual letters written in the dust.
    assert index(result["map_changes"]["cells"])[(35, 10)]["terrain"] == "engraving"
    assert any(line.startswith("You read") for line in call("look")["messages"])


def test_fire_uses_requested_stack(call, engine):
    engine.fixture = "room"
    food = item(call("new_game"), "food")
    ammo = call("fire", direction=[1, 0])["pending"]
    assert ammo["kind"] == "item" and ammo["allow_count"]
    call("answer", request_id=ammo["request_id"], item_id=food["item_id"],
         count=food["quantity"] + 1, error="invalid_answer")
    fired = call("answer", request_id=ammo["request_id"], item_id=food["item_id"], count=2)
    assert fired["status"] == "ready" and fired["turns_elapsed"] == 1
    quiver = next(i for i in fired["inventory_changes"]["items"] if i.get("equipped") == "quiver")
    assert quiver["item_id"] != food["item_id"] and quiver["quantity"] == 1
    assert call("inspect", item_id=food["item_id"])["item"]["quantity"] == food["quantity"] - 2


def test_native_command_boundary(engine):
    engine.fixture = "room"
    first = engine.start("test", "Agent", {"role": "healer"})
    uid = engine.wands[0]["item_id"]
    for command, error in [
        ({"action": "options"}, "unsupported_action"),
        ({"action": "wizwish"}, "unsupported_action"),
        ({"action": "zap", "item_id": uid, "direction": [1.0, 0]}, "invalid_direction"),
        ({"action": "zap", "item_id": uid, "direction": [0, 0, 0]}, "invalid_direction"),
    ]:
        rejected = engine.send(command)
        assert rejected["error"] == error and rejected["state"] == first["state"]
        assert rejected["_test"] == first["_test"]


def test_numeric_inputs(call, engine):
    engine.fixture = "room"
    first = call("new_game")
    call("wield", count=1, error="invalid_arguments")
    call("act", action="quiver", count=1, error="invalid_arguments")
    call("move", direction=[True, 0], error="invalid_arguments")
    call("move", direction=[0.5, 0], error="invalid_arguments")
    assert call("observe")["turn"] == first["turn"]
    assert call("move", direction=[1.0, 0.0])["player"]["position"] == [36, 10]


def test_stash_then_retrieve_wand(call, engine):
    engine.fixture = "tools"
    start = call("new_game")
    wand = item(start, "wand")
    uid = wand["item_id"]
    bag = next(i["item_id"] for i in start["inventory"] if "bag" in i["name"])

    def choose(menu, label):
        option = next(o for o in menu["options"] if label in o["label"])
        return call("answer", request_id=menu["request_id"],
                    selections=[{"option_id": option["option_id"]}])

    stash = choose(call("apply", item_id=bag)["pending"], "stash one")["pending"]
    assert stash["kind"] == "item" and stash["allow_count"]
    stored = call("answer", request_id=stash["request_id"], item_id=uid)
    assert uid in stored["inventory_changes"]["removed_ids"]
    call("zap", item_id=uid, direction=[1, 0], error="item_not_in_inventory")
    take = choose(call("apply", item_id=bag)["pending"], "take something out")["pending"]
    assert take["kind"] == "menu" and take["options"][0]["class"] == "wand"
    assert "item_id" not in take["options"][0]
    choose(take, "wand")
    assert call("inspect", item_id=uid)["item"] == wand
    call("zap", item_id=uid, direction=[1, 0])
    assert charges(engine)[uid] == wand["charges"] - 1
