# einky-launcher

The first-boot **launcher / dashboard** for the Einky e-paper handheld: a game
library that launches Ren'Py visual novels, plus system settings (Wi-Fi, display
refresh tuning, power).

It is a lightweight pure-Python app — no game engine, no GPU, no compositor. It
renders 1-bit frames with Pillow and pushes them through the shared
[`einky-runtime`](../runtime) panel driver, reads the 7 GPIO buttons via the
runtime keymap, and spawns games as supervised child processes. The launcher
**owns the panel (SPI) and the buttons (GPIO)** for the whole uptime; games only
push PNG frames and receive button names over the engine-capture sockets.

## Why not Ren'Py / Godot / Qt / a webview?

The target is a 512 MB Pi Zero 2 W driving an 800×480 **1-bit e-ink panel at ~2
FPS** with no usable GPU GL. A VN engine or GPU/animation framework spends all
its budget on things this panel can't show, and boots slowly. Direct Pillow
rendering gives instant boot, exact partial-vs-full refresh control, and reuses
the proven runtime pipeline. See `../meta/adr/0009-native-python-launcher.md`.

## Architecture

```
GPIO / TCP:5334 / stdin ─► event queue ─► main loop ─► Navigator/Screens
                                                             │
                                        Pillow "L" → threshold "1" → 48000 bytes
                                                             │
                              DisplayBackend: SPI panel | TCP:5333 preview | PNG
```

| Layer | Module | Notes |
|-------|--------|-------|
| Display | `display/` | `Canvas` composites a frame; `RefreshPolicy` picks partial vs full; backends: `SpiBackend`, `TcpBackend` (preview), `PngBackend` (tests). |
| Input | `buttons/` | `GpioSource` (python-gpiod via the runtime's `GpioButtonReader`), `TcpSource` (ascii names on :5334), `StdinSource`. Names validated against the runtime keymap. |
| UI | `ui/` | `Screen`/`Navigator` stack + `ListView`/`Dialog`/`StatusBar`/`Footer` widgets. Pure black/white. |
| Games | `games/` | scan `EINKY_GAMES_DIR`, optional `inky-manifest.toml`, dithered cover cache. |
| Screens | `screens/` | `LibraryScreen`, `SettingsMenuScreen`, settings pages. |

## Develop on your workstation (no hardware)

```sh
make setup                # venv + editable install of ../runtime and this repo
make run-host             # launcher: frame server on :5333, input server on :5334
make preview              # (other shell) live Tk window of the frames
make send-input           # (other shell) arrows/wasd + j=a k=b enter=start
make test                 # unit + integration tests
make lint                 # ruff + mypy
```

`run-host` scans the sibling `../games` checkout. On device the same binary runs
with `EINKY_DISPLAY_BACKEND=spi EINKY_INPUT_SOURCE=gpio` (set by the board
overlay in `buildroot_os`).

## Configuration (environment)

| Var | Default | Meaning |
|-----|---------|---------|
| `EINKY_DISPLAY_BACKEND` | `spi` | `spi` \| `tcp` \| `png` |
| `EINKY_INPUT_SOURCE` | `gpio` | `gpio` \| `tcp` \| `stdin` |
| `EINKY_GAMES_DIR` | `/opt/games` | where games are scanned |
| `EINKY_STATE_DIR` | `/var/lib/inky` | settings, cover cache |
| `EINKY_FULL_REFRESH_EVERY` | `30` | force a full refresh every N frames |
| `EINKY_FONT_PATH` | — | explicit TTF override (else DejaVu / Pillow default) |
| `EINKY_SPI_DEV` | `/dev/spidev0.0` | panel device (spi backend) |
