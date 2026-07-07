"""Own the lifecycle of one running game.

The launcher keeps owning the panel and the buttons; a game only:
  * pushes PNG frames to the engine-capture socket (-> GameFrameReceiver), and
  * receives button names on the input socket (-> NetInputSender).

``GameSession`` brings up Xvfb (once, reused), starts the frame receiver, spawns
Ren'Py in its own process group, forwards button presses, and — via a watcher
thread — reports the game's exit back to the main loop as a ``GameExitEvent`` so
the launcher returns to the library.
"""

from __future__ import annotations

import logging
import os
import queue
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from input.net_sender import NetInputSender

from launcher.config import AppConfig
from launcher.display.backend import DisplayBackend
from launcher.events import Event, GameExitEvent
from launcher.games.manifest import Game
from launcher.session.process import ensure_xvfb, spawn_group, terminate_group
from launcher.session.receiver import GameFrameReceiver

log = logging.getLogger(__name__)

# A game that dies this soon after launch is treated as a crash-on-startup.
FAST_EXIT_SECONDS = 10.0


@dataclass(frozen=True)
class GameLaunchConfig:
    python_bin: str
    renpy_bin: str
    spawn_xvfb: bool
    xvfb_display: str
    full_refresh_every: int
    eink_socket: str
    input_socket: str
    log_dir: Path

    @classmethod
    def from_app(cls, config: AppConfig) -> GameLaunchConfig:
        from frame_processor.constants import EINK_SOCKET, INPUT_SOCKET

        return cls(
            python_bin=os.environ.get("EINKY_PYTHON", "python3"),
            renpy_bin=os.environ.get("EINKY_RENPY", "/opt/renpy/renpy.py"),
            spawn_xvfb=os.environ.get("EINKY_SPAWN_XVFB", "1") != "0",
            xvfb_display=os.environ.get("EINKY_XVFB_DISPLAY", ":0"),
            full_refresh_every=config.full_refresh_every,
            eink_socket=os.environ.get("RENPY_EINK_SOCKET", EINK_SOCKET),
            input_socket=os.environ.get("RENPY_INPUT_SOCKET", INPUT_SOCKET),
            log_dir=config.state_dir / "logs",
        )


def spawn_game(game: Game, cfg: GameLaunchConfig) -> subprocess.Popen[bytes]:
    """Spawn a game's process group with the engine-capture environment.

    Shared by live sessions and the prewarm path, so a prewarmed process is
    byte-for-byte the process a session would have spawned.
    """
    env = {
        **os.environ,
        "DISPLAY": cfg.xvfb_display,
        "LIBGL_ALWAYS_SOFTWARE": "1",
        "SDL_AUDIODRIVER": "dummy",
        "RENPY_EINK_SOCKET": cfg.eink_socket,
        "RENPY_INPUT_SOCKET": cfg.input_socket,
    }
    cmd = [cfg.python_bin, cfg.renpy_bin, str(game.path)]
    log.info("launching game %s: %s", game.slug, " ".join(cmd))
    return spawn_group(cmd, env, cfg.log_dir / f"{game.slug}.log")


@dataclass
class PrewarmedGame:
    """A game process booted in the background, waiting to be adopted.

    Its engine-capture hook has no receiver socket to connect to yet, so it
    runs invisibly; adoption (``GameSession(..., adopt_proc=...)``) binds the
    receiver and the hook's reconnect logic delivers the current frame.
    """

    game: Game
    proc: subprocess.Popen[bytes]

    @property
    def alive(self) -> bool:
        return self.proc.poll() is None


class GameSession:
    def __init__(
        self,
        backend: DisplayBackend,
        out_queue: queue.Queue[Event],
        game: Game,
        cfg: GameLaunchConfig,
        adopt_proc: subprocess.Popen[bytes] | None = None,
    ) -> None:
        self.game = game
        self._out = out_queue
        self._cfg = cfg
        self._receiver = GameFrameReceiver(backend, cfg.eink_socket, cfg.full_refresh_every)
        self._sender = NetInputSender(cfg.input_socket)
        self._proc: subprocess.Popen[bytes] | None = None
        self._adopt = adopt_proc
        self._started_at = 0.0
        self._watcher: threading.Thread | None = None
        self._stopped = False

    def start(self) -> None:
        """Bring up the receiver + Xvfb + game process, and start watching it."""
        self._receiver.start()
        if self._adopt is not None and self._adopt.poll() is None:
            # Prewarmed process: already booted (or booting) under Xvfb. The
            # receiver we just bound is what its push hook keeps retrying, so
            # the current frame arrives without a fresh engine start.
            log.info("adopting prewarmed game %s (pid %d)", self.game.slug, self._adopt.pid)
            self._proc = self._adopt
        else:
            if self._adopt is not None:
                log.warning("prewarmed game %s died before launch; spawning fresh", self.game.slug)
            if self._cfg.spawn_xvfb:
                ensure_xvfb(self._cfg.xvfb_display)
            self._proc = spawn_game(self.game, self._cfg)
        self._started_at = monotonic()
        self._watcher = threading.Thread(target=self._watch, name="game-watch", daemon=True)
        self._watcher.start()

    def forward(self, name: str) -> None:
        """Forward a button name to the game, reconnecting if the socket isn't ready."""
        try:
            self._sender.send(name)
        except OSError:
            # The game's input_hook.rpy may not be serving yet (Ren'Py still
            # booting), or the connection dropped; reset so the next press retries.
            self._sender.close()
            log.debug("game input socket not ready for %r", name)

    def request_exit(self) -> None:
        """Ask the game to quit (the hold-Start combo)."""
        log.info("exit requested for game %s", self.game.slug)
        terminate_group(self._proc)

    def stop(self) -> None:
        """Tear everything down. Safe to call once after the game has exited."""
        if self._stopped:
            return
        self._stopped = True
        terminate_group(self._proc)
        self._receiver.stop()
        self._sender.close()

    def _watch(self) -> None:
        proc = self._proc
        assert proc is not None
        rc = proc.wait()
        fast = (monotonic() - self._started_at) < FAST_EXIT_SECONDS
        log.info("game %s exited rc=%s (fast=%s)", self.game.slug, rc, fast)
        self._out.put(GameExitEvent(returncode=rc, fast=fast))
