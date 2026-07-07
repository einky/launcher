"""The main loop: drain the event queue, drive screens, push frames.

Two modes share one loop and one event queue:

* **menu** — the top screen handles each event and the loop re-renders (skipping
  the render when a screen reports nothing changed, so idle key-mashing at a list
  boundary doesn't flash the panel).
* **in-game** — a ``GameSession`` owns the display (its frame receiver drives the
  panel) and the buttons (forwarded to the game). The loop only routes: button
  presses to the game, a held Start to the exit combo, and the game's exit back
  to the menu.
"""

from __future__ import annotations

import logging
import queue
import subprocess
from dataclasses import replace

from launcher.config import AppConfig
from launcher.display.backend import DisplayBackend
from launcher.display.refresh import RefreshPolicy
from launcher.display.render import Canvas
from launcher.events import (
    START,
    ButtonEvent,
    Event,
    GameExitEvent,
    HoldEvent,
    QuitEvent,
    RedrawEvent,
)
from launcher.games.manifest import Game, load_game
from launcher.screens.library import build_library
from launcher.screens.settings_menu import SettingsMenuScreen
from launcher.session.game_session import (
    GameLaunchConfig,
    GameSession,
    PrewarmedGame,
    spawn_game,
)
from launcher.session.process import ensure_xvfb, terminate_group
from launcher.settings.power import run_power_action
from launcher.settings.store import SettingsStore
from launcher.ui.core import (
    ApplySettings,
    Command,
    LaunchGame,
    Navigator,
    Pop,
    PowerAction,
    Push,
    Quit,
    Replace,
    Screen,
)

log = logging.getLogger(__name__)


class App:
    def __init__(self, config: AppConfig, backend: DisplayBackend) -> None:
        self.config = config
        self.backend = backend
        self.queue: queue.Queue[Event] = queue.Queue()
        self.settings = SettingsStore(
            config.state_dir / "settings.json",
            default_full_refresh_every=config.full_refresh_every,
        )
        self.nav = Navigator(build_library(config, self.settings, SettingsMenuScreen))
        self.policy = RefreshPolicy(self.settings.full_refresh_every)
        self._game_cfg = GameLaunchConfig.from_app(config)
        self._session: GameSession | None = None
        self._prewarmed: PrewarmedGame | None = None
        self._running = True

    # --- lifecycle -----------------------------------------------------------
    def boot(self) -> None:
        self.nav.top.on_enter()
        self.render(full=True)
        self._maybe_prewarm()

    def run(self) -> None:
        from launcher.buttons.sources import make_source

        source = make_source(self.config, self.queue)
        source.start()
        try:
            self.boot()
            while self._running:
                self.dispatch(self.queue.get())
        finally:
            if self._session is not None:
                self._session.stop()
            if self._prewarmed is not None:
                terminate_group(self._prewarmed.proc)
            source.stop()
            self.backend.close()

    # --- event handling ------------------------------------------------------
    def dispatch(self, event: Event) -> None:
        if isinstance(event, QuitEvent):
            self._running = False
            return
        if self._session is not None:
            self._dispatch_in_game(event)
            return
        if isinstance(event, RedrawEvent):
            self.render(full=event.full)
            return
        if isinstance(event, GameExitEvent):
            return  # stray exit with no active session; ignore

        outcome = self.nav.top.handle(event)
        full = outcome.full_refresh
        if outcome.command is not None:
            result = self._apply(outcome.command)
            if not self._running or result is None:
                return  # shutting down, or the command rendered on its own
            full = result or full
        elif not outcome.dirty:
            return
        self.render(full=full)

    def _dispatch_in_game(self, event: Event) -> None:
        """While a game runs, the loop only routes; the game owns the display."""
        session = self._session
        assert session is not None
        if isinstance(event, GameExitEvent):
            self._end_session(event)
        elif isinstance(event, HoldEvent) and event.name == START:
            session.request_exit()
        elif isinstance(event, ButtonEvent):
            session.forward(event.name)

    def _apply(self, command: Command) -> bool | None:
        """Act on a screen command.

        Returns True/False to ask the loop for a full/partial re-render, or None
        when the command manages the display itself (game launch, power, quit).
        """
        if isinstance(command, Push):
            self.nav.push(command.screen)
            return True
        if isinstance(command, Pop):
            self.nav.pop()
            return True
        if isinstance(command, Replace):
            self.nav.replace(command.screen)
            return True
        if isinstance(command, LaunchGame):
            self._launch_game(command.game)
            return None
        if isinstance(command, ApplySettings):
            self.policy = RefreshPolicy(self.settings.full_refresh_every)
            return False  # re-render the settings screen with the new value
        if isinstance(command, PowerAction):
            self._power(command.kind)
            return None
        if isinstance(command, Quit):
            self._running = False
            return None
        log.warning("unhandled command %r", command)
        return False

    # --- game session --------------------------------------------------------
    def _maybe_prewarm(self) -> None:
        """Boot the configured demo game in the background so Play adopts it.

        Opt-in via ``EINKY_PREWARM_GAME=<slug>``: the process starts invisibly
        (its push hook has no receiver socket to connect to yet) and skips the
        engine's cold start when that game is launched. Best-effort — any
        failure just means the next launch is a normal cold start.
        """
        slug = self.config.prewarm_game
        if not slug or self._session is not None:
            return
        if self._prewarmed is not None and self._prewarmed.alive:
            return
        self._prewarmed = None
        game = load_game(self.config.games_dir / slug)
        if game is None:
            log.warning("prewarm: no game %r under %s", slug, self.config.games_dir)
            return
        try:
            if self._game_cfg.spawn_xvfb:
                ensure_xvfb(self._game_cfg.xvfb_display)
            proc = spawn_game(game, self._game_cfg)
        except (OSError, RuntimeError):
            log.exception("prewarm: could not start %r", slug)
            return
        self._prewarmed = PrewarmedGame(game=game, proc=proc)
        log.info("prewarm: %s booting in background (pid %d)", slug, proc.pid)

    def _take_prewarmed(self, game: Game) -> subprocess.Popen[bytes] | None:
        """Hand over the prewarmed process if it matches ``game``, else kill it.

        Launching a different game must reclaim the prewarm's RAM (512 MB
        budget: two engines can't run side by side) and its input socket
        before the real spawn.
        """
        prewarmed = self._prewarmed
        if prewarmed is None:
            return None
        self._prewarmed = None
        if prewarmed.game.slug == game.slug and prewarmed.alive:
            return prewarmed.proc
        terminate_group(prewarmed.proc)
        return None

    def _launch_game(self, game: Game) -> None:
        from launcher.screens.game import GameErrorScreen, StartingScreen

        self._show(StartingScreen(game.title), full=True)  # immediate feedback
        # The ghost budget is user-tunable (Settings → Display); capture the
        # current value at launch so the in-game receiver honours it like the
        # menu policy does, not the boot-time default.
        cfg = replace(self._game_cfg, full_refresh_every=self.settings.full_refresh_every)
        session = GameSession(
            self.backend, self.queue, game, cfg, adopt_proc=self._take_prewarmed(game)
        )
        try:
            session.start()
        except (OSError, RuntimeError):
            log.exception("failed to launch game %s", game.slug)
            session.stop()  # tear down the receiver/socket the partial start left
            self.nav.push(GameErrorScreen(game.title, "Could not start the game"))
            self.render(full=True)
            return
        self.settings.last_played = game.slug
        self.settings.save()
        self._session = session

    def _end_session(self, event: GameExitEvent) -> None:
        from launcher.screens.game import GameErrorScreen

        session = self._session
        self._session = None
        if session is not None:
            session.stop()
        if session is not None and event.fast and event.returncode != 0:
            self.nav.push(GameErrorScreen(session.game.title, "The game exited unexpectedly"))
        self.render(full=True)
        self._maybe_prewarm()  # re-warm for the next launch

    def _power(self, kind: str) -> None:
        # Put the panel to sleep before a real shutdown (protects the e-ink), then
        # issue the command. Suppressed on dev hosts (allow_power unset).
        if self.config.allow_power:
            self.backend.close()
        run_power_action(kind, allow=self.config.allow_power)

    # --- rendering -----------------------------------------------------------
    def render(self, full: bool = False) -> None:
        self._show(self.nav.top, full=full)

    def _show(self, screen: Screen, full: bool) -> None:
        canvas = Canvas()
        screen.render(canvas)
        decision = self.policy.decide(full)
        self.backend.show(canvas.pack(), full=decision.full)
