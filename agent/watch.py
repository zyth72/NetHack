"""Read-only terminal viewer of the public NetHack decision stream."""

import argparse
from collections import deque
import json
import math
import os
import re
import shutil
import sys
import textwrap
import time
import unicodedata

from .engine import state_home

BRANCHES = {
    "The Dungeons of Doom": "地牢", "The Gnomish Mines": "侏儒矿坑",
    "Sokoban": "推箱子", "The Quest": "职业任务", "Gehennom": "地狱",
    "Fort Ludios": "卢迪奥斯堡", "Vlad's Tower": "弗拉德之塔",
    "The Elemental Planes": "元素位面", "The Tutorial": "教程",
}
TILES = {
    "floor": ("·", 90), "wall": ("#", 37), "corridor": ("=", 36),
    "closed door": ("+", 93), "open door": ("/", 33), "doorway": ("/", 33),
    "altar": ("_", 95), "fountain": ("{", 94), "sink": ("{", 37),
    "grave": ("|", 37), "tree": ("T", 32), "iron bars": ("#", 34),
    "water": ("~", 94), "pool": ("~", 94), "ice": ("~", 96),
    "molten lava": ("~", 91), "engraving": ("`", 37), "throne": ("T", 93),
}
ATTITUDES = {"hostile": ("!", 91, "敌对"), "tame": ("p", 92, "宠物"),
             "peaceful": ("o", 94, "友善"), "unknown": ("?", 95, "未知")}
DIRECTIONS = {(-1, -1): "西北", (0, -1): "北", (1, -1): "东北",
              (-1, 0): "西", (0, 0): "自身", (1, 0): "东",
              (-1, 1): "西南", (0, 1): "南", (1, 1): "东南",
              (0, 0, 1): "下", (0, 0, -1): "上"}


def safe_text(value):
    return "".join(c if c.isprintable() else " " for c in str(value))


def chunks(value, width):
    """Wrap game text in terminal columns. Never emit control characters."""
    value = safe_text(value)
    if value.isascii() and len(value) > width:
        yield from textwrap.wrap(value, width, break_on_hyphens=False) or [""]
        return
    line, used = "", 0
    for c in value:
        n = 2 if unicodedata.east_asian_width(c) in "WF" else 1
        if n > width:
            c, n = "?", 1
        if used + n > width:
            if c in "，。；！？、）》」" and len(line) > 1 and width >= 4:
                yield line[:-1]
                line = line[-1]
                used = 2 if unicodedata.east_asian_width(line) in "WF" else 1
            else:
                yield line
                line, used = "", 0
        line += c
        used += n
    yield line


def tile(cell):
    terrain = cell.get("terrain", "")
    if "marker" in cell:
        return "?", 95
    if "trap" in cell:
        return "^", 91
    if "object" in cell:
        return {"coin": ("$", 93), "boulder": ("0", 37)}.get(cell["object"], ("*", 95))
    if "stair" in terrain or "ladder" in terrain:
        return ("<" if "up" in terrain else ">" if "down" in terrain else "%"), 96
    return TILES.get(terrain, ("~", 33))


def describe(event):
    args = event["args"]
    parts = [f"T{event['turn']:<5}", event["action"]]
    if "direction" in args:
        parts.append(DIRECTIONS[tuple(args["direction"])])
    for key, prefix in (("item_id", "#"), ("spell_id", "spell #"), ("target", ""),
                        ("count", "×"), ("turns", "×"), ("choice", "")):
        if key in args:
            parts.append(prefix + str(args[key]))
    if event.get("error"):
        parts.append(event["error"])
    elif event.get("turns_elapsed", 0) > 1:
        parts.append(f"+{event['turns_elapsed']} 回合")
    return "  ".join(parts)


class Board:
    def __init__(self):
        self.cells = {}
        self.actions = deque(maxlen=4)
        self.captions = deque(maxlen=4)
        self.messages = deque(maxlen=2)
        self.event = self.scene = None

    def apply(self, event):
        if event.get("start") or event["action"] == "new_game":
            self.cells.clear()
            self.actions.clear()
            self.captions.clear()
            self.messages.clear()
            self.scene = None
        if "decision" in event:
            self.captions.append((event["turn"], event["decision"]))
        changes = event.get("map_changes")
        if changes:
            if changes["reset"]:
                self.cells.clear()
            for pos in changes["forgotten"]:
                self.cells.pop(tuple(pos), None)
            for cell in changes["cells"]:
                self.cells[tuple(cell["position"])] = cell
            self.scene = event
        self.event = event
        self.actions.append(describe(event))
        for message in event["messages"]:
            repeats = 1
            if self.messages and self.messages[-1][0] == message:
                repeats += self.messages.pop()[1]
            self.messages.append((message, repeats))

    def render(self, columns, rows, color=False, replay=False):
        width = max(1, columns - 2)
        lines = []

        def paint(text, ink):
            return f"\033[{ink}m{text}\033[0m" if color else text

        def add(text, ink=None):
            text = next(chunks(text, width))
            lines.append(" " + (paint(text, ink) if ink else text))

        def paragraph(text, limit, ink):
            wrapped = list(chunks(text, width))
            if len(wrapped) > limit:
                wrapped[limit - 1] = next(chunks(wrapped[limit - 1], max(1, width - 2))) + "…"
            for line in wrapped[:limit]:
                add(line, ink)

        event, scene = self.event, self.scene
        if not scene:
            if event and event["status"] == "ended":
                result = event["result"]
                add(f"已结束  {result['name']}   T {event['turn']}   得分 {result['score']}")
                paragraph(result["reason"], 2, 93)
            else:
                add("等待 NetHack 开局…")
            return "\n".join(lines[:rows])
        player = scene["player"]
        x, y = player["position"]
        status = event["status"]
        mode = {"saved": "已存档", "ended": "已结束"}.get(status, "回放" if replay else "LIVE")
        add(f"NetHack  /  {mode}   {player['name']}   T {event['turn']}", "1;96")
        if status == "ended":
            outcome = event["result"]
            add(f"{outcome['outcome']}   得分 {outcome['score']}   金币 {outcome['gold']}"
                f"   深度 {outcome['depth']}", "1;93")
            paragraph(outcome["reason"], 2, 93)
            add("下图为结算前最后一次观察")
        else:
            add(f"HP {player['hp']}/{player['max_hp']}   MP {player['energy']}/{player['max_energy']}"
                f"   AC {player['armor_class']}   Lv {player['experience_level']}",
                91 if player["hp"] * 3 <= player["max_hp"] else None)
            branch = scene["level"].get("branch", "地牢")
            add(f"{BRANCHES.get(branch, branch)} {scene['level']['depth']}   ({x},{y})   {player['hunger']}  "
                + " ".join(player["conditions"]))
        roomy = rows >= 32
        if self.captions:
            turn, caption = self.captions[-1]
            add(f"── 玩家决策  T{turn}", "1;93")
            paragraph(caption, 5 if roomy else 2, 97)
        if status == "pending":
            paragraph("等待回答  " + event["prompt"], 3 if roomy else 2, 93)

        marks = {}
        monsters = []
        for key in ("visible_monsters", "sensed_monsters"):
            for m in scene[key]:
                symbol, ink, attitude = ATTITUDES[m["attitude"]]
                if key == "sensed_monsters":
                    symbol, ink, attitude = "?", 95, "感知 " + attitude
                marks[tuple(m["position"])] = (symbol, ink)
                label = f"{symbol}  {attitude}  {m['name']}  {m['offset']}"
                if "activity" in m:
                    label += "  " + m["activity"]
                monsters.append((m["distance"], label, ink))
        marks[x, y] = ("@", "1;96")
        count = min(max(1, len(monsters)), 4 if roomy else 2)
        history = 4 if roomy else 1
        height = min(21, max(1, rows - len(lines) - count - history - (7 if roomy else 4)))
        cols = min(79, (width + 1) // 2)
        xs, ys = zip(*(self.cells.keys() | marks.keys()))
        height = min(height, max(ys) - min(ys) + 1)
        if max(xs) - min(xs) < cols:
            left = (min(xs) + max(xs) - cols + 1) // 2
        else:
            left = min(max(x - cols // 2, min(xs)), max(xs) - cols + 1)
        left = max(1, min(left, 80 - cols))
        top = min(max(min(ys), y - height // 2), max(ys) - height + 1)
        for j in range(top, top + height):
            row = []
            for i in range(left, left + cols):
                pos = (i, j)
                if pos in marks:
                    row.append(paint(*marks[pos]))
                elif pos in self.cells:
                    cell = self.cells[pos]
                    symbol, ink = tile(cell)
                    row.append(paint(symbol, ink if cell["visible"] else "2;37"))
                else:
                    row.append(" ")
            lines.append(" " + " ".join(row))
        add("@我  p宠物  !敌人  +门  *物品  >下楼  ^陷阱", 36)
        if roomy:
            add(f"── 视野与感知  {len(monsters)}", 96)
        if monsters:
            for _, label, ink in sorted(monsters)[:count]:
                add(label, ink)
        else:
            add("附近未发现生物", 90)
        if roomy:
            add("── 行动  /  MCP", 96)
        for action in list(self.actions)[-history:]:
            add(action, 97 if action == self.actions[-1] else 90)
        if self.messages:
            if roomy:
                add("── 游戏消息", 96)
            limit = min(3, max(1, rows - len(lines)))
            messages = [f"×{n} {msg}" if n > 1 else msg for msg, n in self.messages]
            latest = messages[-1]
            if len(messages) == 2:
                earlier = list(chunks(messages[0], width))
                if len(earlier) + len(list(chunks(latest, width))) <= limit:
                    for line in earlier:
                        add(line)
            paragraph(latest, limit, None)
        # Small rooms leave space for earlier captions without displacing
        # creatures, actions or messages. Show only complete captions.
        if roomy and len(self.captions) > 1:
            for i, (turn, caption) in enumerate(reversed(list(self.captions)[:-1])):
                previous = list(chunks(f"T{turn}  {caption}", width))
                if len(lines) + (i == 0) + len(previous) > rows:
                    break
                if i == 0:
                    add("── 此前决策", 36)
                for line in previous:
                    add(line, 90)
        return "\n".join(lines[:rows])


def records(path, follow):
    """Tail complete lines and detect atomic replacements on a new game."""
    offset, identity = 0, None
    while True:
        try:
            with path.open("rb") as f:
                stat = os.fstat(f.fileno())
                if identity != stat.st_ino or stat.st_size < offset:
                    identity, offset = stat.st_ino, 0
                f.seek(offset)
                while line := f.readline():
                    if not line.endswith(b"\n"):
                        break
                    offset = f.tell()
                    try:
                        yield json.loads(line)
                    except (ValueError, UnicodeError):
                        # A crash may have left an incomplete line before a
                        # restored game. Its load_game event has a full map.
                        continue
        except FileNotFoundError:
            pass
        if not follow:
            return
        yield None
        time.sleep(0.12)


def main():
    parser = argparse.ArgumentParser(description="Watch a local NetHack MCP game")
    parser.add_argument("slot", nargs="?", default="default")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="Print the latest frame and exit")
    mode.add_argument("--replay", action="store_true", help="Replay from the first decision")
    mode.add_argument("--decisions", action="store_true", help="Print the player's public captions and exit")
    parser.add_argument("--from-turn", type=int, default=0, help="Skip earlier replay frames or captions")
    parser.add_argument("--to-turn", type=int, help="Last turn to replay or list, inclusive")
    parser.add_argument("--delay", type=float, default=0.75, help="Seconds per replay decision")
    args = parser.parse_args()
    if not re.fullmatch("[A-Za-z0-9_-]{1,32}", args.slot):
        parser.error("invalid slot")
    if not math.isfinite(args.delay) or args.delay < 0:
        parser.error("invalid delay")
    if (args.from_turn or args.to_turn is not None) and not (args.replay or args.decisions):
        parser.error("turn ranges require --replay or --decisions")
    if args.from_turn < 0 or (args.to_turn is not None and args.to_turn < args.from_turn):
        parser.error("invalid turn range")
    path = state_home() / args.slot / "watch.jsonl"
    tty = sys.stdout.isatty() and not (args.once or args.decisions)
    board = Board()
    size = None
    dirty = True

    def draw():
        nonlocal size, dirty
        size = shutil.get_terminal_size((80, 32))
        frame = board.render(*size, color=tty and "NO_COLOR" not in os.environ, replay=args.replay)
        if tty:
            sys.stdout.write("\033[?25l\033[H" + frame.replace("\n", "\033[K\n") + "\033[K\033[J")
        else:
            print(frame)
        sys.stdout.flush()
        dirty = False

    try:
        for event in records(path, follow=not (args.once or args.replay or args.decisions)):
            if event is None:
                if dirty or size != shutil.get_terminal_size((80, 32)):
                    draw()
                continue
            if args.to_turn is not None and event["turn"] > args.to_turn:
                break
            board.apply(event)
            dirty = True
            if event["turn"] < args.from_turn:
                continue
            if args.decisions and "decision" in event:
                print(safe_text(describe(event)), safe_text(event["decision"]), sep="  ")
            if args.replay:
                draw()
                time.sleep(args.delay)
        if not board.event:
            parser.error(f"No recorded game in slot {args.slot}")
        if args.once:
            draw()
    except KeyboardInterrupt:
        pass
    finally:
        if tty:
            print("\033[0m\033[?25h")


if __name__ == "__main__":
    main()
