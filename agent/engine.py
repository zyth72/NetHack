"""Own one native process and an exclusive save slot for its lifetime."""

import fcntl
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/agent"


class EngineError(Exception):
    """A stable error code for the client."""


def state_home():
    base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
    return Path(os.environ.get("NETHACK_AGENT_HOME", base / "nethack-agent")).resolve()


class Engine:
    def __init__(self, *, build=BUILD, home=None):
        self.build = build
        self.home = home or state_home()
        self.process = self.lock = self.session = None

    def saved_games(self):
        return [
            {"slot": path.parent.name, "name": path.read_text()}
            for path in sorted(self.home.glob("*/player"))
            if (path.parent / "save").is_dir()
        ]

    def start(self, slot, name, config):
        if self.process:
            raise EngineError("game_already_active")
        if not (self.build / "src/nethack").is_file():
            raise EngineError("run_agent_build_first")
        self.slot = self.home / slot
        self.slot.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lock = (self.slot / "lock").open("a")
        try:
            try:
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise EngineError("slot_busy") from None
            save = self.slot / "save"
            player = self.slot / "player"
            if config.get("restore"):
                if not save.is_dir() or not player.exists():
                    raise EngineError("save_not_found")
                name = player.read_text()
            elif save.exists():
                raise EngineError("slot_has_save")

            # Use fresh level files even after an unclean disconnect. Only
            # the game's own completed save directory survives a session.
            self.session = tempfile.TemporaryDirectory(dir=self.slot)
            work = Path(self.session.name)
            if config.get("restore"):
                shutil.copytree(save, work / "save")
            else:
                (work / "save").mkdir()
            for data in ("nhdat", "symbols"):
                (work / data).symlink_to(self.build / "dat" / data)
            shutil.copyfile(ROOT / "sys/unix/sysconf", work / "sysconf")
            for filename in ("perm", "record", "logfile", "xlogfile"):
                (work / filename).touch()
            (work / ".nethackrc").write_text(
                "OPTIONS=!tutorial,!news,!legacy,!tombstone,disclose:none,menustyle:full\n"
            )
            env = dict(HOME=str(work), NETHACKDIR=str(work), NETHACKOPTIONS="@.nethackrc",
                       PATH=os.defpath, LC_ALL="C")
            self.process = subprocess.Popen(
                [self.build / "src/nethack", "-u", name], cwd=work,
                env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, bufsize=0,
            )
            packet = self.send(config)
            if packet["status"] != "ready":
                raise EngineError("unexpected_startup_state")
            if not config.get("restore"):
                player.write_text(packet["state"]["player"]["name"])
            else:
                # NetHack consumes a successful restore. Failed starts leave
                # the original save and its player name untouched.
                shutil.rmtree(save)
            return packet
        except Exception:
            self.close()
            raise

    def send(self, command):
        try:
            self.process.stdin.write(json.dumps(command).encode() + b"\n")
            packet = self._read()
            if packet["status"] == "error":
                raise EngineError(packet["error"])
            if packet["status"] in ("saved", "ended"):
                if self.process.wait(timeout=10):
                    raise EngineError("engine_failed_to_exit")
                if packet["status"] == "saved":
                    save = Path(self.session.name) / "save"
                    if not any(save.iterdir()):
                        raise EngineError("missing_save_file")
                    save.rename(self.slot / "save")
                self.close()
            return packet
        except (BrokenPipeError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
            self.close()
            raise EngineError("engine_io_error") from exc
        except Exception:
            self.close()
            raise

    def _read(self):
        data = bytearray()
        deadline = time.monotonic() + 30
        while not data.endswith(b"\n"):
            timeout = deadline - time.monotonic()
            fd = self.process.stdout.fileno()
            if timeout <= 0 or not select.select([fd], [], [], timeout)[0]:
                raise EngineError("engine_timeout")
            chunk = os.read(fd, 65536)
            if not chunk:
                raise EngineError("engine_stopped")
            data.extend(chunk)
        return json.loads(data)

    def close(self):
        if self.process:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process.stdout.close()
            self.process = None
        if self.session:
            self.session.cleanup()
            self.session = None
        if self.lock:
            self.lock.close()
            self.lock = None
