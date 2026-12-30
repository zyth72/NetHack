"""Local spectator stream. No test opens a real player's slot."""

import asyncio
import os
import stat
import subprocess
import unicodedata

import pytest

from agent.broadcast import Broadcast, public_event
from agent.engine import ROOT
from agent.tests.test_mcp import client
from agent.view import index
from agent.watch import Board, records


def watch(home, *args, check=True):
    # Run from outside the repository with the stock interpreter.
    return subprocess.run(
        [ROOT / "agent/watch.sh", "demo", *args], cwd=home, encoding="utf-8",
        env={**os.environ, "NETHACK_AGENT_HOME": str(home), "COLUMNS": "50", "LINES": "44"},
        capture_output=True, check=check, timeout=10,
    )


def test_live_is_opt_in(tmp_path):
    async def run():
        async with client(tmp_path) as call:
            await call("new_game", slot="demo")
            await call("search", decision="private", error="invalid_arguments")
            await call("save_game")
            assert not path.exists()
        async with client(tmp_path, live=True) as call:
            await call("load_game", slot="demo")
            event, = records(path, False)
            assert event["action"] == "load_game" and event["map_changes"]["reset"]
            assert stat.S_IMODE(path.stat().st_mode) == 0o600

    path = tmp_path / "demo/watch.jsonl"
    asyncio.run(run())


def test_live_game_and_replay(tmp_path):
    path = tmp_path / "demo/watch.jsonl"

    async def run():
        async with client(tmp_path, live=True) as call:
            first = await call("new_game", slot="demo", name="Iris", decision="探索第一层。")
            start = path.stat()
            assert stat.S_IMODE(start.st_mode) == 0o600
            await call("observe")
            await call("inspect", target=first["player"]["position"])
            await call("observe", decision="读状态", error="invalid_arguments")
            for bad in ("", " ", "a\n", "\033[2J", "人" * 101, None, 1):
                await call("search", decision=bad, error="invalid_arguments")
            assert (await call("observe"))["turn"] == first["turn"]
            assert path.stat().st_size == start.st_size
            food = next(i for i in first["inventory"] if i["class"] == "food")
            dropped = await call("act", action="drop", item_id=food["item_id"], count=1,
                                 decision="放下一颗苹果。")
            board = Board()
            events = list(records(path, False))
            assert [e["action"] for e in events] == ["new_game", "drop"]
            for event in events:
                board.apply(event)
            snapshot = await call("observe")
            assert board.cells == index(snapshot["map"])
            for key in ("visible_monsters", "sensed_monsters", "player", "level"):
                assert board.scene[key] == snapshot[key]
            assert board.captions[-1] == (dropped["turn"], "放下一颗苹果。")
            assert (await call("save_game"))["status"] == "saved"
            assert "已存档" in watch(tmp_path, "--once").stdout

        async with client(tmp_path, live=True) as call:
            resumed = await call("load_game", slot="demo")
            assert resumed["turn"] == snapshot["turn"]
            prompt = (await call("quit", decision="结束这局演示。"))["pending"]
            await call("answer", request_id="stale", choice="yes",
                       decision="过期解说", error="stale_request")
            await call("answer", request_id=prompt["request_id"], choice="yes")
            await call("observe")
            assert path.stat().st_ino == start.st_ino
            events = list(records(path, False))
            assert [e["action"] for e in events] == [
                "new_game", "drop", "save_game", "load_game", "quit", "answer"]
            assert events[-2]["prompt"] == prompt["prompt"]
            assert events[-1]["result"]["outcome"] == "quit"
            assert prompt["request_id"] not in path.read_text()
            output = watch(tmp_path, "--once").stdout
            assert "已结束" in output and "Iris" in output and "得分" in output
            assert "结束这局演示。" in output and "过期解说" not in output
            assert "\033" not in output
            replay = watch(tmp_path, "--replay", "--delay", "0").stdout
            assert replay.count("NetHack  /") == len(events) and "等待回答" in replay
            clip = watch(tmp_path, "--replay", "--delay", "0", "--to-turn", str(first["turn"])).stdout
            assert clip.count("NetHack  /") == 1 and "探索第一层。" in clip
            captions = watch(tmp_path, "--decisions", "--from-turn", str(dropped["turn"])).stdout
            assert len(captions.splitlines()) == 2
            assert "放下一颗苹果" in captions and "探索第一层" not in captions
            assert "quit" in captions and "结束这局演示" in captions
            await call("new_game", slot="demo", name="Nora")
            assert path.stat().st_ino != start.st_ino
            assert len(list(records(path, False))) == 1
            output = watch(tmp_path, "--once").stdout
            assert "Nora" in output and "Iris" not in output and "玩家决策" not in output

    asyncio.run(run())


def test_spectator_failure_does_not_retry_game_action(tmp_path):
    async def run():
        async with client(tmp_path, live=True) as call:
            # Simulate a temporarily unwritable log path, even when running as root.
            path = tmp_path / "demo/watch.jsonl"
            path.mkdir(parents=True)
            before = await call("new_game", slot="demo")
            assert {p.name for p in path.parent.iterdir() if p.is_file()} == {"player", "lock"}
            after = await call("search", force=True)
            assert after["turn"] > before["turn"]
            path.rmdir()
            recovered = await call("search", force=True, decision="继续搜索。")
            event, = records(path, False)
            assert event["turn"] == recovered["turn"]
            assert event["map_changes"]["reset"]
            assert event["map_changes"]["cells"] == (await call("observe"))["map"]
            assert "继续搜索。" in watch(tmp_path, "--once").stdout

    asyncio.run(run())


def test_only_public_answer_fields_are_recorded():
    args = {"action": "answer", "request_id": "secret-token", "text": "secret-wish",
            "selections": [{"option_id": 1}], "decision": "公开选择"}
    data = {"slot": "demo", "messages": [], "pending": {"prompt": "Question?",
            "options": ["secret-option"], "request_id": "secret-request"},
            "_test": {"wands": ["secret-diagnostic"]}, "inventory": ["secret-item"]}
    event = public_event("act", args, data)
    assert event == {"action": "answer", "args": {}, "messages": [],
                     "decision": "公开选择", "prompt": "Question?"}


def test_resume_never_mixes_different_games(tmp_path):
    path = tmp_path / "demo/watch.jsonl"
    path.parent.mkdir()
    stream = Broadcast(tmp_path)
    first = dict(sample_event(), slot="demo", turns_elapsed=0)
    state = {"map": first["map_changes"]["cells"]}
    stream.publish("new_game", {"decision": "第一局"}, first, state)
    stream.publish("save_game", {}, dict(first, status="saved", messages=["x" * 8192]), state)
    stream.publish("load_game", {}, first, state)
    assert len(list(records(path, False))) == 3
    stream.publish("save_game", {}, dict(first, status="saved"), state)
    other = dict(first, player=dict(first["player"], name="Nora"))
    stream.publish("load_game", {}, other, state)
    event, = records(path, False)
    assert event["start"] and event["player"]["name"] == "Nora"


def test_tail_incomplete_and_replaced_files(tmp_path, monkeypatch):
    path = tmp_path / "watch.jsonl"
    monkeypatch.setattr("agent.watch.time.sleep", lambda _: None)
    reader = records(path, follow=True)
    assert next(reader) is None
    path.write_bytes(b'{"turn":1}\n{"tu')
    assert next(reader) == {"turn": 1}
    assert next(reader) is None
    with path.open("ab") as f:
        f.write(b'rn":2}\n')
    assert next(reader) == {"turn": 2}
    assert next(reader) is None
    replacement = tmp_path / "replace"
    replacement.write_bytes(b'{"turn":3}\n{"turn":4}\n')
    replacement.replace(path)
    assert next(reader) == {"turn": 3}
    assert next(reader) == {"turn": 4}
    assert next(reader) is None
    path.write_bytes(b'{"turn":5}\n')
    assert next(reader) == {"turn": 5}
    reader.close()


def sample_event():
    return {"turn": 3, "action": "search", "status": "ready", "args": {},
            "messages": ["A message."], "level": {"depth": 1},
            "player": {"name": "Iris", "position": [3, 4], "hp": 5, "max_hp": 10,
                       "energy": 4, "max_energy": 7, "armor_class": 8,
                       "experience_level": 1, "conditions": [], "hunger": "normal"},
            "map_changes": {"reset": True, "forgotten": [], "cells": [
                {"position": [3, 4], "visible": True, "terrain": "floor"},
                {"position": [4, 4], "visible": True, "terrain": "closed door"}]},
            "visible_monsters": [{"name": "kitten", "attitude": "tame", "offset": [-1, 0],
                                  "position": [2, 4], "distance": 1}],
            "sensed_monsters": [{"name": "fox", "attitude": "hostile", "offset": [2, 0],
                                 "position": [5, 4], "distance": 2}]}


def test_board_forgets_cells_and_creatures():
    board = Board()
    first = sample_event()
    board.apply(dict(first, decision="检查门口。"))
    frame = board.render(50, 44)
    assert "宠物  kitten" in frame and "感知 敌对  fox" in frame
    assert "p @ + ?" in frame
    second = dict(first, turn=4, visible_monsters=[], sensed_monsters=[],
                  map_changes={"reset": False, "forgotten": [[4, 4]], "cells": []})
    board.apply(second)
    assert set(board.cells) == {(3, 4)}
    frame = board.render(50, 44)
    assert "kitten" not in frame and "fox" not in frame and "检查门口。" in frame
    board.apply(dict(second, level={"branch": "The Gnomish Mines", "depth": 5},
                     map_changes={"reset": True, "forgotten": [], "cells": []}))
    assert not board.cells
    assert "侏儒矿坑 5" in board.render(50, 44)
    board.apply(dict(first, action="new_game"))
    assert not board.captions and len(board.actions) == 1


def test_only_two_recent_messages_fit_in_three_rows():
    board = Board()
    event = sample_event()
    board.apply(dict(event, messages=["old", "recent", "latest"]))
    assert board.render(50, 44).split("── 游戏消息\n")[1].splitlines() == [
        " recent", " latest"]
    board.apply(dict(event, messages=["latest", "latest"]))
    assert board.render(50, 44).split("── 游戏消息\n")[1].splitlines() == [
        " recent", " ×3 latest"]
    board.apply(dict(event, messages=["more " * 70]))
    messages = board.render(50, 44).split("── 游戏消息\n")[1].splitlines()
    assert len(messages) == 3 and messages[-1].endswith("…")
    assert "latest" not in messages[0]


@pytest.mark.parametrize("columns,rows", [(50, 44), (80, 24), (33, 32), (28, 18)])
def test_terminal_size_and_escaping(columns, rows):
    board = Board()
    event = sample_event()
    event["map_changes"]["cells"] = [
        {"position": [x, y], "visible": True, "terrain": "wall"}
        for x in range(1, 80) for y in range(21)]
    board.apply(dict(event, decision="小心陷阱" * 25, status="pending",
                     prompt="Should I " + "open the door " * 10 + "?",
                     messages=["\033[2J\r\n\tInjected\007"]))
    frame = board.render(columns, rows)
    assert len(frame.splitlines()) <= rows
    assert "玩家决策" in frame and "小心陷阱" in frame and "等待回答" in frame
    assert "@" in frame and "Injected" in frame
    for line in frame.split("\n"):
        assert all(c.isprintable() for c in line)
        assert sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in line) <= columns


def test_watch_invalid_input(tmp_path):
    for args in (("--once",), ("--delay", "nan"), ("--replay", "--from-turn", "-1"),
                 ("--once", "--to-turn", "1"), ("--decisions", "--from-turn", "5", "--to-turn", "1")):
        assert watch(tmp_path, *args, check=False).returncode == 2
    assert not list(tmp_path.iterdir())
