"""Full stdio protocol tests. Default to the production executable."""

import asyncio
from contextlib import asynccontextmanager
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agent.actions import ACTIONS
from agent.engine import ROOT


@asynccontextmanager
async def client(home, scenario=None):
    args = ["-m", "agent.server"] if not scenario else ["-m", "agent.tests.scenario", scenario]
    params = StdioServerParameters(command=sys.executable, args=args,
                                  env={"NETHACK_AGENT_HOME": str(home)}, cwd=ROOT)
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        names = {t.name for t in (await session.list_tools()).tools}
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
            await call("new_game", role="healer", name="Iris", slot="run1")
            await call("search")
            before = await call("observe")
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
            result = await call("wait", turns=2)
            assert result["turn"] > resumed["turn"]
            for _ in range(1500):
                if result["status"] == "ended":
                    break
                if result["status"] == "pending":
                    result = await call("cancel", request_id=result["pending"]["request_id"])
                else:
                    result = await call("wait", turns=1000)
            assert result["status"] == "ended"
            summary = result["result"]
            assert summary["outcome"] == "died" and summary["reason"]
            assert summary["name"] == "Iris" and summary["turn"] > resumed["turn"]
            assert (await call("observe"))["result"] == summary
            assert not (await call("list_saves"))["saves"]
            print("Restored and died", summary)

    asyncio.run(run())


def test_quit_mcp(tmp_path):
    async def run():
        async with client(tmp_path) as call:
            actions = (await call("list_actions", group="interact"))["actions"]
            assert any(a["action"] == "open" and a["required"] == ["direction"] for a in actions)
            await call("new_game")
            request = (await call("pray"))["pending"]
            await call("cancel", request_id=request["request_id"])
            quit_request = (await call("quit"))["pending"]
            stale = await call("answer", request_id=request["request_id"], choice="yes",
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
            memory = {tuple(c["position"]): c for c in first["map_changes"]["cells"]}
            assert first["map_changes"]["reset"]
            dropped = await call("drop", item_id=item["item_id"], count=1)
            changes = dropped["map_changes"]
            assert not changes["reset"]
            for point in changes["forgotten"]:
                memory.pop(tuple(point))
            memory.update({tuple(c["position"]): c for c in changes["cells"]})
            cell = (await call("inspect", target=position))["cell"]
            assert cell["object"] == "food" and memory[tuple(position)] == cell == dropped["here"]
            state = await call("observe")
            assert memory == {tuple(c["position"]): c for c in state["map"]}
            local = await call("observe", visible_only=True, radius=1)
            assert local["turn"] == state["turn"] and local["here"] == cell
            assert all(c["visible"] for c in local["map"])
            assert local["visible_monsters"] == state["visible_monsters"]
            assert dropped["visible_monsters"] == state["visible_monsters"]
            assert dropped["sensed_monsters"] == state["sensed_monsters"]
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
