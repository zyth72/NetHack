"""Optional, local, one-way stream of public MCP decisions for spectators."""

import json
import os
from pathlib import Path
import sys
import tempfile


def public_event(tool, args, data):
    # Whitelist what a spectator needs. In particular, never copy request IDs,
    # typed answers, menu selections, save metadata or engine diagnostics.
    event = {k: data[k] for k in (
        "turn", "turns_elapsed", "level", "player", "map_changes", "visible_monsters",
        "sensed_monsters", "messages", "status", "result", "error") if k in data}
    event["action"] = args["action"] if tool == "act" else tool
    if "decision" in args:
        event["decision"] = args["decision"]
    event["args"] = {k: args[k] for k in (
        "direction", "target", "turns", "count", "item_id", "spell_id", "choice") if k in args}
    if "pending" in data:
        event["prompt"] = data["pending"]["prompt"]
    return event


def replace_log(path, line):
    # A fresh inode resets connected viewers even for equal-length first frames.
    f = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with f:
            f.write(line)
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def continues_save(path, event):
    """A slot may have been reused with broadcasting off between sessions."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), "rb") as f:
        size = f.seek(0, os.SEEK_END)
        window = 4096
        while True:
            f.seek(max(0, size - window))
            tail = f.read()
            if not tail.endswith(b"\n"):
                return False
            _, sep, last = tail[:-1].rpartition(b"\n")
            if sep or size <= window:
                break
            window *= 2
    try:
        saved = json.loads(last)
        return (saved["status"] == "saved" and saved["turn"] == event["turn"]
                and saved["level"] == event["level"]
                and saved["player"]["name"] == event["player"]["name"]
                and saved["player"]["position"] == event["player"]["position"])
    except (KeyError, ValueError, TypeError):
        return False


class Broadcast:
    def __init__(self, home):
        self.home = home
        self.fresh = self.resync = False

    def publish(self, tool, args, data, state):
        # Only decisions, including zero-turn prompts, carry turns_elapsed.
        if "turns_elapsed" not in data:
            return
        path = self.home / data["slot"] / "watch.jsonl"
        event = public_event(tool, args, data)
        if tool in ("new_game", "load_game"):
            self.fresh = tool == "new_game"
            self.resync = False
        try:
            self.fresh = self.fresh or not path.exists()
            if tool == "load_game" and not self.fresh:
                self.fresh = not continues_save(path, event)
            if self.fresh:
                event["start"] = True
            if (self.fresh or self.resync) and state:
                # The previous delta may have been lost. Send only the player's
                # public map, exactly as observe would, without touching NetHack.
                event["map_changes"] = {"reset": True, "cells": state["map"], "forgotten": []}
            line = (json.dumps(event, separators=(",", ":")) + "\n").encode("ascii")
            if self.fresh:
                replace_log(path, line)
            else:
                flags = os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK
                with os.fdopen(os.open(path, flags), "ab", buffering=0) as f:
                    start = f.tell()
                    if f.write(line) != len(line):
                        f.truncate(start)
                        raise OSError("incomplete spectator frame")
            self.fresh = self.resync = False
        except OSError as exc:
            # A logging failure must not turn an executed move into a tool
            # error which the client might retry.
            self.resync = True
            print(f"NetHack spectator output failed: {exc}", file=sys.stderr)
