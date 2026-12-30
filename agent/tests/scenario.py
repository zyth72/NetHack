"""Test-only worker. Choose a setup before MCP starts, never via tool input."""

from agent.engine import Engine, ROOT


class Scenario(Engine):
    fixture = ""

    def __init__(self, **kwargs):
        super().__init__(build=ROOT / "build/agent-test", **kwargs)

    def start(self, slot, name, config):
        return super().start(slot, name, {**config, "fixture": self.fixture})

    def send(self, command):
        packet = super().send(command)
        self.wands = packet.get("_test", {}).get("wands", [])
        self.usage_debt = packet.get("_test", {}).get("usage_debt")
        return packet


if __name__ == "__main__":
    import sys

    import anyio

    from agent.server import serve

    worker = Scenario()
    worker.fixture = sys.argv[1]
    anyio.run(serve, worker)
