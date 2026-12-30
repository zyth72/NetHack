from pathlib import Path

import pytest

from agent.server import Game
from agent.tests.scenario import Scenario


@pytest.fixture
def engine(tmp_path: Path):
    instance = Scenario(home=tmp_path)
    yield instance
    instance.close()


@pytest.fixture
def call(engine):
    game = Game(engine)

    def invoke(tool, *, error=None, **args):
        data = game.call(tool, args)
        assert data.get("error") == error, (tool, args, data)
        assert "_test" not in data
        return data

    return invoke
