"""Run from the repository root with python -m agent.server."""

import argparse
import json
from uuid import uuid4

import anyio
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, TextContent

from . import view
from .actions import ACTIONS, GROUPS
from .broadcast import Broadcast
from .engine import Engine, EngineError
from .schema import DECISION, READ_ONLY, SCHEMAS, TOOLS, advertised_tools, valid_answer


def native_numbers(value):
    """JSON Schema accepts 1.0 as an integer. Jansson distinguishes it from 1."""
    if isinstance(value, dict):
        return {k: native_numbers(v) for k, v in value.items()}
    if isinstance(value, list):
        return [native_numbers(v) for v in value]
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


class Game:
    def __init__(self, engine):
        self.engine = engine
        self.state = self.pending = self.result = self.slot = None
        self.status = "idle"

    def context(self):
        info = {"status": self.status}
        if self.slot:
            info["slot"] = self.slot
        if self.pending:
            info["pending"] = self.pending
        if self.state:
            info["turn"] = self.state["turn"]
        if self.result:
            info.update(result=self.result, turn=self.result["turn"])
        return info

    def accept(self, packet):
        # Test-only engine diagnostics are never part of the public API.
        packet.pop("_test", None)
        self.status = packet["status"]
        self.pending = packet.get("pending")
        if self.pending:
            self.pending["request_id"] = uuid4().hex
        self.result = packet.get("result")
        response = view.update(packet, self.state)
        self.state = packet.get("state")
        return {**response, "slot": self.slot}

    def call(self, name, arguments):
        try:
            return self._dispatch(name, native_numbers(arguments))
        except (EngineError, OSError) as error:
            if not self.engine.process and self.status in ("ready", "pending"):
                self.state = self.pending = None
                self.status = "error"
            code = str(error) if isinstance(error, EngineError) else "storage_or_process_error"
            return {**self.context(), "error": code}

    def _dispatch(self, name, args):
        if name not in TOOLS:
            raise EngineError("unknown_tool")
        if name == "act":
            name = args.pop("action", None)
            if not isinstance(name, str) or name not in (*ACTIONS, "answer", "cancel"):
                raise EngineError("unsupported_action")
        error = next(SCHEMAS[name].iter_errors(args), None)
        if error:
            return {**self.context(), "error": "invalid_arguments", "detail": error.message}
        if name == "list_actions":
            return {"groups": GROUPS, "actions": [
                {"action": key, "group": a.group, "description": a.description,
                 "required": a.required, "optional": [k for k in a.fields if k not in a.required],
                 "standalone": a.tool}
                for key, a in ACTIONS.items() if args.get("group", a.group) == a.group]}
        if name == "list_saves":
            return {"saves": self.engine.saved_games()}
        if name in ("new_game", "load_game"):
            slot = args.pop("slot", "default")
            player = args.pop("name", "Agent")
            config = {"restore": True} if name == "load_game" else {"role": "healer", **args}
            packet = self.engine.start(slot, player, config)
            self.state = None
            self.slot = slot
            return self.accept(packet)
        if name == "observe" and self.result:
            return self.context()
        if name in ("answer", "cancel"):
            if not self.pending or args.pop("request_id") != self.pending["request_id"]:
                raise EngineError("stale_request")
            if name == "cancel":
                return self.accept(self.engine.send({"cancel": True}))
            if not valid_answer(self.pending, args):
                raise EngineError("invalid_answer")
            return self.accept(self.engine.send(args))
        if not self.state:
            raise EngineError("no_active_game")
        if name == "observe":
            return {**self.context(), **view.observe(self.state, **args)}
        if name == "inspect":
            return {**self.context(), **view.inspect(self.state, **args)}
        if self.pending:
            raise EngineError("answer_required")
        if self.status != "ready":
            raise EngineError("no_active_game")
        if name == "travel" and tuple(args["target"]) not in view.index(self.state["map"]):
            raise EngineError("unknown_location")
        response = self.accept(self.engine.send(
            {"action": "save" if name == "save_game" else name, **args}))
        if name == "save_game" and response["status"] == "ready":
            response.setdefault("error", "save_failed")
        return response


async def serve(engine, live=False):
    server = Server("nethack", instructions=(
        "Start with new_game or load_game. Use list_actions for act. "
        "Each decision includes here, adjacent, visible_monsters and sensed_monsters. "
        "Replace both monster lists each time. Only visible_monsters are in sight. "
        "Direction is [dx,dy], east +x, south +y. Reuse direction when aiming along a line. "
        "For map_changes clear on reset, delete forgotten coordinates, "
        "then replace whole cells by position. For inventory_changes delete removed_ids, "
        "then replace items by item_id. Use observe to resync without spending a turn. "
        "When pending, answer or cancel using the latest request_id. When ended, read result. "
        "Save explicitly before disconnecting."
        + (" For important moves add a short public decision caption for spectators." if live else "")))
    game = Game(engine)
    stream = Broadcast(engine.home) if live else None
    lock = anyio.Lock()

    @server.list_tools()
    async def list_tools():
        return list(advertised_tools(live))

    def dispatch(name, arguments):
        inputs = arguments
        if live and name not in READ_ONLY and "decision" in arguments:
            inputs = arguments.copy()
            caption = inputs.pop("decision")
            if (not isinstance(caption, str) or not caption.strip() or not caption.isprintable()
                    or len(caption) > DECISION["maxLength"]):
                return {**game.context(), "error": "invalid_arguments", "detail": "Invalid decision caption"}
        data = game.call(name, inputs)
        if stream:
            stream.publish(name, arguments, data, game.state)
        return data

    @server.call_tool(validate_input=False)
    async def call_tool(name, arguments):
        async with lock:
            data = await anyio.to_thread.run_sync(dispatch, name, arguments)
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(data, separators=(",", ":")))],
            structuredContent=data, isError="error" in data)

    try:
        async with stdio_server() as (reader, writer):
            await server.run(reader, writer, server.create_initialization_options())
    finally:
        engine.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="NetHack MCP server")
    parser.add_argument("--live", action="store_true", help="Enable local terminal spectators")
    anyio.run(serve, Engine(), parser.parse_args().live)
