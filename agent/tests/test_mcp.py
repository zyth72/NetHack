"""Full stdio protocol tests. Default to the production executable."""

import asyncio
from collections import Counter
from contextlib import asynccontextmanager
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agent.actions import ACTIONS
from agent.engine import ROOT


async def check_map(call, memory, result):
    """Keep a client-side map from deltas alone and audit it after every step."""
    changes = result["map_changes"]
    if changes["reset"]:
        memory.clear()
    for point in changes["forgotten"]:
        del memory[tuple(point)]
    memory.update({tuple(c["position"]): c for c in changes["cells"]})
    snapshot = await call("observe")
    assert memory == {tuple(c["position"]): c for c in snapshot["map"]}
    for key in ("turn", "level", "here", "adjacent", "visible_monsters", "sensed_monsters"):
        assert result[key] == snapshot[key]
    return snapshot


async def explore(call, result, attempts):
    """Use only public nearby information. Avoid pets, markers and known traps."""
    candidates = []
    for cell in result["adjacent"]:
        occupant = cell.get("visible_monster") or cell.get("sensed_monster")
        if occupant:
            if occupant["attitude"] == "hostile":
                return await call("attack", direction=cell["direction"])
            continue
        if "marker" in cell or "trap" in cell:
            continue
        terrain = cell.get("terrain")
        if terrain in ("floor", "corridor", "doorway", "open door", "closed door"):
            candidates.append(cell)
    if not candidates:
        return await call("search")
    target = min(candidates, key=lambda c: attempts[tuple(c["position"])])
    attempts[tuple(target["position"])] += 1
    action = "open" if target["terrain"] == "closed door" else "move"
    return await call(action, direction=target["direction"])


@asynccontextmanager
async def client(home, scenario=None, *, live=False):
    args = ["-m", "agent.server"] if not scenario else ["-m", "agent.tests.scenario", scenario]
    if live:
        args.append("--live")
    params = StdioServerParameters(command=sys.executable, args=args,
                                  env={"NETHACK_AGENT_HOME": str(home)}, cwd=ROOT)
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        tools = (await session.list_tools()).tools
        names = {t.name for t in tools}
        for tool in tools:
            has_caption = "decision" in tool.inputSchema["properties"]
            assert has_caption == (live and tool.name not in ("observe", "inspect", "list_actions", "list_saves"))
        assert {"new_game", "observe", "inspect", "act", "save_game", "load_game",
                "answer", "cancel", "move", "attack", "pray", "chat", "zap"} <= names
        assert {k for k, a in ACTIONS.items() if a.tool} <= names

        async def call(tool, *, error=None, **args):
            response = await session.call_tool(tool, args)
            result = response.structuredContent
            assert result and result == json.loads(response.content[0].text), response
            assert response.isError == (error is not None), result
            assert result.get("error") == error and "_test" not in result, result
            return result

        yield call


def test_wand_mcp(tmp_path):
    async def run():
        async with client(tmp_path) as call:
            game = await call("new_game", role="healer")
            state = await call("observe")
            assert state["turn"] == game["turn"]
            wand = next(i for i in state["inventory"] if i.get("type") == "sleep"
                        and i["class"] == "wand")
            result = await call("act", action="zap", item_id=wand["item_id"], direction=[1, 0])
            print("MCP zap east", wand["item_id"], "initial charges", wand["charges"],
                  "turns", result["turns_elapsed"], "status", result["status"])
            assert result["turns_elapsed"] > 0
            # A reflected ray can put the hero to sleep until monsters kill them.
            if result["status"] == "ended":
                assert result["result"]["outcome"] == "died"
                return
            changed = result["inventory_changes"]["items"]
            assert any(i["item_id"] == wand["item_id"] and i["charges"] == wand["charges"] - 1
                       for i in changed)
            assert result["visible_monsters"] == (await call("observe"))["visible_monsters"]
            await call("zap", item_id=4294967295, error="item_not_in_inventory")
            await call("act", action="wizwish", error="unsupported_action")

    asyncio.run(run())


def test_restart_then_die(tmp_path):
    async def run():
        async with client(tmp_path) as call:
            initial = await call("new_game", role="healer", name="Iris", slot="run1")
            await call("search", force=True)
            before = await call("observe")
            assert before["turn"] > initial["turn"]
            saved = await call("save_game")
            assert saved["status"] == "saved"
            print("Saved", before["level"], "position", before["player"]["position"],
                  "turn", before["turn"], "hp", before["player"]["hp"],
                  "inventory stacks", len(before["inventory"]))
        # stdio_client has closed the service, in addition to NetHack's own exit.
        async with client(tmp_path) as call:
            assert (await call("list_saves"))["saves"] == [{"slot": "run1", "name": "Iris"}]
            resumed = await call("load_game", slot="run1")
            for key in ("level", "turn", "inventory", "spells"):
                assert before[key] == resumed[key]
            for key in ("name", "position", "hp", "role", "max_hp"):
                assert before["player"][key] == resumed["player"][key]
            assert resumed["map_changes"]["reset"]
            memory, attempts = {}, Counter()
            await check_map(call, memory, resumed)
            result = await call("wait", turns=2)
            assert result["turn"] > resumed["turn"]
            for step in range(1500):
                if result["status"] == "ended":
                    break
                await check_map(call, memory, result)
                if result["status"] == "pending":
                    result = await call("cancel", request_id=result["pending"]["request_id"])
                elif step < 40:
                    result = await explore(call, result, attempts)
                else:
                    result = await call("wait", turns=1000)
            assert result["status"] == "ended"
            summary = result["result"]
            assert summary["outcome"] == "died" and summary["reason"]
            assert summary["name"] == "Iris" and summary["turn"] > resumed["turn"]
            assert (await call("observe"))["result"] == summary
            assert not (await call("list_saves"))["saves"]
            print("Restored and died", summary, "verified decisions", step + 1)

    asyncio.run(run())


def test_quit_mcp(tmp_path):
    async def run():
        async with client(tmp_path) as call:
            actions = (await call("list_actions", group="interact"))["actions"]
            assert any(a["action"] == "open" and a["required"] == ["direction"] for a in actions)
            await call("new_game")
            request = (await call("pray"))["pending"]
            await call("cancel", request_id=request["request_id"])
            first = await call("quit")
            prompt = first["pending"]
            assert set(prompt["options"]) == {"yes", "no"}
            cancelled = await call("cancel", request_id=prompt["request_id"])
            assert cancelled["status"] == "ready" and cancelled["turn"] == first["turn"]
            quit_request = (await call("quit"))["pending"]
            stale = await call("answer", request_id=prompt["request_id"], choice="yes",
                               error="stale_request")
            assert stale["pending"] == quit_request
            result = await call("act", action="answer", request_id=quit_request["request_id"],
                                choice="yes")
            assert result["result"]["outcome"] == "quit"
            print("MCP quit", result["result"])

    asyncio.run(run())


def test_map_deltas_mcp(tmp_path):
    async def run():
        async with client(tmp_path) as call:
            first = await call("new_game", role="healer")
            position = first["player"]["position"]
            item = next(it for it in first["inventory"] if it["class"] == "food")
            memory = {}
            assert first["map_changes"]["reset"]
            await check_map(call, memory, first)
            dropped = await call("drop", item_id=item["item_id"], count=1)
            changes = dropped["map_changes"]
            assert not changes["reset"]
            state = await check_map(call, memory, dropped)
            cell = (await call("inspect", target=position))["cell"]
            assert cell["object"] == "food" and memory[tuple(position)] == cell == dropped["here"]
            local = await call("observe", visible_only=True, radius=1)
            assert local["turn"] == state["turn"] and local["here"] == cell
            assert all(c["visible"] for c in local["map"])
            assert local["visible_monsters"] == state["visible_monsters"]
            for monster in state["visible_monsters"]:
                record = await call("inspect", target=monster["position"])
                assert record["visible_monster"] == monster
            print("MCP drop", position, "changed cells", len(changes["cells"]),
                  "visible", [m["name"] for m in state["visible_monsters"]])

    asyncio.run(run())


def test_door_mcp(tmp_path):
    """Choose a door, move and attack using just the public decision data."""
    async def run():
        async with client(tmp_path, "door") as call:
            start = await call("new_game")
            assert not start["visible_monsters"]
            door = next(c for c in start["adjacent"] if c.get("terrain") == "closed door")
            for _ in range(50):
                opened = await call("open", direction=door["direction"])
                if opened["visible_monsters"]:
                    break
            target, = opened["visible_monsters"]
            assert target["name"] == "jackal" and target["attitude"] == "hostile"
            assert target["distance"] == 2
            assert any(c.get("terrain") == "open door" and c["position"] == door["position"]
                       for c in opened["map_changes"]["cells"])
            step = await call("move", direction=target["direction"])
            assert step["here"]["position"] == door["position"]
            enemy = next(c for c in step["adjacent"] if c.get("visible_monster"))
            assert enemy["visible_monster"]["distance"] == 1
            result = await call("attack", direction=enemy["direction"])
            assert result["turns_elapsed"] == 1
            print("MCP door, move, attack", target)

    asyncio.run(run())


def test_monster_reports_mcp(tmp_path):
    """A reading is an event, never a new target or a source of tracking."""
    async def run():
        async with client(tmp_path, "probing") as call:
            start = await call("new_game", role="healer")
            assert "monster_reports" not in start and "jackal" not in str(start)
            scope = next(i for i in start["inventory"] if i.get("type") == "stethoscope")
            wand = next(i for i in start["inventory"] if i["class"] == "wand" and "type" not in i)
            heard = await call("apply", item_id=scope["item_id"], direction=[1, 0])
            assert heard["turns_elapsed"] == 0
            report, = heard["monster_reports"]
            assert report["turn"] == start["turn"]
            assert report["display_name"] == "the jackal"
            assert report["attitude"] == "hostile" and report["activity"] == "immobile"
            assert report["conditions"] == ["invisible"]
            assert not {"position", "monster_id", "type", "direction"} & report.keys()
            assert [m["name"] for m in heard["visible_monsters"]] == ["newt"]
            assert not heard["sensed_monsters"]
            cell = await call("inspect", target=[36, 10])
            assert cell["cell"]["marker"] == "unseen_creature" and "jackal" not in str(cell)
            assert "monster_reports" not in await call("observe")
            zapped = await call("zap", item_id=wand["item_id"], direction=[1, 0])
            first, second = zapped["monster_reports"]
            assert first == report and second["display_name"] == "the newt"
            assert zapped["turns_elapsed"] == 1
            for reading in (first, second):
                # Compare against NetHack's own message, with variable HP.
                description = ("Status of {display_name} ({alignment}, {size}):  "
                               "Level {level}  HP {hp}({max_hp})  AC {armor_class}")
                assert any(m.startswith(description.format(**reading)) for m in zapped["messages"])
            assert "monster_reports" not in await call("apply", item_id=scope["item_id"],
                                                     direction=[-1, 0])
            print("MCP stethoscope", report, "probing", [first["display_name"], second["display_name"]])

    asyncio.run(run())


def test_shop_mcp(tmp_path):
    """Distinguish identically named used and intact goods without parsing labels."""
    async def run():
        async with client(tmp_path, "potion_shop") as call:
            await call("new_game")
            start = (await call("act", action="showgold"))["finances"]
            assert start["accounts"] == []
            pickup = await call("pickup")
            goods = next(i for i in pickup["inventory_changes"]["items"] if i.get("unpaid"))
            assert goods["quantity"] == 2
            uid = goods["item_id"]
            await call("quaff", item_id=uid)
            left = (await call("inspect", item_id=uid))["item"]
            assert left["quantity"] == 1 and left["unpaid_price"] * 2 == goods["unpaid_price"]
            request = (await call("act", action="pay"))["pending"]
            used, intact = sorted(request["options"], key=lambda o: not o["used_up"])
            assert used["used_up"] and "item_id" not in used
            assert not intact["used_up"] and intact["item_id"] == uid
            assert used["price"] == intact["price"] == left["unpaid_price"]
            selections = [{"option_id": row["option_id"]} for row in (used, intact)]
            await call("answer", request_id=request["request_id"],
                       selections=[{**selections[0], "count": 1}], error="invalid_answer")
            await call("answer", request_id=request["request_id"], selections=selections)
            final = (await call("act", action="showgold"))["finances"]
            assert start["wallet"] - final["wallet"] == goods["unpaid_price"]
            assert final["accounts"] == []
            print("MCP shop", uid, "used", used["price"], "intact", intact["price"],
                  "wallet", start["wallet"], "->", final["wallet"])

    asyncio.run(run())


def test_ascension_mcp(tmp_path):
    async def run():
        async with client(tmp_path, "ascension") as call:
            first = await call("new_game", name="Vega")
            amulet, = [i for i in first["inventory"] if i["class"] == "amulet"]
            result = await call("offer", item_id=amulet["item_id"])
            assert result["status"] == "ended"
            assert result["result"]["name"] == "Vega"
            assert result["result"]["outcome"] == "ascended"
            assert (await call("observe"))["result"] == result["result"]
            print("MCP controlled ascension", result["result"])

    asyncio.run(run())
