# Bundled fonts

Drop `DejaVuSans.ttf` here to ship a font in the wheel. The theme
(`launcher/ui/theme.py`) resolves fonts in this order:

1. `$EINKY_FONT_PATH` (explicit override),
2. `DejaVuSans.ttf` in this directory,
3. common system paths (Buildroot's `dejavu` package installs one on the image),
4. Pillow's built-in scalable default (so host dev works with no font present).

The file is intentionally not committed (it's large and freely available from
the `fonts-dejavu` / Buildroot `dejavu` package). On device, enabling
`BR2_PACKAGE_DEJAVU` provides `/usr/share/fonts/dejavu/DejaVuSans.ttf`.
