"""The game library — the launcher's home screen.

Lists installed games on the left; shows the focused game's cover (or a text
placeholder) on the right. ``A`` launches, ``Start`` opens Settings.
"""

from __future__ import annotations

from collections.abc import Callable

from launcher.config import AppConfig
from launcher.display.render import Canvas, ellipsize
from launcher.events import DOWN, START, UP, A, ButtonEvent, Event
from launcher.games.covers import COVER_SIZE, load_cover
from launcher.games.library import order_games, scan_games
from launcher.games.manifest import Game
from launcher.geometry import BLACK, PANEL_HEIGHT, PANEL_WIDTH
from launcher.settings.store import SettingsStore
from launcher.ui import theme
from launcher.ui.core import LaunchGame, Outcome, Push, Screen
from launcher.ui.widgets import Footer, ListView, StatusBar

SettingsFactory = Callable[[AppConfig, SettingsStore], Screen]

_LIST_BOX = (16, StatusBar.HEIGHT + 12, 470, Footer.Y - 16)
_COVER_XY = (500, 82)


class LibraryScreen(Screen):
    def __init__(
        self,
        config: AppConfig,
        settings: SettingsStore,
        settings_factory: SettingsFactory | None = None,
    ) -> None:
        self._config = config
        self._settings = settings
        self._cover_dir = config.state_dir / "covers"
        self._settings_factory = settings_factory
        self._games = order_games(scan_games(config.games_dir), settings.last_played)
        self._list: ListView[Game] = ListView(self._games, label=lambda g: g.title)
        self._cover_cache: dict[str, object] = {}

    def render(self, canvas: Canvas) -> None:
        count = f"{len(self._games)} game{'s' if len(self._games) != 1 else ''}"
        StatusBar.render(canvas, "einky", right=count)

        if not self._games:
            font = theme.body_font()
            msg = "No games found"
            w, h = canvas.text_size(msg, font)
            canvas.text(
                (PANEL_WIDTH // 2 - w // 2, PANEL_HEIGHT // 2 - h),
                msg,
                font=font,
                fill=BLACK,
            )
            Footer.render(canvas, "Start: Settings")
            return

        self._list.render(canvas, _LIST_BOX)
        self._render_detail(canvas)
        Footer.render(canvas, "Up/Dn: Move   A: Play   Start: Settings")

    def _render_detail(self, canvas: Canvas) -> None:
        game = self._list.current
        if game is None:
            return
        cw, ch = COVER_SIZE
        cover = self._cover(game)
        if cover is not None:
            canvas.paste(cover, _COVER_XY)  # type: ignore[arg-type]
        else:
            box = (_COVER_XY[0], _COVER_XY[1], _COVER_XY[0] + cw, _COVER_XY[1] + ch)
            canvas.rect(box, outline=BLACK, width=2)
            font = theme.heading_font()
            title = ellipsize(canvas, game.title, font, cw - 20)
            tw, th = canvas.text_size(title, font)
            canvas.text(
                (box[0] + cw // 2 - tw // 2, box[1] + ch // 2 - th // 2),
                title,
                font=font,
                fill=BLACK,
            )
        if game.author:
            canvas.text(
                (_COVER_XY[0], _COVER_XY[1] + ch + 6),
                ellipsize(canvas, f"by {game.author}", theme.small_font(), cw),
                font=theme.small_font(),
                fill=BLACK,
            )

    def _cover(self, game: Game) -> object | None:
        if game.slug not in self._cover_cache:
            self._cover_cache[game.slug] = load_cover(
                game, self._cover_dir, dither=self._settings.cover_dither
            )
        return self._cover_cache[game.slug]

    def handle(self, event: Event) -> Outcome:
        if not isinstance(event, ButtonEvent):
            return Outcome.ignored()
        if event.name == UP:
            return _moved(self._list.move(-1))
        if event.name == DOWN:
            return _moved(self._list.move(1))
        if event.name == A:
            game = self._list.current
            if game is None:
                return Outcome.ignored()
            return Outcome(command=LaunchGame(game=game), full_refresh=True)
        if event.name == START and self._settings_factory is not None:
            page = self._settings_factory(self._config, self._settings)
            return Outcome(command=Push(page), full_refresh=True)
        return Outcome.ignored()


def _moved(changed: bool) -> Outcome:
    return Outcome(dirty=changed) if changed else Outcome.ignored()


def build_library(
    config: AppConfig, settings: SettingsStore, settings_factory: SettingsFactory | None
) -> LibraryScreen:
    return LibraryScreen(config, settings, settings_factory)
